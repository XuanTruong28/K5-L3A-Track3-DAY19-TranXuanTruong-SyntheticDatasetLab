"""Start a bounded local CPU model, generate data, audit, then release RAM."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse
from resources import available_mb, working_set_mb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.io_utils import write_json
from src.io_utils import read_jsonl
from src.reverify import audit


def run(*args):
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def stop_process(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--report-dir", default="reports")
    parser.add_argument("--mode", choices=("independent", "repair", "planner"), default="independent")
    parser.add_argument("--initial-dir", help="Existing independent run used for repair initial responses")
    parser.add_argument("--model-file", default=".runtime/qwen2.5-0.5b-instruct-q4_k_m.gguf")
    parser.add_argument("--server-file", default=".runtime/llama/llama-server.exe")
    parser.add_argument("--gpu-layers", type=int, default=0)
    parser.add_argument("--runtime-manifest", default="reports/runtime_manifest.json")
    parser.add_argument("--working-set-budget-mb", type=int, default=1200)
    parser.add_argument("--ram-floor-mb", type=int, default=2048)
    parser.add_argument("--minimum-free-mb", type=int, default=3072)
    args = parser.parse_args()
    config_path = (ROOT / args.config).resolve()
    data_dir = (ROOT / args.data_dir).resolve()
    report_dir = (ROOT / args.report_dir).resolve()
    if not data_dir.is_relative_to(ROOT) or not report_dir.is_relative_to(ROOT):
        raise SystemExit("Output directories must stay inside this workspace")
    data_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if args.minimum_free_mb < args.ram_floor_mb or args.ram_floor_mb < 2048 or args.working_set_budget_mb <= 0:
        raise SystemExit("Invalid memory guard configuration")
    raw_path = data_dir / "raw.jsonl"
    manifest_path = data_dir / "raw.manifest.json"
    if args.mode == "repair":
        if not args.initial_dir:
            parser.error("--initial-dir is required for repair mode")
        if (data_dir / "episodes.jsonl").exists():
            from src.repair import audit_repair
            plan = json.loads((ROOT / "reports/upgrade/plan.json").read_text(encoding="utf-8"))
            audit_repair(ROOT / args.initial_dir, data_dir, report_dir, plan)
            print("Saved repair experiment is complete and audited; no model started.")
            return
    elif args.mode == "planner":
        if (data_dir / "episodes.jsonl").exists():
            run("-m", "src.planner", "--check", "--config", str(config_path),
                "--output-dir", str(data_dir), "--report-dir", str(report_dir))
            print("Saved planner experiment is complete and audited; no model started.")
            return
    elif raw_path.exists() and manifest_path.exists():
        saved_config = json.loads(manifest_path.read_text(encoding="utf-8"))["config"]
        if saved_config != config:
            raise SystemExit("Output contains a different experiment. Choose a new data directory.")
        if sum(1 for _ in read_jsonl(raw_path)) == config["task_count"] * config["attempts_per_task"]:
            result = audit(raw_path, data_dir, report_dir / "summary.json")
            if result["experiment_complete"]:
                print("Saved experiment is complete and audited; no model started and resource report preserved.")
                return
    endpoint = urlparse(config["base_url"])
    if endpoint.hostname != "127.0.0.1":
        raise SystemExit("run_lab starts only the local endpoint; use src.generate for another endpoint")
    binary = (ROOT / args.server_file).resolve()
    if not binary.is_relative_to(ROOT) or args.gpu_layers < 0:
        raise SystemExit("Invalid server path or GPU layer count")
    model = (ROOT / args.model_file).resolve()
    if not model.is_relative_to(ROOT):
        raise SystemExit("Model path must stay inside this workspace")
    if not binary.exists() or not model.exists():
        raise SystemExit("Run python scripts/bootstrap_model.py first")
    runtime = json.loads((ROOT / args.runtime_manifest).read_text(encoding="utf-8"))
    with model.open("rb") as model_file:
        actual_model_hash = hashlib.file_digest(model_file, "sha256").hexdigest()
    if actual_model_hash != runtime["model_sha256"]:
        raise SystemExit("Model hash changed; refusing to attribute this run to the saved model")
    with binary.open("rb") as server_file:
        runtime["server_executable_sha256"] = hashlib.file_digest(server_file, "sha256").hexdigest()
    if report_dir != ROOT / "reports":
        write_json(report_dir / "runtime_manifest.json", runtime)
    process_environment = dict(os.environ)
    library_paths = [(ROOT / path).resolve() for path in runtime.get("library_paths", [])]
    if any(not path.is_relative_to(ROOT) for path in library_paths):
        raise SystemExit("Runtime library path leaves workspace")
    if library_paths:
        process_environment["PATH"] = os.pathsep.join([str(path) for path in library_paths] + [process_environment.get("PATH", "")])
    free_mb = available_mb()
    if free_mb is not None and free_mb < args.minimum_free_mb:
        raise SystemExit(f"Need at least {args.minimum_free_mb} MB free RAM before starting")
    with socket.socket() as probe:
        try:
            probe.bind((endpoint.hostname, endpoint.port))
        except OSError:
            raise SystemExit("Port already in use. Refusing to replace or trust an unknown server.")
    run("-m", "unittest", "discover", "-s", "tests", "-v")
    run("-m", "src.redteam")
    (ROOT / "reports").mkdir(exist_ok=True)
    command = [str(binary), "-m", str(model), "--host", "127.0.0.1", "--port", str(endpoint.port),
               "--alias", config["model"], "-c", "2048", "-np", "1", "-t", "2", "-tb", "2",
               "-b", "64", "-ub", "64", "-ngl", str(args.gpu_layers), "--no-webui"]
    if args.gpu_layers:
        command += ["-lv", "5"]
    resources = {"threads": 2, "context_tokens": 2048, "batch_tokens": 64,
                 "parallel_requests": 1, "gpu_layers": args.gpu_layers,
                 "free_ram_start_mb": round(free_mb, 2) if free_mb is not None else None,
                 "minimum_free_ram_mb": round(free_mb, 2) if free_mb is not None else None,
                 "peak_server_working_set_mb": 0, "ram_floor_mb": args.ram_floor_mb,
                 "server_working_set_budget_mb": args.working_set_budget_mb, "pipeline_completed": False,
                 "server_stopped": False, "sample_interval_seconds": 1}
    resources["model_sha256"] = actual_model_hash
    resources["server_executable_sha256"] = runtime["server_executable_sha256"]
    resources["started_at_utc"] = datetime.now(timezone.utc).isoformat()
    resources["saved_records_at_start"] = sum(1 for _ in read_jsonl(raw_path)) if raw_path.exists() else 0
    history_path = report_dir / "resource_sessions.json"
    previous_resource_path = report_dir / "resource_usage.json"
    if history_path.exists():
        resource_sessions = json.loads(history_path.read_text(encoding="utf-8"))
    elif previous_resource_path.exists():
        resource_sessions = [json.loads(previous_resource_path.read_text(encoding="utf-8"))]
    else:
        resource_sessions = []
    child = None
    generation_log = None

    def check_memory():
        free = available_mb()
        working = working_set_mb(process.pid)
        if free is not None:
            resources["minimum_free_ram_mb"] = round(min(resources["minimum_free_ram_mb"], free), 2)
        if working is not None:
            resources["peak_server_working_set_mb"] = round(max(resources["peak_server_working_set_mb"], working), 2)
        if free is not None and free < resources["ram_floor_mb"]:
            raise RuntimeError("Free RAM below configured floor; preserving saved records")
        if working is not None and working > resources["server_working_set_budget_mb"]:
            raise RuntimeError("Model working set exceeded configured budget; preserving saved records")
    log_suffix = "" if data_dir == ROOT / "data" else "-" + "-".join(data_dir.relative_to(ROOT).parts)
    with (ROOT / ".runtime" / f"server{log_suffix}.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env=process_environment,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            for _ in range(120):
                if process.poll() is not None:
                    raise RuntimeError("Model server exited. See .runtime/server.log")
                check_memory()
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{endpoint.port}/health", timeout=2) as response:
                        if response.status == 200:
                            break
                except (urllib.error.URLError, TimeoutError):
                    time.sleep(0.5)
            else:
                raise RuntimeError("Model did not become healthy")
            if args.gpu_layers:
                log.flush()
                server_text = (ROOT / ".runtime" / f"server{log_suffix}.log").read_text(encoding="utf-8", errors="replace")
                offloaded = re.search(r"offloaded (\d+)/(\d+) layers to GPU", server_text)
                if not offloaded or int(offloaded.group(1)) == 0:
                    raise RuntimeError("Requested GPU but no GPU offload was verified; refusing CPU fallback")
                resources["gpu_offloaded_layers"] = int(offloaded.group(1))
                resources["gpu_total_layers"] = int(offloaded.group(2))
            generation_log = (ROOT / ".runtime" / f"generation{log_suffix}.log").open("w", encoding="utf-8")
            if args.mode == "planner":
                generate_command = [sys.executable, "-u", "-m", "src.planner", "--config", str(config_path),
                                    "--output-dir", str(data_dir), "--report-dir", str(report_dir)]
            elif args.mode == "repair":
                generate_command = [sys.executable, "-u", "-m", "src.repair", "--config", str(config_path),
                                    "--initial-dir", str((ROOT / args.initial_dir).resolve()),
                                    "--output-dir", str(data_dir), "--report-dir", str(report_dir)]
            else:
                generate_command = [sys.executable, "-u", "-m", "src.generate", "--config", str(config_path),
                                    "--output", str(data_dir / "raw.jsonl")]
            child = subprocess.Popen(generate_command, cwd=ROOT,
                                     stdout=generation_log, stderr=subprocess.STDOUT,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            while child.poll() is None:
                check_memory()
                time.sleep(1)
            if child.returncode:
                raise RuntimeError("Generation failed; see .runtime/generation.log and saved raw records")
            if args.mode == "independent":
                run("-m", "src.filter", "--input", str(data_dir / "raw.jsonl"), "--output-dir", str(data_dir))
                run("-m", "src.report", "--input", str(data_dir / "raw.jsonl"), "--output", str(report_dir / "summary.json"))
                run("-m", "src.reverify", "--input", str(data_dir / "raw.jsonl"), "--data-dir", str(data_dir),
                    "--summary", str(report_dir / "summary.json"), "--output", str(report_dir / "audit.json"))
            elif args.mode == "repair":
                run("-m", "src.repair", "--check", "--config", str(config_path),
                    "--initial-dir", str((ROOT / args.initial_dir).resolve()),
                    "--output-dir", str(data_dir), "--report-dir", str(report_dir))
            else:
                run("-m", "src.planner", "--check", "--config", str(config_path),
                    "--output-dir", str(data_dir), "--report-dir", str(report_dir))
            resources["pipeline_completed"] = True
        finally:
            resources["generator_active_at_shutdown"] = child is not None and child.poll() is None
            try:
                stop_process(child)
            finally:
                if generation_log is not None:
                    generation_log.close()
                stop_process(process)
                resources["server_stopped"] = process.poll() is not None
                resources["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
                resource_sessions.append(resources)
                write_json(history_path, resource_sessions)
                write_json(report_dir / "resource_usage.json", resources)
    print("Lab pipeline finished; local model stopped and RAM released.", flush=True)


if __name__ == "__main__":
    main()
