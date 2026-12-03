"""Reverify raw records and keep unique PASS schedules per task."""
import argparse
import json
from pathlib import Path
from .io_utils import digest, read_jsonl, write_jsonl
from .verifier import verify


def partition(records):
    accepted, rejected, seen = [], [], set()
    sample_ids = set()
    for original in records:
        record = dict(original)
        if record["sample_id"] in sample_ids:
            raise ValueError("Duplicate sample ID in input")
        sample_ids.add(record["sample_id"])
        if digest(record["task"]) != record["task_hash"]:
            raise ValueError("Task hash mismatch")
        if record["generation_status"] != "ok":
            record["filter_reason"] = "generation_error"
            rejected.append(record)
            continue
        record["verification"] = verify(record["task"], record["output"])
        if record["verification"]["status"] != "PASS":
            record["filter_reason"] = record["verification"]["reason"]
            rejected.append(record)
            continue
        # Assignment order does not make a different schedule. Different tasks remain distinct.
        key = digest({"task": record["task_hash"], "schedule": record["verification"]["final_state"]})
        record["schedule_hash"] = key
        if key in seen:
            record["filter_reason"] = "duplicate_schedule"
            rejected.append(record)
        else:
            seen.add(key)
            record["filter_reason"] = "accepted_unique_pass"
            accepted.append(record)
    return accepted, rejected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/raw.jsonl")
    parser.add_argument("--output-dir", default="data")
    args = parser.parse_args()
    accepted, rejected = partition(read_jsonl(args.input))
    folder = Path(args.output_dir)
    write_jsonl(folder / "accepted.jsonl", accepted)
    write_jsonl(folder / "rejected.jsonl", rejected)
    sft = [{"sample_id": r["sample_id"], "task_id": r["task"]["task_id"],
            "messages": r["messages"] + [{"role": "assistant", "content": r["output"]}]}
           for r in accepted]
    write_jsonl(folder / "sft.jsonl", sft)
    print(json.dumps({"accepted": len(accepted), "rejected": len(rejected), "sft": len(sft)}))


if __name__ == "__main__":
    main()
