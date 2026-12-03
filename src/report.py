"""Recalculate honest counts from raw model responses, never from claimed labels."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
from .filter import partition
from .io_utils import digest, read_jsonl, write_json
from .verifier import VERIFIER_VERSION


def summarize(records):
    accepted, rejected = partition(records)
    checked = accepted + rejected
    successful = [r for r in checked if r["generation_status"] == "ok"]
    passed = [r for r in successful if r["verification"]["status"] == "PASS"]
    task_results = defaultdict(list)
    difficulty = defaultdict(Counter)
    for r in checked:
        status = r["verification"]["status"] if r["generation_status"] == "ok" else "ERROR"
        task_results[r["task"]["task_id"]].append(status)
        difficulty[r["task"]["difficulty"]][status] += 1
    failed = len(successful) - len(passed)
    result = {"verifier_version": VERIFIER_VERSION, "raw_records_digest": digest(records),
              "run_ids": sorted({r["run_id"] for r in records}),
              "models": sorted({r["model"] for r in records}),
              "sources": dict(Counter(r["source"] for r in records)),
              "task_count": len(task_results), "total_attempts": len(records),
              "model_responses": len(successful), "generation_errors": len(records) - len(successful),
              "pass_before_dedupe": len(passed), "fail_verification": failed,
              "duplicate_passes": sum(r["filter_reason"] == "duplicate_schedule" for r in rejected),
              "accepted_unique": len(accepted), "rejected_total": len(rejected),
              "pass_rate_responses": len(passed) / len(successful) if successful else None,
              "pass_rate_all_attempts": len(passed) / len(records) if records else None,
              "tasks_with_both_pass_and_fail": sum("PASS" in s and "FAIL" in s for s in task_results.values()),
              "tasks_with_no_pass": sum("PASS" not in s for s in task_results.values()),
              "tasks_all_pass": sum(all(x == "PASS" for x in s) for s in task_results.values()),
              "rejection_reasons": dict(sorted(Counter(r["filter_reason"] for r in rejected).items())),
              "by_difficulty": {k: dict(v) for k, v in sorted(difficulty.items())},
              "per_task": {k: dict(Counter(v)) for k, v in sorted(task_results.items())},
              "total_generation_seconds": round(sum(r["elapsed_seconds"] for r in records), 4),
              "usage_totals": {key: sum(r.get("usage", {}).get(key, 0) for r in successful)
                               for key in ("prompt_tokens", "completion_tokens", "total_tokens")}}
    assert result["total_attempts"] == result["model_responses"] + result["generation_errors"]
    assert result["model_responses"] == result["pass_before_dedupe"] + result["fail_verification"]
    assert result["pass_before_dedupe"] == result["accepted_unique"] + result["duplicate_passes"]
    assert result["total_attempts"] == result["accepted_unique"] + result["rejected_total"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/raw.jsonl")
    parser.add_argument("--output", default="reports/summary.json")
    args = parser.parse_args()
    records = list(read_jsonl(args.input))
    if not records:
        raise SystemExit("No raw records: refusing to report an empty experiment as completed")
    summary = summarize(records)
    write_json(args.output, summary)
    print(f"{summary['total_attempts']} attempts; {summary['pass_before_dedupe']} PASS; "
          f"{summary['accepted_unique']} unique accepted; {summary['rejected_total']} rejected")


if __name__ == "__main__":
    main()
