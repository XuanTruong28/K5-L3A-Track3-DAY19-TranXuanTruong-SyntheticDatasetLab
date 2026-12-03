"""Run two local models sequentially on the same pinned CUDA backend, or verify offline."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def main():
    if (ROOT / "reports/gpu_study/comparison.json").exists():
        run("-m", "src.gpu_study", "--check")
        print("Complete GPU study verified offline; no model started.")
        return
    run("scripts/bootstrap_cuda.py")
    for size, filename in (("15", "qwen2.5-1.5b-instruct-q4_k_m.gguf"), ("3", "qwen2.5-3b-instruct-q4_k_m.gguf")):
        runtime_path = ROOT / f"reports/models/cuda{size}.json"
        runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
        run("scripts/run_lab.py", "--config", f"configs/gpu{size}.json", "--data-dir", f"data/gpu_study/model{size}",
            "--report-dir", f"reports/gpu_study/model{size}", "--model-file", f".runtime/{filename}",
            "--runtime-manifest", str(runtime_path), "--server-file", runtime["server_file"], "--gpu-layers", "99",
            "--working-set-budget-mb", "3584", "--ram-floor-mb", "3072", "--minimum-free-mb", "6144")
    run("-m", "src.gpu_study")


if __name__ == "__main__":
    main()
