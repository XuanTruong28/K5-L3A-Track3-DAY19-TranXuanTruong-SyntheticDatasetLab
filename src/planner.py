"""A public schedule draft, final JSON and one diagnostic repair, with full call accounting."""
import argparse
from datetime import datetime, timezone
import itertools
import json
import os
from pathlib import Path
import time
import urllib.error

from .environment import make_task
from .generate import messages_for, request_completion
from .io_utils import digest, read_jsonl, write_json, write_jsonl
from .verifier import verify

DRAFT_SYSTEM = (
    "Produce a visible working draft schedule, not private thoughts. "
    "Give one complete table with course, teacher, room and slot. Check every pair for room/teacher "
    "overlap, capacity and availability. If a conflict is found, revise the table before presenting "
    "the final draft table. Keep the response concise; no need for JSON. Do not claim success unless checked."
)


def draft_messages(task):
    return [{"role": "system", "content": DRAFT_SYSTEM},
            {"role": "user", "content": "Prepare a draft for this task: " + json.dumps(task, separators=(",", ":"))}]


def final_messages(task, draft):
    messages = messages_for(task)
    if draft["generation_status"] == "ok":
        messages.append({"role": "user", "content": "A draft proposed by the same model is below. It may be wrong. "
                         "Check it against the original task, correct any conflict, and return ONLY the complete JSON schedule.\n"
                         + draft["output"]})
    return messages


def conflict_feedback(task, previous):
    verdict = verify(task, previous.get("output"))
    diagnostic = {"first_error": verdict["reason"], "conflicts": []}
    try:
        parsed = json.loads(previous.get("output") or "null")
        actions = parsed.get("actions", []) if type(parsed) is dict else []
        courses = {c["id"]: c for c in task["courses"]}
        safe = [a for a in actions if type(a) is dict and all(type(a.get(k)) is str for k in ("course", "room", "slot"))
                and a["course"] in courses] if type(actions) is list else []
        for left, right in itertools.combinations(safe, 2):
            if left["slot"] != right["slot"]:
                continue
            if left["room"] == right["room"]:
                diagnostic["conflicts"].append({"kind": "room", "courses": [left["course"], right["course"]],
                                                "room": left["room"], "slot": left["slot"]})
            if courses[left["course"]]["teacher"] == courses[right["course"]]["teacher"]:
                diagnostic["conflicts"].append({"kind": "teacher", "courses": [left["course"], right["course"]],
                                                "slot": left["slot"]})
    except (ValueError, RecursionError):
        pass
    return "Verifier diagnostic, not a solution: " + json.dumps(diagnostic, separators=(",", ":")) + ". Return a complete corrected JSON schedule."


def repair_messages(task, previous):
    messages = messages_for(task)
    if previous["generation_status"] == "ok":
        messages.append({"role": "assistant", "content": previous["output"]})
    messages.append({"role": "user", "content": conflict_feedback(task, previous)})
    return messages


def replay(records, plan):
    config = plan["config"]
    by_id = {r["sample_id"]: r for r in records}
    if len(by_id) != len(records):
        raise ValueError("Duplicate planner records")
    seen, episodes = set(), []
    for seed in plan["task_seeds"]:
        task, _ = make_task(seed)
        previous = None
        references = []
        for stage_index, stage in enumerate(("draft", "final", "repair")):
            if stage == "repair" and verify(task, previous.get("output"))["status"] == "PASS":
                break
            sample_id = f"{task['task_id']}-{stage}"
            if sample_id not in by_id:
                raise ValueError(f"Incomplete planner episode: {sample_id}")
            row = by_id[sample_id]
            expected_messages = draft_messages(task) if stage == "draft" else (
                final_messages(task, previous) if stage == "final" else repair_messages(task, previous))
            max_tokens = plan["draft_max_tokens"] if stage == "draft" else config["max_tokens"]
            if (row["stage"] != stage or row["task"] != task or row["task_hash"] != digest(task)
                    or row["messages"] != expected_messages or row["parent_sample_id"] != (previous["sample_id"] if previous else None)
                    or row["sampling_seed"] != config["generation_seed"] + seed * 3 + stage_index
                    or row["max_tokens"] != max_tokens or row["source"] != "local_llm"
                    or row["model"] != config["model"] or row["temperature"] != config["temperature"]
                    or row["top_p"] != config["top_p"]
                    or row["structured_output"] != (stage != "draft") or row["json_mode"] != (stage != "draft")):
                raise ValueError("Planner provenance or call configuration mismatch")
            if row["generation_status"] not in ("ok", "error"):
                raise ValueError("Unknown planner response status")
            if previous and datetime.fromisoformat(row["timestamp_utc"]) <= datetime.fromisoformat(previous["timestamp_utc"]):
                raise ValueError("Planner response predates its parent")
            if datetime.fromisoformat(row["timestamp_utc"]) <= datetime.fromisoformat(plan["locked_at_utc"]):
                raise ValueError("Planner response predates its plan")
            if stage != "draft" and row["generation_status"] == "ok" and row["verification"] != verify(task, row["output"]):
                raise ValueError("Planner final verdict mismatch")
            if stage == "draft" and "verification" in row:
                raise ValueError("A free-format draft must not be labeled as a final candidate")
            references.append(sample_id)
            seen.add(sample_id)
            previous = row
        verdict = verify(task, previous.get("output"))
        episodes.append({"task_id": task["task_id"], "call_ids": references, "calls_used": len(references),
                         "final_sample_id": previous["sample_id"], "final_pass": verdict["status"] == "PASS",
                         "final_reason": verdict["reason"]})
    if seen != set(by_id):
        raise ValueError("Unexpected planner calls, including possible calls after PASS")
    return episodes


def artifacts(records, plan):
    episodes = replay(records, plan)
    candidates = [r for r in records if r["stage"] != "draft"]
    accepted, rejected, seen = [], [], set()
    for row in candidates:
        if row["generation_status"] != "ok" or verify(row["task"], row.get("output"))["status"] != "PASS":
            rejected.append(row)
            continue
        key = digest({"task": row["task_hash"], "state": row["verification"]["final_state"]})
        if key in seen:
            rejected.append(row)
        else:
            seen.add(key)
            accepted.append(row)
    sft = [{"sample_id": r["sample_id"], "task_id": r["task"]["task_id"],
            "messages": r["messages"] + [{"role": "assistant", "content": r["output"]}]} for r in accepted]
    return {"episodes": episodes, "accepted": accepted, "rejected": rejected, "sft": sft}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--report-dir", required=True)
    parser.add_argument("--plan", default="reports/planner/plan.json")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    if config != plan["config"]:
        raise SystemExit("Planner config differs from plan")
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    raw = output_dir / "raw.jsonl"
    records = list(read_jsonl(raw)) if raw.exists() else []
    run_id = digest({"plan_digest": plan["plan_digest"], "draft_system": DRAFT_SYSTEM, "version": "public-draft-v1"})
    if any(r["run_id"] != run_id for r in records):
        raise ValueError("Planner run mismatch")
    if not args.check:
        write_json(output_dir / "raw.manifest.json", {"run_id": run_id, "plan_digest": plan["plan_digest"], "draft_system": DRAFT_SYSTEM})
        existing = {r["sample_id"]: r for r in records}
        errors = 0
        with raw.open("a", encoding="utf-8", newline="\n") as stream:
            for seed in plan["task_seeds"]:
                task, _ = make_task(seed)
                previous = None
                for index, stage in enumerate(("draft", "final", "repair")):
                    if stage == "repair" and verify(task, previous.get("output"))["status"] == "PASS":
                        break
                    sample_id = f"{task['task_id']}-{stage}"
                    if sample_id in existing:
                        previous = existing[sample_id]
                        continue
                    messages = draft_messages(task) if stage == "draft" else (final_messages(task, previous) if stage == "final" else repair_messages(task, previous))
                    call_config = {**config}
                    if stage == "draft":
                        call_config.update(max_tokens=plan["draft_max_tokens"], structured_output=False, json_mode=False)
                    record = {"sample_id": sample_id, "run_id": run_id, "source": "local_llm", "stage": stage,
                              "task": task, "task_hash": digest(task), "messages": messages,
                              "parent_sample_id": previous["sample_id"] if previous else None,
                              "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                              "sampling_seed": config["generation_seed"] + seed * 3 + index}
                    for key in ("model", "temperature", "top_p", "max_tokens", "structured_output", "json_mode"):
                        record[key] = call_config[key]
                    started = time.monotonic()
                    try:
                        output, finish, usage, actual = request_completion(call_config, messages, record["sampling_seed"], task)
                        record.update(output=output, finish_reason=finish, usage=usage, response_model=actual, generation_status="ok")
                        if stage != "draft":
                            record["verification"] = verify(task, output)
                    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError):
                        record.update(output=None, generation_status="error", generation_error="request_or_response_error")
                        errors += 1
                    record["elapsed_seconds"] = round(time.monotonic() - started, 4)
                    stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                    records.append(record)
                    previous = record
                    print(f"{sample_id}: {record.get('verification', {}).get('status', 'DRAFT' if stage == 'draft' else 'ERROR')}", flush=True)
                    if errors >= 3:
                        raise SystemExit("Three planner request errors; raw records preserved")
    expected = artifacts(records, plan)
    for key, value in expected.items():
        path = output_dir / f"{key}.jsonl"
        if args.check:
            if list(read_jsonl(path)) != value:
                raise ValueError(f"Planner export mismatch: {key}")
        else:
            write_jsonl(path, value)
    result = {"status": "PASS", "experiment_complete": True, "episodes": len(expected["episodes"]),
              "task_success": sum(e["final_pass"] for e in expected["episodes"]), "physical_calls": len(records),
              "drafts_not_counted_as_final_candidates": True, "maximum_calls_per_task": 3}
    path = Path(args.report_dir) / "audit.json"
    if not args.check:
        write_json(path, result)
    elif json.loads(path.read_text(encoding="utf-8")) != result:
        raise ValueError("Planner audit mismatch")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
