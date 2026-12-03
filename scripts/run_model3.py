"""Run the bounded local 3B comparison or verify completed data without loading weights."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume-cpu", action="store_true")
    args = parser.parse_args()
    if (ROOT / "reports/model3/comparison.json").exists():
        run("-m", "src.model3_eval", "--check")
        print("Complete 3B data verified offline; no model started.")
        return
    resource_path = ROOT / "reports/model3/resource_usage.json"
    if resource_path.exists() and not args.resume_cpu:
        resource = json.loads(resource_path.read_text(encoding="utf-8"))
        if not resource["pipeline_completed"]:
            raise SystemExit("CPU 3B trial was interrupted by its RAM guard. Use run_gpu_study.py or explicitly pass --resume-cpu.")
    run("scripts/bootstrap_model3.py")
    run("scripts/run_lab.py", "--config", "configs/model3.json", "--data-dir", "data/model3",
        "--report-dir", "reports/model3", "--model-file", ".runtime/qwen2.5-3b-instruct-q4_k_m.gguf",
        "--runtime-manifest", "reports/models/qwen25_3b.json", "--working-set-budget-mb", "3584",
        "--ram-floor-mb", "3072", "--minimum-free-mb", "6144")
    run("-m", "src.model3_eval")


if __name__ == "__main__":
    main()
