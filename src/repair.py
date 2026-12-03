"""Model feedback repair with a strict three-call task budget and replayable evidence."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
import urllib.error

from .filter import partition
from .generate import messages_for, output_schema, request_completion
from .io_utils import digest, read_jsonl, write_json, write_jsonl
from .report import summarize
from .verifier import verify


def feedback_for(task, previous):
    verdict = verify(task, previous.get("output"))
    if verdict["status"] == "PASS":
        raise ValueError("A passing schedule must not be repaired")
    diagnostic = {"error": verdict["reason"]}
    if verdict["trajectory"]:
        event = verdict["trajectory"][-1]
        diagnostic.update(failing_step=event["step"], offending_action=event["action"],
                          assignments_before_error=event["before"])
    return ("The previous schedule failed deterministic verification. Diagnostic (not a reference solution): "
            + json.dumps(diagnostic, separators=(",", ":"))
            + ". Return a complete corrected JSON schedule for ALL courses. "
              "Check room and teacher conflicts across every pair of courses. "
              "Earlier assignments may also be changed. Do not return a patch or explanations.")


def repair_messages(task, previous):
    messages = messages_for(task)
    if previous.get("generation_status") == "ok":
        messages.append({"role": "assistant", "content": previous["output"]})
    messages.append({"role": "user", "content": feedback_for(task, previous)})
    return messages


def replay_episodes(initial_records, repair_records, config, max_repairs=2):
    first_responses = [r for r in initial_records if r["attempt"] == 0]
    initial = {r["task"]["seed"]: r for r in first_responses}
    expected_seeds = set(range(config["start_seed"], config["start_seed"] + config["task_count"]))
    if set(initial) != expected_seeds or len(initial) != len(first_responses):
        raise ValueError("Missing initial task responses")
    by_id = {r["sample_id"]: r for r in repair_records}
    if len(by_id) != len(repair_records):
        raise ValueError("Duplicate repair IDs")
    used, episodes = set(), []
    for seed in sorted(initial):
        first = initial[seed]
        task = first["task"]
        current = first
        calls = []
        for round_number in range(1, max_repairs + 1):
            if verify(task, current.get("output"))["status"] == "PASS":
                break
            sample_id = f"{task['task_id']}-repair{round_number}"
            if sample_id not in by_id:
                raise ValueError(f"Incomplete repair episode: {sample_id}")
            record = by_id[sample_id]
            expected_seed = config["generation_seed"] + seed * config["attempts_per_task"] + round_number
            if (record["task"] != task or record["task_hash"] != digest(task)
                    or record["parent_sample_id"] != current["sample_id"]
                    or record["initial_sample_id"] != first["sample_id"]
                    or record["repair_round"] != round_number or record["attempt"] != round_number
                    or record["sampling_seed"] != expected_seed
                    or record["messages"] != repair_messages(task, current)
                    or record["response_schema"] != output_schema(task, True)):
                raise ValueError(f"Repair context/provenance mismatch: {sample_id}")
            for key in ("model", "temperature", "top_p", "max_tokens", "json_mode", "structured_output", "mask_local_constraints"):
                if record[key] != config[key]:
                    raise ValueError(f"Repair sampling metadata mismatch: {key}")
            if record["generation_status"] not in ("ok", "error"):
                raise ValueError("Unknown repair generation status")
            if datetime.fromisoformat(record["timestamp_utc"]) <= datetime.fromisoformat(current["timestamp_utc"]):
                raise ValueError("Repair response does not follow its parent chronologically")
            if record["generation_status"] == "ok" and record["verification"] != verify(task, record["output"]):
                raise ValueError("Repair verdict was altered")
            used.add(sample_id)
            calls.append(sample_id)
            current = record
        first_pass = verify(task, first.get("output"))["status"] == "PASS"
        final_pass = verify(task, current.get("output"))["status"] == "PASS"
        episodes.append({"task_id": task["task_id"], "task_seed": seed,
                         "initial_sample_id": first["sample_id"], "initial_pass": first_pass,
                         "repair_sample_ids": calls, "logical_calls": 1 + len(calls),
                         "final_sample_id": current["sample_id"], "final_pass": final_pass,
                         "final_reason": verify(task, current.get("output"))["reason"]})
    if used != set(by_id):
        raise ValueError("Unexpected repair calls, including possible calls after a PASS")
    return episodes


def artifacts(initial_records, records, config):
    episodes = replay_episodes(initial_records, records, config)
    accepted, rejected = partition(records)
    summary = summarize(records)
    summary.update(task_episode_count=len(episodes), initial_responses_reused=len(episodes),
                   initial_pass_tasks=sum(e["initial_pass"] for e in episodes),
                   final_pass_tasks=sum(e["final_pass"] for e in episodes),
                   logical_calls=sum(e["logical_calls"] for e in episodes),
                   actual_new_repair_calls=len(records), max_calls_per_task=3)
    sft = [{"sample_id": r["sample_id"], "task_id": r["task"]["task_id"],
            "messages": r["messages"] + [{"role": "assistant", "content": r["output"]}]}
           for r in accepted]
    return {"episodes": episodes, "accepted": accepted, "rejected": rejected, "sft": sft, "summary": summary}


def audit_repair(initial_dir, output_dir, report_dir, plan):
    initial_dir, output_dir, report_dir = map(Path, (initial_dir, output_dir, report_dir))
    initial = list(read_jsonl(initial_dir / "raw.jsonl"))
    records = list(read_jsonl(output_dir / "raw.jsonl"))
    manifest = json.loads((output_dir / "raw.manifest.json").read_text(encoding="utf-8"))
    initial_manifest = json.loads((initial_dir / "raw.manifest.json").read_text(encoding="utf-8"))
    if initial_manifest["config"] != plan["configs"]["15"]:
        raise ValueError("Repair initial responses belong to a different configuration")
    payload = {k: v for k, v in manifest.items() if k != "run_id"}
    if (digest(payload) != manifest["run_id"] or manifest["initial_records_digest"] != digest(initial)
            or manifest["plan_digest"] != plan["plan_digest"] or manifest["policy"] != plan["policy"]
            or manifest["config"] != plan["configs"]["15"]):
        raise ValueError("Repair manifest/plan/initial data mismatch")
    for record in records:
        if record["run_id"] != manifest["run_id"] or record["source"] != "local_llm":
            raise ValueError("Repair record run or source mismatch")
        if datetime.fromisoformat(record["timestamp_utc"]) <= datetime.fromisoformat(plan["locked_at_utc"]):
            raise ValueError("Repair response predates the locked plan")
    expected = artifacts(initial, records, manifest["config"])
    for key in ("episodes", "accepted", "rejected", "sft"):
        if list(read_jsonl(output_dir / f"{key}.jsonl")) != expected[key]:
            raise ValueError(f"Repair export mismatch: {key}")
    if json.loads((report_dir / "summary.json").read_text(encoding="utf-8")) != expected["summary"]:
        raise ValueError("Repair summary mismatch")
    return {"status": "PASS", "experiment_complete": True, "actual_new_calls": len(records),
            "episodes_replayed": len(expected["episodes"]), "full_messages_verified": True,
            "no_calls_after_pass": True, "initial_responses_counted_but_not_duplicated": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--initial-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--report-dir", required=True)
    parser.add_argument("--plan", default="reports/upgrade/plan.json")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    output_dir, report_dir = Path(args.output_dir), Path(args.report_dir)
    if config != plan["configs"]["15"] or config["attempts_per_task"] != 3:
        raise SystemExit("Repair configuration does not match locked three-call plan")
    if args.check:
        print(json.dumps(audit_repair(args.initial_dir, output_dir, report_dir, plan), indent=2))
        return
    initial = list(read_jsonl(Path(args.initial_dir) / "raw.jsonl"))
    spec = {"repair_version": "1.0.0", "config": config, "policy": plan["policy"],
            "plan_digest": plan["plan_digest"], "initial_records_digest": digest(initial)}
    run_id = digest(spec)
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_path = output_dir / "raw.jsonl"
    records = list(read_jsonl(raw_path)) if raw_path.exists() else []
    if any(r["run_id"] != run_id for r in records):
        raise SystemExit("Repair output contains a different experiment")
    existing = {r["sample_id"]: r for r in records}
    if len(existing) != len(records):
        raise SystemExit("Duplicate repair IDs")
    write_json(output_dir / "raw.manifest.json", {"run_id": run_id, **spec})
    errors = 0
    with raw_path.open("a", encoding="utf-8", newline="\n") as stream:
        for first in sorted((r for r in initial if r["attempt"] == 0), key=lambda r: r["task"]["seed"]):
            task, previous = first["task"], first
            for round_number in (1, 2):
                if verify(task, previous.get("output"))["status"] == "PASS":
                    break
                sample_id = f"{task['task_id']}-repair{round_number}"
                if sample_id in existing:
                    previous = existing[sample_id]
                    continue
                messages = repair_messages(task, previous)
                seed = config["generation_seed"] + task["seed"] * 3 + round_number
                record = {"sample_id": sample_id, "run_id": run_id, "source": "local_llm",
                          "task": task, "task_hash": digest(task), "attempt": round_number,
                          "repair_round": round_number, "parent_sample_id": previous["sample_id"],
                          "initial_sample_id": first["sample_id"], "sampling_seed": seed,
                          "messages": messages, "response_schema": output_schema(task, True),
                          "timestamp_utc": datetime.now(timezone.utc).isoformat()}
                for key in ("model", "temperature", "top_p", "max_tokens", "json_mode", "structured_output", "mask_local_constraints"):
                    record[key] = config[key]
                started = time.monotonic()
                try:
                    output, finish, usage, actual_model = request_completion(config, messages, seed, task)
                    record.update(output=output, finish_reason=finish, usage=usage, response_model=actual_model,
                                  generation_status="ok", verification=verify(task, output))
                except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError):
                    record.update(output=None, generation_status="error", generation_error="request_or_response_error")
                    errors += 1
                record["elapsed_seconds"] = round(time.monotonic() - started, 4)
                stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
                records.append(record)
                previous = record
                verdict = record.get("verification", {})
                print(f"{sample_id}: {verdict.get('status', 'ERROR')} ({verdict.get('reason', 'request_error')})", flush=True)
                if errors >= 3:
                    raise SystemExit("Three repair request errors; saved raw data, stop and inspect endpoint")
    expected = artifacts(initial, records, config)
    for key in ("episodes", "accepted", "rejected", "sft"):
        write_jsonl(output_dir / f"{key}.jsonl", expected[key])
    write_json(report_dir / "summary.json", expected["summary"])
    result = audit_repair(args.initial_dir, output_dir, report_dir, plan)
    write_json(report_dir / "audit.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
