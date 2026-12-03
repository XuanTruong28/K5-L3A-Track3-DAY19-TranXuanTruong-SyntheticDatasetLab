"""Reproduce or resume the locked local upgrade study, one bounded model process at a time."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.upgrade_eval import locked_plan


def run(*args):
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def main():
    if (ROOT / "reports/upgrade/comparison.json").exists():
        run("-m", "src.upgrade_eval", "--check")
        print("Complete upgrade data verified offline; no model started.")
        return
    if not (ROOT / "reports/upgrade/plan.json").exists():
        run("scripts/lock_upgrade.py")
    locked_plan(ROOT)
    if not (ROOT / ".runtime/llama/llama-server.exe").exists():
        run("scripts/bootstrap_model.py")
    run("scripts/bootstrap_upgrade.py")
    run("scripts/run_lab.py", "--config", "configs/upgrade05.json", "--data-dir", "data/upgrade/model05",
        "--report-dir", "reports/upgrade/model05")
    model_args = ("--config", "configs/upgrade15.json", "--model-file", ".runtime/qwen2.5-1.5b-instruct-q4_k_m.gguf",
                  "--runtime-manifest", "reports/models/qwen15.json", "--working-set-budget-mb", "2200",
                  "--ram-floor-mb", "3072", "--minimum-free-mb", "4096")
    run("scripts/run_lab.py", *model_args, "--data-dir", "data/upgrade/model15", "--report-dir", "reports/upgrade/model15")
    run("scripts/run_lab.py", *model_args, "--mode", "repair", "--initial-dir", "data/upgrade/model15",
        "--data-dir", "data/upgrade/repair", "--report-dir", "reports/upgrade/repair")
    run("-m", "src.upgrade_eval")


if __name__ == "__main__":
    main()
