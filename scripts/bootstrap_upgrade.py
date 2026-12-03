"""Fetch the pinned official 1.5B model; reuse the existing portable CPU runtime."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bootstrap_model import download
from src.io_utils import write_json

REVISION = "91cad51170dc346986eccefdc2dd33a9da36ead9"
EXPECTED_SHA256 = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
MODEL_NAME = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
MODEL_URL = f"https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/{REVISION}/{MODEL_NAME}"


def main():
    runtime = json.loads((ROOT / "reports/runtime_manifest.json").read_text(encoding="utf-8"))
    model = ROOT / ".runtime" / MODEL_NAME
    download(MODEL_URL, model)
    with model.open("rb") as stream:
        actual_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual_hash != EXPECTED_SHA256:
        raise SystemExit("Official model SHA-256 mismatch; refusing to run")
    runtime.update(model="Qwen2.5-1.5B-Instruct-Q4_K_M", model_revision=REVISION,
                   model_url=MODEL_URL, model_sha256=actual_hash, model_bytes=model.stat().st_size,
                   model_file=f".runtime/{MODEL_NAME}", license="Apache-2.0",
                   license_url="https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/blob/main/LICENSE")
    write_json(ROOT / "reports/models/qwen15.json", runtime)
    print(f"Official 1.5B GGUF verified: {model.stat().st_size} bytes, SHA-256 matches publisher metadata")


if __name__ == "__main__":
    main()
