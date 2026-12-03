"""Audit draft-assisted scheduling against independent sampling on the same new tasks."""
import argparse
import hashlib
import json
from pathlib import Path

from .evaluate import independent_check
from .io_utils import digest, read_jsonl, write_json
from .planner import DRAFT_SYSTEM, artifacts
from .reverify import audit
from .upgrade_eval import independent_metrics


def build_planner(root):
    root = Path(root)
    plan = json.loads((root / "reports/planner/plan.json").read_text(encoding="utf-8"))
    if digest({k: v for k, v in plan.items() if k != "plan_digest"}) != plan["plan_digest"]:
        raise ValueError("Planner plan changed")
    for name, expected in plan["source_sha256"].items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Task/verifier/oracle changed after planner plan")
    if json.loads((root / "configs/planner_baseline.json").read_text(encoding="utf-8")) != plan["config"]:
        raise ValueError("Planner config changed")
    baseline_dir = root / "data/planner/baseline"
    audit(baseline_dir / "raw.jsonl", baseline_dir, root / "reports/planner/baseline/summary.json")
    baseline = list(read_jsonl(baseline_dir / "raw.jsonl"))
    baseline_manifest = json.loads((baseline_dir / "raw.manifest.json").read_text(encoding="utf-8"))
    expected_candidates = {(seed, attempt) for seed in plan["task_seeds"] for attempt in range(3)}
    if (baseline_manifest["config"] != plan["config"] or len(baseline) != len(expected_candidates)
            or {(r["task"]["seed"], r["attempt"]) for r in baseline} != expected_candidates):
        raise ValueError("Planner baseline candidate budget or sampling configuration mismatch")
    folder = root / "data/planner/workflow"
    records = list(read_jsonl(folder / "raw.jsonl"))
    run_id = digest({"plan_digest": plan["plan_digest"], "draft_system": DRAFT_SYSTEM, "version": "public-draft-v1"})
    expected_manifest = {"run_id": run_id, "plan_digest": plan["plan_digest"], "draft_system": DRAFT_SYSTEM}
    if json.loads((folder / "raw.manifest.json").read_text(encoding="utf-8")) != expected_manifest:
        raise ValueError("Planner manifest mismatch")
    if any(r["run_id"] != run_id for r in records):
        raise ValueError("Planner raw run ID mismatch")
    expected = artifacts(records, plan)
    for key, value in expected.items():
        if list(read_jsonl(folder / f"{key}.jsonl")) != value:
            raise ValueError(f"Planner export mismatch: {key}")
    episodes = expected["episodes"]
    candidates = [r for r in records if r["stage"] != "draft"]
    draft_calls = [r for r in records if r["stage"] == "draft"]
    if len(draft_calls) != len(plan["task_seeds"]) or any(e["calls_used"] > 3 for e in episodes):
        raise ValueError("Planner call budget or draft count mismatch")
    runtime, resources = {}, {}
    for phase in ("baseline", "workflow"):
        report = root / f"reports/planner/{phase}"
        runtime[phase] = json.loads((report / "runtime_manifest.json").read_text(encoding="utf-8"))
        resources[phase] = json.loads((report / "resource_usage.json").read_text(encoding="utf-8"))
        resource = resources[phase]
        if (not resource["server_stopped"] or not resource["pipeline_completed"]
                or resource.get("gpu_offloaded_layers", 0) <= 0
                or resource["gpu_offloaded_layers"] != resource["gpu_total_layers"]):
            raise ValueError("Planner GPU runtime or shutdown not verified")
        if resource["gpu_layers"] != 99 or resource["context_tokens"] != 2048 or resource["minimum_free_ram_mb"] < 3072:
            raise ValueError("Planner backend or RAM policy mismatch")
    for field in ("model_sha256", "server_executable_sha256"):
        if runtime["baseline"][field] != runtime["workflow"][field]:
            raise ValueError("Planner comparison uses different model/backend")
    current_tasks = {r["task"]["task_id"] for r in baseline}
    if current_tasks != {e["task_id"] for e in episodes} or {r["task"]["seed"] for r in baseline} != set(plan["task_seeds"]):
        raise ValueError("Planner task pairing mismatch")
    corpus = []
    for name in ("data/raw.jsonl", "data/heldout/raw.jsonl", "data/pilot/raw.jsonl", "data/unmasked/raw.jsonl",
                 "data/upgrade/model05/raw.jsonl", "data/upgrade/model15/raw.jsonl", "data/upgrade/repair/raw.jsonl",
                 "data/model3/raw.jsonl", "data/gpu_study/model15/raw.jsonl", "data/gpu_study/model3/raw.jsonl"):
        corpus += list(read_jsonl(root / name))
    if current_tasks & {r["task"]["task_id"] for r in corpus}:
        raise ValueError("Planner tasks overlap earlier studies")
    oracle = independent_check(corpus + baseline + candidates, 100)
    if oracle["status"] != "PASS":
        raise ValueError("Independent checker disagrees with planner final candidates")
    successes = sum(e["final_pass"] for e in episodes)
    metrics = {"plan_digest": plan["plan_digest"], "baseline": independent_metrics(baseline),
               "workflow": {"task_count": len(episodes), "task_success": successes,
                            "task_success_rate": successes / len(episodes), "physical_calls": len(records),
                            "draft_calls": len(draft_calls), "final_candidate_calls": len(candidates),
                            "successful_final_candidates": len(expected["accepted"]),
                            "first_final_success": sum(r["stage"] == "final" and r.get("verification", {}).get("status") == "PASS" for r in records),
                            "repair_success": sum(r["stage"] == "repair" and r.get("verification", {}).get("status") == "PASS" for r in records),
                            "generation_errors": sum(r["generation_status"] != "ok" for r in records),
                            "max_calls_per_task": 3,
                            "reported_usage": {key: sum(r.get("usage", {}).get(key, 0) for r in records)
                                               for key in ("prompt_tokens", "completion_tokens", "total_tokens")},
                            "elapsed_seconds": round(sum(r["elapsed_seconds"] for r in records), 4)},
               "cost_limitation": plan["cost_limitation"], "drafts_counted_in_cost_not_candidate_pass_rate": True,
               "no_reference_solution_in_feedback": True, "runtime": resources,
               "scope": "Fixed model, new task split, different workflows and token budgets; no training or general superiority claim"}
    return {"metrics": metrics, "oracle": oracle}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = Path(args.root)
    result = build_planner(root)
    for key, name in (("metrics", "reports/planner/comparison.json"), ("oracle", "reports/planner/independent_oracle.json")):
        path = root / name
        if args.check:
            if json.loads(path.read_text(encoding="utf-8")) != result[key]:
                raise ValueError(f"Planner comparison artifact mismatch: {name}")
        else:
            write_json(path, result[key])
    d = result["metrics"]
    print(f"Planner {'checked' if args.check else 'written'}: independent {d['baseline']['task_success_within_3_calls']}/12 tasks; "
          f"workflow {d['workflow']['task_success']}/12 tasks in {d['workflow']['physical_calls']} calls including drafts")


if __name__ == "__main__":
    main()
