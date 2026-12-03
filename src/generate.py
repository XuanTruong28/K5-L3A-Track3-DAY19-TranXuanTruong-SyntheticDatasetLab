"""Real local-model sampling. Append each response immediately; resume by sample ID."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request

from .environment import make_task
from .io_utils import digest, read_jsonl, write_json
from .reference import solve
from .verifier import verify

SYSTEM_PROMPT = (
    'You are a course scheduling agent. Return ONLY one JSON object: '
    '{"actions":[{"course":"C1","room":"R1","slot":"S1"},...]}. '
    'Use exactly one action per course. Use only IDs from the task. '
    'Each course must use an allowed slot and an available slot for its teacher. '
    'The room capacity must be at least the students count. '
    'No room or teacher can be used twice in the same slot. '
    'Do not include explanations, markdown, success flags, or final_state.'
)


def messages_for(task):
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "Schedule this task: " + json.dumps(task, separators=(",", ":"))}]


def output_schema(task, mask_local_constraints=False):
    """Bound actions; optional local masks never solve cross-course conflicts."""
    items = []
    teachers = {t["id"]: t["available_slots"] for t in task["teachers"]}
    for course in task["courses"]:
        rooms = [r["id"] for r in task["rooms"]
                 if not mask_local_constraints or r["capacity"] >= course["students"]]
        slots = [s for s in task["slots"] if not mask_local_constraints or
                 (s in course["allowed_slots"] and s in teachers[course["teacher"]])]
        items.append({"type": "object", "properties": {
            "course": {"const": course["id"]},
            "room": {"type": "string", "enum": rooms},
            "slot": {"type": "string", "enum": slots}},
            "required": ["course", "room", "slot"], "additionalProperties": False})
    return {"type": "object", "properties": {"actions": {
        "type": "array", "prefixItems": items,
        "minItems": len(items), "maxItems": len(items)}},
        "required": ["actions"], "additionalProperties": False}


def request_completion(config, messages, seed, task):
    payload = {"model": config["model"], "messages": messages,
               "temperature": config["temperature"], "top_p": config["top_p"],
               "max_tokens": config["max_tokens"], "seed": seed, "stream": False}
    if config.get("structured_output"):
        payload["response_format"] = {"type": "json_schema", "json_schema": {
            "name": "course_schedule", "strict": True,
            "schema": output_schema(task, config.get("mask_local_constraints", False))}}
    elif config.get("json_mode"):
        payload["response_format"] = {"type": "json_object"}
    headers = {"Content-Type": "application/json"}
    # Optional key stays in memory; never stored in records or error details.
    if os.environ.get("LAB_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["LAB_API_KEY"]
    request = urllib.request.Request(config["base_url"].rstrip("/") + "/chat/completions",
                                     data=json.dumps(payload).encode(), headers=headers)
    with urllib.request.urlopen(request, timeout=config["timeout_seconds"]) as response:
        answer = json.load(response)
    choice = answer["choices"][0]
    output = choice["message"]["content"]
    if not isinstance(output, str):
        raise ValueError("Model response content is not a string")
    return output, choice.get("finish_reason"), answer.get("usage", {}), answer.get("model")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--output", default="data/raw.jsonl")
    parser.add_argument("--task-count", type=int)
    parser.add_argument("--attempts", type=int)
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    if args.task_count is not None:
        config["task_count"] = args.task_count
    if args.attempts is not None:
        config["attempts_per_task"] = args.attempts
    if config["task_count"] < 1 or config["attempts_per_task"] < 1:
        parser.error("task count and attempts must be positive")
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    spec = {"config": config, "system_prompt": SYSTEM_PROMPT, "generator_version": "1.2.0"}
    run_id = digest(spec)
    old_records = list(read_jsonl(output_path)) if output_path.exists() else []
    if any(r["run_id"] != run_id for r in old_records):
        raise SystemExit("Output contains a different experiment. Choose a new --output path.")
    existing = {r["sample_id"] for r in old_records}
    if len(existing) != len(old_records):
        raise SystemExit("Duplicate sample IDs in existing output")
    write_json(output_path.with_suffix(".manifest.json"), {"run_id": run_id, **spec})
    failures = 0
    with output_path.open("a", encoding="utf-8", newline="\n") as stream:
        for task_seed in range(config["start_seed"], config["start_seed"] + config["task_count"]):
            task, _ = make_task(task_seed)
            reference = solve(task)
            if reference is None or verify(task, json.dumps({"actions": reference}))["status"] != "PASS":
                raise RuntimeError(f"Task {task['task_id']} failed reference preflight")
            messages = messages_for(task)
            for attempt in range(config["attempts_per_task"]):
                sample_id = f"{task['task_id']}-a{attempt}"
                if sample_id in existing:
                    continue
                seed = config["generation_seed"] + task_seed * config["attempts_per_task"] + attempt
                started = time.monotonic()
                record = {"sample_id": sample_id, "run_id": run_id,
                          "source": "local_llm" if config["base_url"].startswith("http://127.0.0.1:") else "llm_api",
                          "task": task, "task_hash": digest(task), "attempt": attempt,
                          "model": config["model"], "sampling_seed": seed,
                          "temperature": config["temperature"], "top_p": config["top_p"],
                          "max_tokens": config["max_tokens"], "json_mode": config.get("json_mode", False),
                          "messages": messages, "timestamp_utc": datetime.now(timezone.utc).isoformat()}
                record["structured_output"] = config.get("structured_output", False)
                record["mask_local_constraints"] = config.get("mask_local_constraints", False)
                if config.get("structured_output"):
                    record["response_schema"] = output_schema(task, config.get("mask_local_constraints", False))
                try:
                    output, finish_reason, usage, actual_model = request_completion(config, messages, seed, task)
                    record.update(output=output, finish_reason=finish_reason, usage=usage,
                                  response_model=actual_model, generation_status="ok")
                    record["verification"] = verify(task, output)
                except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError):
                    # Do not log exception strings: remote endpoints can echo credentials.
                    record.update(output=None, generation_status="error", generation_error="request_or_response_error")
                    failures += 1
                record["elapsed_seconds"] = round(time.monotonic() - started, 4)
                stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
                label = record.get("verification", {}).get("status", "ERROR")
                reason = record.get("verification", {}).get("reason", record.get("generation_error"))
                print(f"{sample_id}: {label} ({reason}) {record['elapsed_seconds']}s", flush=True)
                if failures >= 3:
                    raise SystemExit("Three request failures. Saved evidence; fix endpoint before resuming.")


if __name__ == "__main__":
    main()
