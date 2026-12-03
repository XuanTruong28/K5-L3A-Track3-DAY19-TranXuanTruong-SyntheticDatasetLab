"""Lock evaluation inputs before generating any held-out model responses."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.generate import SYSTEM_PROMPT
from src.io_utils import digest, write_json


def main():
    destination = ROOT / "reports" / "evaluation_plan.json"
    if destination.exists():
        raise SystemExit("Evaluation plan already locked; keep it instead of silently replacing it")
    if (ROOT / "data" / "heldout" / "raw.jsonl").exists():
        raise SystemExit("Held-out data already exists; cannot claim this plan predates it")
    config = json.loads((ROOT / "configs" / "heldout.json").read_text(encoding="utf-8"))
    runtime = json.loads((ROOT / "reports" / "runtime_manifest.json").read_text(encoding="utf-8"))
    plan = {"locked_at_utc": datetime.now(timezone.utc).isoformat(),
            "development_task_seeds": list(range(12)), "heldout_task_seeds": list(range(100, 112)),
            "config": config, "config_digest": digest(config), "system_prompt_digest": digest(SYSTEM_PROMPT),
            "model_sha256": runtime["model_sha256"], "model_revision": runtime["model_revision"],
            "random_baseline_attempts_per_task": 100, "random_baseline_seed": 191919,
            "oracle_generated_task_count": 100,
            "selection_rule": "Retain all 12 preselected held-out task seeds, regardless of outcomes",
            "interpretation": "Unseen-task evaluation of a frozen generator, not post-training model generalization"}
    plan["plan_digest"] = digest(plan)
    write_json(destination, plan)
    print("Evaluation locked before held-out generation: task seeds 100-111, 3 attempts each")


if __name__ == "__main__":
    main()
