"""Show saved accepted and rejected examples without starting a model."""
import argparse
from pathlib import Path
from .io_utils import read_jsonl
from .verifier import verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default="data")
    args = parser.parse_args()
    folder = Path(args.data_dir)
    accepted = list(read_jsonl(folder / "accepted.jsonl"))
    rejected = list(read_jsonl(folder / "rejected.jsonl"))
    if not accepted:
        raise SystemExit("No accepted examples available")
    record = accepted[0]
    check = verify(record["task"], record["output"])
    print(f"Saved model sample: {record['sample_id']}\nModel: {record['model']}\nReplayed verdict: {check['status']}")
    print("Course   Room   Slot")
    for course, placement in sorted(check["final_state"].items()):
        print(f"{course:8} {placement['room']:6} {placement['slot']}")
    print("\nExamples rejected by verifier:")
    shown = set()
    for item in rejected:
        reason = item["filter_reason"]
        if reason == "duplicate_schedule" or reason in shown:
            continue
        shown.add(reason)
        print(f"  {item['sample_id']}: {reason}")
        if len(shown) == 3:
            break


if __name__ == "__main__":
    main()
