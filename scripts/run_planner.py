"""Run a fresh paired 3B baseline and public-draft workflow with bounded local CUDA."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def main():
    if (ROOT / "reports/planner/comparison.json").exists():
        run("-m", "src.planner_eval", "--check")
        print("Complete planner study verified offline; no model started.")
        return
    if not (ROOT / "reports/planner/plan.json").exists():
        run("scripts/lock_planner.py")
    runtime_path = ROOT / "reports/models/cuda3.json"
    runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
    common = ("--config", "configs/planner_baseline.json", "--model-file", ".runtime/qwen2.5-3b-instruct-q4_k_m.gguf",
              "--runtime-manifest", str(runtime_path), "--server-file", runtime["server_file"], "--gpu-layers", "99",
              "--working-set-budget-mb", "3584", "--ram-floor-mb", "3072", "--minimum-free-mb", "6144")
    run("scripts/run_lab.py", *common, "--data-dir", "data/planner/baseline", "--report-dir", "reports/planner/baseline")
    run("scripts/run_lab.py", *common, "--mode", "planner", "--data-dir", "data/planner/workflow", "--report-dir", "reports/planner/workflow")
    run("-m", "src.planner_eval")


if __name__ == "__main__":
    main()
