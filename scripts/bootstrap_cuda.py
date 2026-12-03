"""Prepare pinned portable CUDA runtime and lock a fresh paired GPU experiment."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bootstrap_model import download
from src.generate import SYSTEM_PROMPT
from src.io_utils import digest, write_json

ASSETS = {
    "llama-b12939-bin-win-cuda-12.4-x64.zip": "811c10c86ebef91d22bc03cf74c031f6f34f7fdfd1861002525cce0d5e05417b",
    "cudart-llama-bin-win-cuda-12.4-x64.zip": "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6"}


def main():
    plan_path = ROOT / "reports/gpu_study/plan.json"
    configs = {name: json.loads((ROOT / f"configs/gpu{name}.json").read_text(encoding="utf-8")) for name in ("15", "3")}
    if not plan_path.exists():
        if any((ROOT / f"data/gpu_study/model{name}/raw.jsonl").exists() for name in configs):
            raise SystemExit("GPU data already exists; cannot backdate a plan")
        plan = {"locked_at_utc": datetime.now(timezone.utc).isoformat(), "configs": configs,
                "task_seeds": list(range(300, 312)), "system_prompt_digest": digest(SYSTEM_PROMPT),
                "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                                  for name in ("src/environment.py", "src/verifier.py", "src/oracle.py")},
                "assets_sha256": ASSETS, "gpu_layers": 99, "context_tokens": 2048,
                "selection_rule": "All 12 new seeds retained, three candidates each, no prompt or verifier tuning",
                "scope": "Paired local model comparison on new tasks with the same CUDA backend; no training claim",
                "resource_policy": {"ram_floor_mb": 3072, "minimum_free_mb": 6144, "working_set_budget_mb": 3584}}
        plan["plan_digest"] = digest(plan)
        write_json(plan_path, plan)
    else:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        if plan["configs"] != configs or digest({k: v for k, v in plan.items() if k != "plan_digest"}) != plan["plan_digest"]:
            raise SystemExit("GPU plan differs; refusing overwrite")
    folder = ROOT / ".runtime/llama-cuda"
    for name, expected in ASSETS.items():
        path = ROOT / ".runtime" / name
        url = f"https://github.com/ggml-org/llama.cpp/releases/download/b12939/{name}"
        download(url, path)
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise SystemExit(f"Official release asset hash mismatch: {name}")
        with zipfile.ZipFile(path) as archive:
            for member in archive.namelist():
                if not (folder / member).resolve().is_relative_to(folder.resolve()):
                    raise ValueError("Unsafe archive path")
            archive.extractall(folder)
    binaries = list(folder.rglob("llama-server.exe"))
    if len(binaries) != 1:
        raise SystemExit("Expected exactly one CUDA server executable")
    binary = binaries[0]
    libraries = sorted({p.parent.relative_to(ROOT).as_posix() for p in folder.rglob("*.dll")})
    environment = dict(os.environ)
    environment["PATH"] = os.pathsep.join([str(ROOT / p) for p in libraries] + [environment.get("PATH", "")])
    devices = subprocess.run([str(binary), "--list-devices"], capture_output=True, text=True,
                             env=environment, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True)
    output = devices.stdout + devices.stderr
    if "CUDA0" not in output:
        raise SystemExit("CUDA GPU not found; refusing CPU fallback")
    write_json(ROOT / "reports/gpu_study/device_check.json", {"output": output, "cuda0_found": True})
    for size, source in (("15", "qwen15.json"), ("3", "qwen25_3b.json")):
        runtime = json.loads((ROOT / "reports/models" / source).read_text(encoding="utf-8"))
        runtime.update(runtime="llama.cpp b12939 Windows CUDA 12.4", cuda_assets_sha256=ASSETS,
                       runtime_url="https://github.com/ggml-org/llama.cpp/releases/download/b12939/llama-b12939-bin-win-cuda-12.4-x64.zip",
                       runtime_sha256=ASSETS["llama-b12939-bin-win-cuda-12.4-x64.zip"],
                       cuda_dependency_url="https://github.com/ggml-org/llama.cpp/releases/download/b12939/cudart-llama-bin-win-cuda-12.4-x64.zip",
                       server_file=binary.relative_to(ROOT).as_posix(), library_paths=libraries)
        write_json(ROOT / f"reports/models/cuda{size}.json", runtime)
    print("CUDA0 detected; official release archives verified; paired seeds 300-311 locked")


if __name__ == "__main__":
    main()
