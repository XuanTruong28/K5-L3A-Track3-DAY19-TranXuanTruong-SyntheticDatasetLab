"""Download a pinned, portable CPU runtime and official Qwen GGUF. No pip needed."""
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_URL = "https://github.com/ggml-org/llama.cpp/releases/download/b12939/llama-b12939-bin-win-cpu-x64.zip"
MODEL_REVISION = "9217f5db79a29953eb74d5343926648285ec7e67"
MODEL_URL = f"https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/{MODEL_REVISION}/qwen2.5-0.5b-instruct-q4_k_m.gguf"


def download(url, path):
    if path.exists():
        print(f"Using existing {path.name}", flush=True)
        return
    partial = path.with_suffix(path.suffix + ".part")
    print(f"Downloading {path.name}", flush=True)
    request = urllib.request.Request(url, headers={"User-Agent": "ScheduleLab/1.0"})
    with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as output:
        while chunk := response.read(1024 * 1024):
            output.write(chunk)
    partial.replace(path)


def main():
    folder = ROOT / ".runtime"
    folder.mkdir(exist_ok=True)
    archive = folder / "llama-b12939-bin-win-cpu-x64.zip"
    model = folder / "qwen2.5-0.5b-instruct-q4_k_m.gguf"
    download(RUNTIME_URL, archive)
    download(MODEL_URL, model)
    binary_folder = folder / "llama"
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            destination = (binary_folder / name).resolve()
            if not destination.is_relative_to(binary_folder.resolve()):
                raise ValueError("Unsafe archive path")
        bundle.extractall(binary_folder)
    manifest = {
        "runtime": "llama.cpp b12939 (Windows x64 CPU)",
        "runtime_url": RUNTIME_URL,
        "runtime_sha256": hashlib.file_digest(archive.open("rb"), "sha256").hexdigest(),
        "model": "Qwen2.5-0.5B-Instruct-Q4_K_M",
        "model_revision": MODEL_REVISION,
        "model_url": MODEL_URL,
        "model_sha256": hashlib.file_digest(model.open("rb"), "sha256").hexdigest(),
        "model_bytes": model.stat().st_size,
        "note": "Hashes fingerprint downloaded artifacts; they are not publisher attestations.",
    }
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "runtime_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2), flush=True)


if __name__ == "__main__":
    main()
