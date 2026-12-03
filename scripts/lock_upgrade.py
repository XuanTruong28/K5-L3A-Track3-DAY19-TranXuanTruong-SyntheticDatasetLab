"""Lock new task seeds, paired budgets and feedback policy before any upgrade inference."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.generate import SYSTEM_PROMPT
from src.io_utils import digest, write_json


def main():
    destination = ROOT / "reports/upgrade/plan.json"
    if destination.exists():
        raise SystemExit("Upgrade plan already locked; no overwrite")
    if any((ROOT / f"data/upgrade/{name}/raw.jsonl").exists() for name in ("model05", "model15", "repair")):
        raise SystemExit("Upgrade responses already exist; cannot backdate evaluation plan")
    configs = {name: json.loads((ROOT / f"configs/upgrade{name}.json").read_text(encoding="utf-8")) for name in ("05", "15")}
    policy = {"version": "verifier-feedback-v1", "max_calls_per_task": 3,
              "initial_response": "Reuse model15 independent attempt 0 exactly; count as one logical call",
              "repair_context": "Original task + most recent failed output + deterministic verifier diagnostic",
              "feedback": "Error code, failing step, offending action, accepted prefix state; no solution or suggested assignment",
              "sampling_seed": "Use the same task-specific seed as the corresponding independent attempt",
              "stop": "Stop on first PASS or after two repairs; keep every real response"}
    verifier_files = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                      for name in ("src/verifier.py", "src/environment.py", "src/oracle.py")}
    plan = {"locked_at_utc": datetime.now(timezone.utc).isoformat(), "task_seeds": list(range(200, 212)),
            "configs": configs, "system_prompt_digest": digest(SYSTEM_PROMPT), "policy": policy,
            "verifier_files_sha256": verifier_files,
            "model15_revision": "91cad51170dc346986eccefdc2dd33a9da36ead9",
            "model15_sha256": "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
            "metrics": ["first_call_success", "task_success_within_3_calls", "per_response_pass_rate",
                        "actual_new_calls", "logical_calls", "tokens", "elapsed_seconds", "RAM", "unique_schedules"],
            "selection_rule": "All seeds retained; no prompt or verifier tuning after viewing these outcomes",
            "split": "New evaluation tasks, excluded from development training exports"}
    plan["plan_digest"] = digest(plan)
    write_json(destination, plan)
    print("Upgrade locked: seeds 200-211, 0.5B vs 1.5B, plus at most two feedback repairs")


if __name__ == "__main__":
    main()
