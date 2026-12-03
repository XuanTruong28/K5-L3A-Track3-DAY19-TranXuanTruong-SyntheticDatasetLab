"""Paired model comparison on new tasks with verified full CUDA offload."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path

from .evaluate import independent_check, task_diversity
from .generate import SYSTEM_PROMPT
from .io_utils import digest, read_jsonl, write_json, write_jsonl
from .model3_eval import paired_model_check
from .reverify import audit
from .upgrade_eval import independent_metrics


def build_gpu_study(root):
    root = Path(root)
    plan = json.loads((root / "reports/gpu_study/plan.json").read_text(encoding="utf-8"))
    if digest({k: v for k, v in plan.items() if k != "plan_digest"}) != plan["plan_digest"]:
        raise ValueError("GPU plan was changed")
    if digest(SYSTEM_PROMPT) != plan["system_prompt_digest"]:
        raise ValueError("GPU experiment prompt changed")
    for name, expected in plan["source_sha256"].items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError("GPU experiment task/verifier/oracle changed")
    rows, configs, resources, runtimes = {}, {}, {}, {}
    expected_pairs = {(seed, attempt) for seed in plan["task_seeds"] for attempt in range(3)}
    for size in ("15", "3"):
        folder = root / f"data/gpu_study/model{size}"
        report = root / f"reports/gpu_study/model{size}"
        audit(folder / "raw.jsonl", folder, report / "summary.json")
        data = list(read_jsonl(folder / "raw.jsonl"))
        config = json.loads((root / f"configs/gpu{size}.json").read_text(encoding="utf-8"))
        manifest = json.loads((folder / "raw.manifest.json").read_text(encoding="utf-8"))
        if config != plan["configs"][size] or manifest["config"] != config:
            raise ValueError("GPU model configuration differs from plan")
        if {(r["task"]["seed"], r["attempt"]) for r in data} != expected_pairs or len(data) != len(expected_pairs):
            raise ValueError("GPU candidates were selected or incomplete")
        if any(datetime.fromisoformat(r["timestamp_utc"]) <= datetime.fromisoformat(plan["locked_at_utc"]) for r in data):
            raise ValueError("GPU plan did not precede its responses")
        runtime = json.loads((report / "runtime_manifest.json").read_text(encoding="utf-8"))
        resource = json.loads((report / "resource_usage.json").read_text(encoding="utf-8"))
        pinned = json.loads((root / ("reports/models/qwen15.json" if size == "15" else "reports/models/qwen25_3b.json")).read_text(encoding="utf-8"))
        if runtime["model_sha256"] != pinned["model_sha256"] or resource["model_sha256"] != pinned["model_sha256"]:
            raise ValueError("GPU model fingerprint mismatch")
        if runtime["cuda_assets_sha256"] != plan["assets_sha256"] or resource["gpu_layers"] != plan["gpu_layers"]:
            raise ValueError("GPU backend differs from plan")
        if (not resource["server_stopped"] or not resource["pipeline_completed"]
                or resource.get("gpu_offloaded_layers", 0) <= 0
                or resource["gpu_offloaded_layers"] != resource["gpu_total_layers"]):
            raise ValueError("Full GPU offload and successful shutdown were not verified")
        if (resource["minimum_free_ram_mb"] < plan["resource_policy"]["ram_floor_mb"]
                or resource["peak_server_working_set_mb"] > plan["resource_policy"]["working_set_budget_mb"]):
            raise ValueError("GPU run exceeded the observed RAM guard")
        rows[size], configs[size], resources[size], runtimes[size] = data, config, resource, runtime
    paired_model_check(rows["15"], rows["3"], configs["15"], configs["3"])
    if runtimes["15"]["server_executable_sha256"] != runtimes["3"]["server_executable_sha256"]:
        raise ValueError("GPU model comparison uses different server executables")
    corpus = []
    historic = ("data/raw.jsonl", "data/heldout/raw.jsonl", "data/pilot/raw.jsonl", "data/unmasked/raw.jsonl",
                "data/upgrade/model05/raw.jsonl", "data/upgrade/model15/raw.jsonl", "data/upgrade/repair/raw.jsonl",
                "data/model3/raw.jsonl")
    for name in historic:
        corpus += list(read_jsonl(root / name))
    old_tasks = {r["task"]["task_id"] for r in corpus}
    new_tasks = {r["task"]["task_id"] for r in rows["3"]}
    if old_tasks & new_tasks:
        raise ValueError("GPU task split overlaps earlier tasks")
    oracle = independent_check(corpus + rows["15"] + rows["3"], 100)
    if oracle["status"] != "PASS":
        raise ValueError("Independent oracle disagrees on GPU outputs")
    diversity, baseline = task_diversity(rows["3"], 191919, 100)
    metrics = {"plan_digest": plan["plan_digest"], "model15": independent_metrics(rows["15"]),
               "model3": independent_metrics(rows["3"]), "same_cuda_backend": True,
               "paired_task_prompt_seed_schema": True, "new_task_split_no_overlap": True,
               "runtime": resources, "random_baseline": diversity["random_baseline"],
               "model3_diversity": diversity["per_task"], "scope": plan["scope"],
               "cpu3_trial": {"saved_records": 2, "missing_candidates": 34, "status": "interrupted_by_RAM_guard_not_an_accuracy_estimate"},
               "main_dataset": "data/gpu_study/model3", "new_saved_call_records": len(rows["15"]) + len(rows["3"])}
    split = {"task_ids": sorted(new_tasks), "task_overlap_with_previous_runs": 0,
             "purpose": "paired_model_evaluation_on_new_tasks", "development_training_exports_unchanged": True}
    return {"metrics": metrics, "oracle": oracle, "baseline": baseline, "split": split}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = Path(args.root)
    results = build_gpu_study(root)
    files = {"metrics": "reports/gpu_study/comparison.json", "oracle": "reports/gpu_study/independent_oracle.json",
             "baseline": "data/gpu_study/random_baseline.jsonl", "split": "data/gpu_study/splits.json"}
    for key, name in files.items():
        path = root / name
        if args.check:
            saved = list(read_jsonl(path)) if path.suffix == ".jsonl" else json.loads(path.read_text(encoding="utf-8"))
            if saved != results[key]:
                raise ValueError(f"GPU artifact mismatch: {name}")
        elif path.suffix == ".jsonl":
            write_jsonl(path, results[key])
        else:
            write_json(path, results[key])
    m = results["metrics"]
    print(f"GPU study {'checked' if args.check else 'written'}: 1.5B {m['model15']['summary']['pass_before_dedupe']}/36; "
          f"3B {m['model3']['summary']['pass_before_dedupe']}/36; "
          f"3B solves {m['model3']['task_success_within_3_calls']}/12 tasks")


if __name__ == "__main__":
    main()
