"""Audit task provenance, saved verdicts, and every exported dataset/report."""
import argparse
import json
from pathlib import Path
from .environment import make_task
from .filter import partition
from .generate import SYSTEM_PROMPT, messages_for, output_schema
from .io_utils import digest, read_jsonl
from .report import summarize
from .verifier import verify


def audit(raw_path, data_dir, summary_path, allow_incomplete=False):
    records = list(read_jsonl(raw_path))
    if not records:
        raise ValueError("Empty experiment")
    manifest = json.loads(Path(raw_path).with_suffix(".manifest.json").read_text(encoding="utf-8"))
    config = manifest["config"]
    spec = {k: manifest[k] for k in ("config", "system_prompt", "generator_version")}
    if digest(spec) != manifest["run_id"]:
        raise ValueError("Experiment manifest hash mismatch")
    if manifest["system_prompt"] != SYSTEM_PROMPT:
        raise ValueError("Manifest prompt does not match this generator")
    if manifest["generator_version"] not in {"1.0.0", "1.1.0", "1.1.1", "1.2.0"}:
        raise ValueError("Unsupported generator version")
    expected_ids = set()
    for seed in range(config["start_seed"], config["start_seed"] + config["task_count"]):
        task, _ = make_task(seed)
        for attempt in range(config["attempts_per_task"]):
            expected_ids.add(f"{task['task_id']}-a{attempt}")
    actual_ids = {r["sample_id"] for r in records}
    if not actual_ids.issubset(expected_ids) or len(actual_ids) != len(records):
        raise ValueError("Experiment has unexpected or duplicate attempts")
    complete = actual_ids == expected_ids
    if not complete and not allow_incomplete:
        raise ValueError("Experiment is incomplete; use --allow-incomplete only to audit an interrupted run")
    for r in records:
        task, _ = make_task(r["task"]["seed"], r["task"]["difficulty"])
        if r["run_id"] != manifest["run_id"] or r["task"] != task or digest(task) != r["task_hash"]:
            raise ValueError(f"Provenance mismatch: {r['sample_id']}")
        if r["messages"] != messages_for(task):
            raise ValueError("Prompt mismatch or leaked reference")
        if r["sample_id"] != f"{task['task_id']}-a{r['attempt']}" or not 0 <= r["attempt"] < config["attempts_per_task"]:
            raise ValueError("Sample ID does not match task and attempt")
        sampling_seed = config["generation_seed"] + task["seed"] * config["attempts_per_task"] + r["attempt"]
        if r["sampling_seed"] != sampling_seed:
            raise ValueError("Sampling seed mismatch")
        for key in ("model", "temperature", "top_p", "max_tokens", "json_mode"):
            if r[key] != config[key]:
                raise ValueError(f"Sampling metadata mismatch: {key}")
        source = "local_llm" if config["base_url"].startswith("http://127.0.0.1:") else "llm_api"
        if r["source"] != source:
            raise ValueError("Generation source mismatch")
        if r.get("structured_output", False) != config.get("structured_output", False):
            raise ValueError("Structured output setting mismatch")
        if config.get("structured_output"):
            schema = output_schema(task, config.get("mask_local_constraints", False))
            if manifest["generator_version"] == "1.1.0":
                schema["properties"]["actions"]["items"] = False
            if r.get("response_schema") != schema:
                raise ValueError("Response schema mismatch")
        if r.get("mask_local_constraints", False) != config.get("mask_local_constraints", False):
            raise ValueError("Action mask metadata mismatch")
        if r["generation_status"] not in ("ok", "error"):
            raise ValueError("Invalid generation status")
        if r["generation_status"] == "ok" and verify(task, r["output"]) != r["verification"]:
            raise ValueError(f"Saved verification mismatch: {r['sample_id']}")
    accepted, rejected = partition(records)
    for name, expected in (("accepted.jsonl", accepted), ("rejected.jsonl", rejected)):
        if list(read_jsonl(Path(data_dir) / name)) != expected:
            raise ValueError(f"Export mismatch: {name}")
    sft = [{"sample_id": r["sample_id"], "task_id": r["task"]["task_id"],
            "messages": r["messages"] + [{"role": "assistant", "content": r["output"]}]}
           for r in accepted]
    if list(read_jsonl(Path(data_dir) / "sft.jsonl")) != sft:
        raise ValueError("SFT export mismatch")
    if json.loads(Path(summary_path).read_text(encoding="utf-8")) != summarize(records):
        raise ValueError("Summary mismatch")
    return {"status": "PASS", "experiment_complete": complete,
            "missing_attempts": len(expected_ids - actual_ids),
            "records_replayed": len(records), "accepted_checked": len(accepted),
            "rejected_checked": len(rejected), "manifest_checked": True, "exports_and_summary_match": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/raw.jsonl")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--summary", default="reports/summary.json")
    parser.add_argument("--allow-incomplete", action="store_true")
    parser.add_argument("--output", help="Optional audit report JSON")
    args = parser.parse_args()
    result = audit(args.input, args.data_dir, args.summary, args.allow_incomplete)
    if args.output:
        from .io_utils import write_json
        write_json(args.output, result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
