"""Pin and fetch the official Qwen2.5 3B GGUF without replacing prior experiments."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bootstrap_model import download
from src.generate import SYSTEM_PROMPT
from src.io_utils import digest, read_jsonl, write_json

REVISION = "7dabda4d13d513e3e842b20f0d435c732f172cbe"
MODEL_SHA256 = "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d"
FILENAME = "qwen2.5-3b-instruct-q4_k_m.gguf"
URL = f"https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/{REVISION}/{FILENAME}"


def main():
    config = json.loads((ROOT / "configs/model3.json").read_text(encoding="utf-8"))
    baseline = list(read_jsonl(ROOT / "data/upgrade/model15/raw.jsonl"))
    plan_path = ROOT / "reports/model3/plan.json"
    if not plan_path.exists():
        if (ROOT / "data/model3/raw.jsonl").exists():
            raise SystemExit("Cannot lock a plan after model3 responses already exist")
        plan = {"locked_at_utc": datetime.now(timezone.utc).isoformat(), "config": config,
                "baseline_records_digest": digest(baseline), "system_prompt_digest": digest(SYSTEM_PROMPT),
                "model_revision": REVISION, "model_sha256": MODEL_SHA256,
                "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                                  for name in ("src/environment.py", "src/verifier.py", "src/oracle.py")},
                "scope": "Exploratory model selection on the existing fixed comparison benchmark, not a new unseen-task test",
                "rule": "Retain all 12 tasks and three sample IDs per task, regardless of results",
                "resource_policy": {"threads": 2, "context": 2048, "working_set_budget_mb": 3584,
                                    "ram_floor_mb": 3072, "minimum_free_mb": 6144}}
        plan["plan_digest"] = digest(plan)
        write_json(plan_path, plan)
    else:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        if (plan["config"] != config or plan["baseline_records_digest"] != digest(baseline)
                or digest({k: v for k, v in plan.items() if k != "plan_digest"}) != plan["plan_digest"]):
            raise SystemExit("Existing model3 plan differs; refusing to replace it")
    path = ROOT / ".runtime" / FILENAME
    download(URL, path)
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != MODEL_SHA256:
        raise SystemExit("3B model SHA-256 mismatch")
    runtime = json.loads((ROOT / "reports/runtime_manifest.json").read_text(encoding="utf-8"))
    runtime.update(model="Qwen2.5-3B-Instruct-Q4_K_M", model_revision=REVISION,
                   model_url=URL, model_sha256=actual, model_bytes=path.stat().st_size,
                   model_file=f".runtime/{FILENAME}", license="qwen-research",
                   license_url=f"https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/blob/{REVISION}/LICENSE")
    write_json(ROOT / "reports/models/qwen25_3b.json", runtime)
    print(f"Official 3B model verified: {path.stat().st_size} bytes; plan preserved")


if __name__ == "__main__":
    main()
