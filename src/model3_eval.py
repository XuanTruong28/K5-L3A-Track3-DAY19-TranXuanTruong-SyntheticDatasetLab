"""Offline audit of the exploratory 3B vs 1.5B paired candidate comparison."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path

from .evaluate import independent_check
from .generate import SYSTEM_PROMPT
from .io_utils import digest, read_jsonl, write_json
from .reverify import audit
from .upgrade_eval import independent_metrics


def paired_model_check(baseline, current, old_config, config):
    if {k: v for k, v in config.items() if k != "model"} != {
            k: v for k, v in old_config.items() if k != "model"}:
        raise ValueError("3B comparison differs beyond model identity")
    left, right = ({r["sample_id"]: r for r in rows} for rows in (baseline, current))
    if set(left) != set(right) or len(left) != len(baseline) or len(right) != len(current):
        raise ValueError("3B samples are not uniquely paired with the baseline")
    for name in left:
        for field in ("task", "messages", "sampling_seed", "response_schema"):
            if left[name][field] != right[name][field]:
                raise ValueError(f"3B comparison differs in {field}")
    return True


def build_model3(root):
    root = Path(root)
    plan = json.loads((root / "reports/model3/plan.json").read_text(encoding="utf-8"))
    if digest({k: v for k, v in plan.items() if k != "plan_digest"}) != plan["plan_digest"]:
        raise ValueError("Model3 plan changed")
    if digest(SYSTEM_PROMPT) != plan["system_prompt_digest"]:
        raise ValueError("Initial prompt changed after model3 plan")
    for path, expected in plan["source_sha256"].items():
        if hashlib.sha256((root / path).read_bytes()).hexdigest() != expected:
            raise ValueError("Task or verifier changed after model3 plan")
    config = json.loads((root / "configs/model3.json").read_text(encoding="utf-8"))
    if config != plan["config"]:
        raise ValueError("Model3 config differs from locked plan")
    data_dir = root / "data/model3"
    report_dir = root / "reports/model3"
    audit(data_dir / "raw.jsonl", data_dir, report_dir / "summary.json")
    baseline_dir = root / "data/upgrade/model15"
    audit(baseline_dir / "raw.jsonl", baseline_dir, root / "reports/upgrade/model15/summary.json")
    baseline = list(read_jsonl(baseline_dir / "raw.jsonl"))
    current = list(read_jsonl(data_dir / "raw.jsonl"))
    if digest(baseline) != plan["baseline_records_digest"]:
        raise ValueError("Model3 baseline data differs from locked plan")
    old_config = json.loads((baseline_dir / "raw.manifest.json").read_text(encoding="utf-8"))["config"]
    manifest_config = json.loads((data_dir / "raw.manifest.json").read_text(encoding="utf-8"))["config"]
    if manifest_config != config:
        raise ValueError("Saved model3 config differs from plan")
    paired_model_check(baseline, current, old_config, config)
    if any(datetime.fromisoformat(r["timestamp_utc"]) <= datetime.fromisoformat(plan["locked_at_utc"]) for r in current):
        raise ValueError("Model3 plan must precede every response")
    runtime = json.loads((report_dir / "runtime_manifest.json").read_text(encoding="utf-8"))
    resource = json.loads((report_dir / "resource_usage.json").read_text(encoding="utf-8"))
    if (runtime["model_sha256"] != plan["model_sha256"] or resource["model_sha256"] != plan["model_sha256"]
            or not resource["server_stopped"] or not resource["pipeline_completed"]):
        raise ValueError("Model3 runtime fingerprint or completion mismatch")
    for key in ("threads", "working_set_budget_mb", "ram_floor_mb"):
        resource_key = "server_working_set_budget_mb" if key == "working_set_budget_mb" else key
        if resource[resource_key] != plan["resource_policy"][key]:
            raise ValueError("Runtime policy differs from plan")
    baseline_runtime = json.loads((root / "reports/upgrade/model15/runtime_manifest.json").read_text(encoding="utf-8"))
    if (runtime["server_executable_sha256"] != baseline_runtime["server_executable_sha256"]
            or resource["context_tokens"] != plan["resource_policy"]["context"]
            or resource["gpu_layers"] != 0
            or resource["free_ram_start_mb"] < plan["resource_policy"]["minimum_free_mb"]
            or resource["minimum_free_ram_mb"] < resource["ram_floor_mb"]
            or resource["peak_server_working_set_mb"] > resource["server_working_set_budget_mb"]):
        raise ValueError("Model3 backend or resource evidence differs from plan")
    corpus = []
    for path in ("data/raw.jsonl", "data/heldout/raw.jsonl", "data/pilot/raw.jsonl", "data/unmasked/raw.jsonl",
                 "data/upgrade/model05/raw.jsonl", "data/upgrade/model15/raw.jsonl", "data/upgrade/repair/raw.jsonl"):
        corpus += list(read_jsonl(root / path))
    oracle = independent_check(corpus + current, 100)
    if oracle["status"] != "PASS":
        raise ValueError("Oracle disagreement on model3 corpus")
    old, new = independent_metrics(baseline), independent_metrics(current)
    metrics = {"plan_digest": plan["plan_digest"], "scope": plan["scope"],
               "model15": old, "model3": new,
               "pass_rate_percentage_point_change": 100 * (new["summary"]["pass_rate_responses"] - old["summary"]["pass_rate_responses"]),
               "task_success_change": new["task_success_within_3_calls"] - old["task_success_within_3_calls"],
               "paired_task_prompt_seed_schema": True, "verifier_unchanged": True,
               "baseline_infrastructure_interrupted_requests": 1,
               "budget_limitation": "Same saved-candidate budget; baseline 1.5B includes one previously documented interrupted request and retry",
               "runtime": resource, "model3_data_directory": "data/model3"}
    return {"metrics": metrics, "oracle": oracle}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = Path(args.root)
    result = build_model3(root)
    for key, path in (("metrics", "reports/model3/comparison.json"), ("oracle", "reports/model3/independent_oracle.json")):
        destination = root / path
        if args.check:
            if json.loads(destination.read_text(encoding="utf-8")) != result[key]:
                raise ValueError(f"Model3 artifact mismatch: {path}")
        else:
            write_json(destination, result[key])
    d = result["metrics"]["model3"]
    print(f"Model3 {'checked' if args.check else 'written'}: {d['summary']['pass_before_dedupe']}/36 PASS, "
          f"{d['task_success_within_3_calls']}/12 tasks solved")


if __name__ == "__main__":
    main()
