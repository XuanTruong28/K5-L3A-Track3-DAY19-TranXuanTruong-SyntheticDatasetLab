"""Lock an explicit draft/format/one-repair workflow before a fresh comparison."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.io_utils import digest, write_json


def main():
    path = ROOT / "reports/planner/plan.json"
    if path.exists():
        raise SystemExit("Planner plan already locked")
    if (ROOT / "data/planner").exists():
        raise SystemExit("Cannot lock a plan after planner data exists")
    config = json.loads((ROOT / "configs/planner_baseline.json").read_text(encoding="utf-8"))
    plan = {"locked_at_utc": datetime.now(timezone.utc).isoformat(), "config": config,
            "task_seeds": list(range(400, 412)), "draft_max_tokens": 600, "max_calls_per_task": 3,
            "method": "Visible schedule draft, structured final candidate, at most one all-conflicts diagnostic repair",
            "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                              for name in ("src/environment.py", "src/verifier.py", "src/oracle.py")},
            "baseline": "Three independent JSON candidates from the same 3B model on the same tasks",
            "cost_limitation": "Same maximum API-call budget, different token budget; draft uses up to 600 tokens, final/repair up to 400",
            "selection_rule": "Retain every task and all calls; no tuning after these outcomes"}
    plan["plan_digest"] = digest(plan)
    write_json(path, plan)
    print("Planner comparison locked: task seeds 400-411, maximum three model calls per task")


if __name__ == "__main__":
    main()
