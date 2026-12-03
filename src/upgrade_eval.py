"""Audit the paired local-model upgrade and feedback experiment without running a model."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path

from .evaluate import independent_check, task_diversity
from .filter import partition
from .generate import SYSTEM_PROMPT
from .io_utils import digest, read_jsonl, write_json, write_jsonl
from .repair import audit_repair
from .report import summarize
from .reverify import audit


def locked_plan(root):
    root = Path(root)
    plan = json.loads((root / "reports/upgrade/plan.json").read_text(encoding="utf-8"))
    if digest({k: v for k, v in plan.items() if k != "plan_digest"}) != plan["plan_digest"]:
        raise ValueError("Upgrade plan hash mismatch")
    if digest(SYSTEM_PROMPT) != plan["system_prompt_digest"]:
        raise ValueError("Initial prompt changed after upgrade plan was locked")
    for name, expected in plan["verifier_files_sha256"].items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Task/verifier/oracle changed after upgrade plan: {name}")
    for name in ("05", "15"):
        if json.loads((root / f"configs/upgrade{name}.json").read_text(encoding="utf-8")) != plan["configs"][name]:
            raise ValueError("Upgrade configuration differs from locked plan")
    if {k: v for k, v in plan["configs"]["05"].items() if k != "model"} != {
            k: v for k, v in plan["configs"]["15"].items() if k != "model"}:
        raise ValueError("Model comparison has a non-model configuration confound")
    return plan


def independent_metrics(records):
    summary = summarize(records)
    tasks = sorted({r["task"]["task_id"] for r in records})
    first = [r for r in records if r["attempt"] == 0]
    first_pass = sum(r["generation_status"] == "ok" and r["verification"]["status"] == "PASS" for r in first)
    task_pass = sum(any(r["generation_status"] == "ok" and r["verification"]["status"] == "PASS"
                        for r in records if r["task"]["task_id"] == task_id) for task_id in tasks)
    return {"summary": summary, "first_call_pass_tasks": first_pass,
            "first_call_task_rate": first_pass / len(tasks), "task_success_within_3_calls": task_pass,
            "task_success_rate_within_3_calls": task_pass / len(tasks),
            "saved_call_records": len(records), "maximum_saved_candidates_per_task": 3,
            "record_scope": "Completed raw response/error records; separately recorded interrupted requests are excluded"}


def build_upgrade(root):
    root = Path(root)
    plan = locked_plan(root)
    records = {}
    resources = {}
    sessions = {}
    base_hash = json.loads((root / "reports/runtime_manifest.json").read_text(encoding="utf-8"))["model_sha256"]
    for size in ("05", "15"):
        folder = root / f"data/upgrade/model{size}"
        report = root / f"reports/upgrade/model{size}"
        audit(folder / "raw.jsonl", folder, report / "summary.json")
        rows = list(read_jsonl(folder / "raw.jsonl"))
        expected_pairs = {(seed, attempt) for seed in plan["task_seeds"] for attempt in range(3)}
        if {(r["task"]["seed"], r["attempt"]) for r in rows} != expected_pairs or len(rows) != len(expected_pairs):
            raise ValueError("Upgrade task/attempt selection differs from plan")
        manifest = json.loads((folder / "raw.manifest.json").read_text(encoding="utf-8"))
        if manifest["config"] != plan["configs"][size]:
            raise ValueError("Saved upgrade manifest differs from plan")
        if any(datetime.fromisoformat(r["timestamp_utc"]) <= datetime.fromisoformat(plan["locked_at_utc"]) for r in rows):
            raise ValueError("Upgrade response predates the locked plan")
        runtime = json.loads((report / "runtime_manifest.json").read_text(encoding="utf-8"))
        resource = json.loads((report / "resource_usage.json").read_text(encoding="utf-8"))
        expected_hash = base_hash if size == "05" else plan["model15_sha256"]
        if runtime["model_sha256"] != expected_hash or resource["model_sha256"] != expected_hash:
            raise ValueError("Upgrade model fingerprint mismatch")
        if not resource["server_stopped"] or not resource["pipeline_completed"]:
            raise ValueError("Upgrade runtime did not finish and release the model")
        records[size], resources[size] = rows, resource
        session_path = report / "resource_sessions.json"
        sessions[size] = json.loads(session_path.read_text(encoding="utf-8")) if session_path.exists() else [resource]
    left = {r["sample_id"]: r for r in records["05"]}
    right = {r["sample_id"]: r for r in records["15"]}
    if set(left) != set(right):
        raise ValueError("Model comparison sample IDs are not paired")
    for name in left:
        for field in ("task", "messages", "sampling_seed", "response_schema"):
            if left[name][field] != right[name][field]:
                raise ValueError(f"Model comparison differs in {field}")
    repair_audit = audit_repair(root / "data/upgrade/model15", root / "data/upgrade/repair",
                                root / "reports/upgrade/repair", plan)
    repair = list(read_jsonl(root / "data/upgrade/repair/raw.jsonl"))
    episodes = list(read_jsonl(root / "data/upgrade/repair/episodes.jsonl"))
    repair_resources = json.loads((root / "reports/upgrade/repair/resource_usage.json").read_text(encoding="utf-8"))
    if (not repair_resources["pipeline_completed"] or not repair_resources["server_stopped"]
            or repair_resources["model_sha256"] != plan["model15_sha256"]
            or repair_resources["server_executable_sha256"] != resources["15"]["server_executable_sha256"]):
        raise ValueError("Repair runtime evidence does not match model15")
    for resource in [*resources.values(), repair_resources]:
        if (resource["minimum_free_ram_mb"] < resource["ram_floor_mb"]
                or resource["peak_server_working_set_mb"] > resource["server_working_set_budget_mb"]):
            raise ValueError("Runtime exceeded its declared resource guard")
    historic = []
    for name in ("data/raw.jsonl", "data/heldout/raw.jsonl", "data/pilot/raw.jsonl", "data/unmasked/raw.jsonl"):
        historic += list(read_jsonl(root / name))
    original_tasks = {r["task"]["task_id"] for r in historic}
    upgrade_tasks = sorted({r["task"]["task_id"] for r in records["15"]})
    if original_tasks & set(upgrade_tasks):
        raise ValueError("Upgrade evaluation tasks overlap with earlier tasks")
    all_new = records["05"] + records["15"] + repair
    oracle = independent_check(historic + all_new, 100)
    if oracle["status"] != "PASS":
        raise ValueError("Independent oracle disagrees on upgrade results")
    accepted, rejected = partition(records["15"] + repair)
    sft = [{"sample_id": r["sample_id"], "task_id": r["task"]["task_id"],
            "messages": r["messages"] + [{"role": "assistant", "content": r["output"]}]}
           for r in accepted]
    diversity, baseline = task_diversity(records["15"], 191919, 100)
    first = [r for r in records["15"] if r["attempt"] == 0]
    logical_responses = first + repair
    logical_pass = sum(r["generation_status"] == "ok" and r["verification"]["status"] == "PASS" for r in logical_responses)
    task_success = sum(e["final_pass"] for e in episodes)
    initial_failures = sum(not e["initial_pass"] for e in episodes)
    repaired_tasks = sum(e["final_pass"] and not e["initial_pass"] for e in episodes)
    repair_metrics = {"first_call_pass_tasks": sum(e["initial_pass"] for e in episodes),
                      "task_success_within_3_calls": task_success, "task_count": len(episodes),
                      "task_success_rate_within_3_calls": task_success / len(episodes),
                      "initial_failures": initial_failures, "initial_failures_repaired": repaired_tasks,
                      "actual_new_repair_calls": len(repair), "initial_response_references_reused": len(first),
                      "logical_calls_including_reused_initial": len(logical_responses),
                      "logical_response_pass_rate": logical_pass / len(logical_responses),
                      "new_generation_errors": sum(r["generation_status"] == "error" for r in repair),
                      "logical_usage_totals": {key: sum(r.get("usage", {}).get(key, 0) for r in logical_responses)
                                               for key in ("prompt_tokens", "completion_tokens", "total_tokens")},
                      "logical_elapsed_seconds": round(sum(r["elapsed_seconds"] for r in logical_responses), 4),
                      "maximum_calls_per_task": 3,
                      "interpretation": "Compare task success within the same maximum call budget, not repair response rate vs independent response rate"}
    metrics = {"plan_digest": plan["plan_digest"], "task_count": len(upgrade_tasks),
               "model05": independent_metrics(records["05"]), "model15": independent_metrics(records["15"]),
               "model15_feedback": repair_metrics, "random_baseline": diversity["random_baseline"],
               "model15_diversity": diversity["per_task"], "merged_model15_unique_accepted": len(accepted),
               "merged_model15_rejected": len(rejected), "new_saved_response_records": len(all_new),
               "all_new_model_responses": sum(r["generation_status"] == "ok" for r in all_new),
               "runtime": {"model05": resources["05"], "model15": resources["15"], "feedback": repair_resources},
               "model15_runtime_sessions": sessions["15"],
               "repair_audit": repair_audit, "paired_model_comparison": True,
               "verifier_unchanged_since_plan": True, "evaluation_only_tasks": upgrade_tasks}
    interruption_path = root / "reports/upgrade/model15/interruption.json"
    interrupted = 0
    if interruption_path.exists():
        interruption = json.loads(interruption_path.read_text(encoding="utf-8"))
        interrupted = interruption["inflight_request_without_saved_response"]
        if (interrupted != 1 or interruption["saved_response_records"] != 30
                or not any(not session["pipeline_completed"] and session["server_stopped"] for session in sessions["15"])):
            raise ValueError("Infrastructure interruption does not match preserved session evidence")
        metrics["infrastructure_interruption"] = interruption
    metrics["known_begun_requests_including_interruption"] = len(all_new) + interrupted
    metrics["model05"]["known_begun_requests"] = len(records["05"])
    metrics["model15"]["known_begun_requests"] = len(records["15"]) + interrupted
    metrics["completed_candidate_budget_matched"] = True
    metrics["strict_initiated_request_budget_matched"] = interrupted == 0
    metrics["budget_limitation"] = ("One 1.5B request was interrupted by the memory guard and retried. "
                                     "Paired analyses compare three saved candidates per task; initiated request budgets are not exactly matched."
                                     if interrupted else "No known infrastructure interruptions")
    split = {"purpose": "evaluation_only", "task_ids": upgrade_tasks,
             "overlap_with_historical_tasks": 0,
             "development_training_exports_unchanged": ["data/sft.jsonl", "data/preferences.jsonl"],
             "new_initial_responses_reused_without_duplicate_physical_calls": True}
    return {"metrics": metrics, "oracle": oracle, "accepted": accepted, "rejected": rejected,
            "sft": sft, "baseline": baseline, "split": split}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    root = Path(args.root)
    results = build_upgrade(root)
    paths = {"metrics": "reports/upgrade/comparison.json", "oracle": "reports/upgrade/independent_oracle.json",
             "accepted": "data/upgrade/accepted.jsonl", "rejected": "data/upgrade/rejected.jsonl",
             "sft": "data/upgrade/sft.jsonl", "baseline": "data/upgrade/random_baseline.jsonl",
             "split": "data/upgrade/splits.json"}
    for key, name in paths.items():
        path = root / name
        if args.check:
            saved = list(read_jsonl(path)) if path.suffix == ".jsonl" else json.loads(path.read_text(encoding="utf-8"))
            if saved != results[key]:
                raise ValueError(f"Upgrade artifact mismatch: {name}")
        elif path.suffix == ".jsonl":
            write_jsonl(path, results[key])
        else:
            write_json(path, results[key])
    m = results["metrics"]
    print(f"Upgrade {'checked' if args.check else 'written'}: 0.5B {m['model05']['summary']['pass_before_dedupe']}/36 PASS; "
          f"1.5B {m['model15']['summary']['pass_before_dedupe']}/36 PASS; "
          f"feedback solves {m['model15_feedback']['task_success_within_3_calls']}/{m['task_count']} tasks")


if __name__ == "__main__":
    main()
