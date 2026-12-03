"""Reproducible unseen-task evaluation, independent checking and dataset analysis."""
import argparse
from collections import Counter
import copy
from datetime import datetime
import itertools
import json
from pathlib import Path
import random

from .environment import make_task
from .filter import partition
from .generate import SYSTEM_PROMPT
from .io_utils import digest, read_jsonl, write_json, write_jsonl
from .oracle import accepts
from .redteam import cases as adversarial_cases, fixture_task, valid_actions
from .report import summarize
from .reverify import audit
from .verifier import verify


def local_options(task, course):
    teacher = next(t for t in task["teachers"] if t["id"] == course["teacher"])
    return [(room["id"], slot) for room in task["rooms"] for slot in task["slots"]
            if room["capacity"] >= course["students"]
            and slot in course["allowed_slots"] and slot in teacher["available_slots"]]


def count_solutions(task):
    """Count every feasible full schedule, without asking the LLM or changing its outputs."""
    choices = [local_options(task, c) for c in task["courses"]]
    local_product = 1
    for options in choices:
        local_product *= len(options)

    def count(index, rooms, teachers):
        if index == len(choices):
            return 1
        teacher = task["courses"][index]["teacher"]
        return sum(count(index + 1, rooms | {(room, slot)}, teachers | {(teacher, slot)})
                   for room, slot in choices[index]
                   if (room, slot) not in rooms and (teacher, slot) not in teachers)

    return count(0, set(), set()), local_product


def random_baseline(tasks, attempts, seed):
    """Uniform independent local choices, with no global-conflict avoidance or solver."""
    rows = []
    for task in tasks:
        rng = random.Random(seed + task["seed"])
        for attempt in range(attempts):
            actions = []
            for course in task["courses"]:
                room, slot = rng.choice(local_options(task, course))
                actions.append({"course": course["id"], "room": room, "slot": slot})
            output = json.dumps({"actions": actions}, separators=(",", ":"))
            verdict = verify(task, output)
            if (verdict["status"] == "PASS") != accepts(task, output):
                raise ValueError("Random baseline revealed a verifier/oracle disagreement")
            rows.append({"source": "python_random_baseline_not_llm", "task_id": task["task_id"],
                         "task_hash": digest(task), "attempt": attempt, "random_seed": seed + task["seed"],
                         "output": output, "status": verdict["status"], "reason": verdict["reason"]})
    return rows


def paired_mask_comparison(unmasked, masked, unmasked_config, masked_config):
    left_config = {**unmasked_config, "mask_local_constraints": unmasked_config.get("mask_local_constraints", False)}
    right_config = {**masked_config, "mask_local_constraints": masked_config.get("mask_local_constraints", False)}
    if left_config["mask_local_constraints"] or not right_config["mask_local_constraints"]:
        raise ValueError("Need unmasked and masked configurations in that order")
    if {k: v for k, v in left_config.items() if k != "mask_local_constraints"} != {
            k: v for k, v in right_config.items() if k != "mask_local_constraints"}:
        raise ValueError("Comparison configurations differ beyond the action mask")
    left = {r["sample_id"]: r for r in unmasked}
    right = {r["sample_id"]: r for r in masked}
    if set(left) != set(right) or len(left) != len(unmasked) or len(right) != len(masked):
        raise ValueError("Paired comparison requires identical, unique sample IDs")
    outcomes = Counter()
    for sample_id in sorted(left):
        a, b = left[sample_id], right[sample_id]
        if a["task"] != b["task"] or a["messages"] != b["messages"] or a["sampling_seed"] != b["sampling_seed"]:
            raise ValueError("Comparison task, prompt or sampling seed mismatch")
        if a["generation_status"] != "ok" or b["generation_status"] != "ok":
            raise ValueError("Request errors cannot be silently dropped from paired comparison")
        av, bv = accepts(a["task"], a["output"]), accepts(b["task"], b["output"])
        outcomes[f"{'pass' if av else 'fail'}_to_{'pass' if bv else 'fail'}"] += 1
    return {"paired_attempts": len(left), "only_configuration_difference": "mask_local_constraints",
            "matched_task_prompt_sampling_seed": True, "paired_outcomes": dict(outcomes),
            "interpretation": "Effect of constrained decoding on these saved attempts; not proof of better unaided reasoning"}


def preference_pairs(records):
    positives, negatives = partition(records)
    first_positive = {}
    for record in sorted(positives, key=lambda r: r["sample_id"]):
        first_positive.setdefault(record["task_hash"], record)
    pairs = []
    for negative in sorted(negatives, key=lambda r: r["sample_id"]):
        positive = first_positive.get(negative["task_hash"])
        if (positive is None or negative["generation_status"] != "ok"
                or negative["verification"]["status"] != "FAIL"):
            continue
        if positive["messages"] != negative["messages"]:
            raise ValueError("Preference pair prompts do not match")
        pairs.append({"prompt": positive["messages"],
                      "chosen": [{"role": "assistant", "content": positive["output"]}],
                      "rejected": [{"role": "assistant", "content": negative["output"]}],
                      "metadata": {"task_id": positive["task"]["task_id"],
                                   "chosen_sample_id": positive["sample_id"],
                                   "rejected_sample_id": negative["sample_id"],
                                   "label_source": "deterministic_verifier_checked_by_independent_oracle",
                                   "split": "development", "mask_local_constraints": True}})
    return pairs


def independent_check(model_records, generated_task_count):
    totals = Counter()
    mismatches = []
    seen = set()

    def compare(task, output, source):
        key = (digest(task), digest(output))
        if key in seen:
            return
        seen.add(key)
        production = verify(task, output)["status"] == "PASS"
        expected = accepts(task, output)
        totals["cases"] += 1
        totals[source] += 1
        totals["oracle_pass" if expected else "oracle_fail"] += 1
        if production != expected:
            totals["false_acceptances" if production else "false_rejections"] += 1
            if len(mismatches) < 10:
                mismatches.append({"task_id": task["task_id"], "output": output,
                                   "production_pass": production, "oracle_pass": expected})

    for record in model_records:
        if record["generation_status"] == "ok":
            compare(record["task"], record["output"], "real_model_unique_cases")
    for case in adversarial_cases():
        compare(case["task"], case["output"], "adversarial_cases")
    compare(fixture_task(), json.dumps({"actions": valid_actions()}), "positive_controls")
    for seed in range(1000, 1000 + generated_task_count):
        task, witness = make_task(seed)
        compare(task, json.dumps({"actions": witness}), "generated_cases")
        for index in range(len(witness)):
            for room, slot in itertools.product(task["rooms"], task["slots"]):
                candidate = copy.deepcopy(witness)
                candidate[index].update(room=room["id"], slot=slot)
                compare(task, json.dumps({"actions": candidate}), "generated_cases")
    totals.setdefault("false_acceptances", 0)
    totals.setdefault("false_rejections", 0)
    return {"status": "PASS" if not mismatches else "FAIL", "counts": dict(totals),
            "mismatches": mismatches,
            "method": "Separate parser and pairwise specification checker; no production validator imports",
            "limitation": "Finite automated differential checks, not human grading or a proof for all inputs"}


def task_diversity(records, baseline_seed, baseline_attempts):
    accepted, _ = partition(records)
    task_map = {r["task"]["task_id"]: r["task"] for r in records}
    rows = []
    for task_id, task in sorted(task_map.items()):
        valid_count, combinations = count_solutions(task)
        if valid_count <= 0:
            raise ValueError("Evaluation found an unsatisfiable task")
        observed = [r for r in accepted if r["task"]["task_id"] == task_id]
        rows.append({"task_id": task_id, "difficulty": task["difficulty"],
                     "local_action_combinations": combinations, "valid_schedule_count": valid_count,
                     "uniform_local_random_exact_pass_probability": valid_count / combinations,
                     "observed_unique_pass_schedules": len(observed),
                     "observed_valid_solution_coverage": len(observed) / valid_count})
    baseline = random_baseline([task_map[k] for k in sorted(task_map)], baseline_attempts, baseline_seed)
    successes = sum(row["status"] == "PASS" for row in baseline)
    equal_budget = [row for row in baseline if row["attempt"] < 3]
    return {"per_task": rows, "unique_pass_schedules": len(accepted),
            "tasks_with_a_kept_schedule": sum(row["observed_unique_pass_schedules"] > 0 for row in rows),
            "random_baseline": {"source": "python_random_baseline_not_llm", "attempts": len(baseline),
                                "passes": successes, "pass_rate": successes / len(baseline),
                                "exact_task_balanced_pass_probability": sum(
                                    row["uniform_local_random_exact_pass_probability"] for row in rows) / len(rows),
                                "equal_budget_attempts": len(equal_budget),
                                "equal_budget_passes": sum(row["status"] == "PASS" for row in equal_budget)}}, baseline


def build(root):
    root = Path(root)
    for folder, summary in (("data", "reports/summary.json"),
                            ("data/heldout", "reports/heldout/summary.json"),
                            ("data/unmasked", "reports/unmasked_summary.json")):
        audit(root / folder / "raw.jsonl", root / folder, root / summary)
    plan = json.loads((root / "reports/evaluation_plan.json").read_text(encoding="utf-8"))
    plan_payload = {k: v for k, v in plan.items() if k != "plan_digest"}
    if digest(plan_payload) != plan["plan_digest"] or digest(plan["config"]) != plan["config_digest"]:
        raise ValueError("Locked evaluation plan was changed")
    if plan["system_prompt_digest"] != digest(SYSTEM_PROMPT):
        raise ValueError("Prompt changed after evaluation was locked")
    main = list(read_jsonl(root / "data/raw.jsonl"))
    heldout = list(read_jsonl(root / "data/heldout/raw.jsonl"))
    unmasked = list(read_jsonl(root / "data/unmasked/raw.jsonl"))
    main_manifest = json.loads((root / "data/raw.manifest.json").read_text(encoding="utf-8"))
    heldout_manifest = json.loads((root / "data/heldout/raw.manifest.json").read_text(encoding="utf-8"))
    unmasked_manifest = json.loads((root / "data/unmasked/raw.manifest.json").read_text(encoding="utf-8"))
    if sorted({r["task"]["seed"] for r in main}) != plan["development_task_seeds"]:
        raise ValueError("Development tasks differ from the locked plan")
    if json.loads((root / "config.json").read_text(encoding="utf-8")) != main_manifest["config"]:
        raise ValueError("Current development config differs from the saved experiment")
    if json.loads((root / "configs/heldout.json").read_text(encoding="utf-8")) != plan["config"]:
        raise ValueError("Current held-out config differs from the locked plan")
    if heldout_manifest["config"] != plan["config"]:
        raise ValueError("Held-out configuration differs from the locked plan")
    if any(datetime.fromisoformat(r["timestamp_utc"]) <= datetime.fromisoformat(plan["locked_at_utc"]) for r in heldout):
        raise ValueError("Plan was not locked before all held-out responses")
    runtime = json.loads((root / "reports/heldout/runtime_manifest.json").read_text(encoding="utf-8"))
    if runtime["model_sha256"] != plan["model_sha256"]:
        raise ValueError("Held-out model differs from the locked model")
    resources = json.loads((root / "reports/heldout/resource_usage.json").read_text(encoding="utf-8"))
    if (resources["model_sha256"] != plan["model_sha256"]
            or resources["server_executable_sha256"] != runtime["server_executable_sha256"]
            or not resources["server_stopped"] or not resources["pipeline_completed"]):
        raise ValueError("Held-out runtime evidence does not match the completed experiment")
    expected = {(seed, attempt) for seed in plan["heldout_task_seeds"]
                for attempt in range(plan["config"]["attempts_per_task"])}
    if {(r["task"]["seed"], r["attempt"]) for r in heldout} != expected or len(heldout) != len(expected):
        raise ValueError("Held-out results are incomplete or selected after seeing outcomes")
    dev_ids = sorted({r["task"]["task_id"] for r in main})
    heldout_ids = sorted({r["task"]["task_id"] for r in heldout})
    if set(dev_ids) & set(heldout_ids) or {r["task_hash"] for r in main} & {r["task_hash"] for r in heldout}:
        raise ValueError("Task leakage across development and held-out evaluation")
    split = {"development_task_ids": dev_ids, "heldout_task_ids": heldout_ids,
             "development_raw": "data/raw.jsonl", "heldout_raw": "data/heldout/raw.jsonl",
             "task_id_overlap": 0, "task_hash_overlap": 0,
             "training_exports": ["data/sft.jsonl", "data/preferences.jsonl"],
             "heldout_excluded_from_training_exports": True,
             "note": "No model training performed; task split evaluates the frozen data generator"}
    corpus = main + heldout + unmasked + list(read_jsonl(root / "data/pilot/raw.jsonl"))
    oracle_report = independent_check(corpus, plan["oracle_generated_task_count"])
    if oracle_report["status"] != "PASS":
        raise ValueError("Independent checker disagrees with production verifier")
    development, dev_baseline = task_diversity(main, plan["random_baseline_seed"], plan["random_baseline_attempts_per_task"])
    evaluation, heldout_baseline = task_diversity(heldout, plan["random_baseline_seed"], plan["random_baseline_attempts_per_task"])
    preferences = preference_pairs(main)
    for pair in preferences:
        task = next(r["task"] for r in main if r["task"]["task_id"] == pair["metadata"]["task_id"])
        if not accepts(task, pair["chosen"][0]["content"]) or accepts(task, pair["rejected"][0]["content"]):
            raise ValueError("Invalid preference pair labels")
    metrics = {"plan_digest": plan["plan_digest"], "model_sha256": plan["model_sha256"],
               "development": {"summary": summarize(main), **development},
               "heldout": {"summary": summarize(heldout), **evaluation},
               "paired_mask_ablation": paired_mask_comparison(unmasked, main, unmasked_manifest["config"], main_manifest["config"]),
               "preference_pair_count": len(preferences),
               "scope": "Frozen-generator evaluation; no training or model improvement claim",
               "baselines_excluded_from_llm_sample_counts": True}
    return {"metrics": metrics, "oracle": oracle_report, "split": split,
            "preferences": preferences, "baseline": dev_baseline + heldout_baseline}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Recompute and compare saved artifacts without rewriting")
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    root = Path(args.root)
    results = build(root)
    destinations = {"metrics": "reports/evaluation.json", "oracle": "reports/independent_oracle.json",
                    "split": "data/splits.json", "preferences": "data/preferences.jsonl",
                    "baseline": "data/random_baseline.jsonl"}
    for key, relative in destinations.items():
        path = root / relative
        is_jsonl = path.suffix == ".jsonl"
        if args.check:
            saved = list(read_jsonl(path)) if is_jsonl else json.loads(path.read_text(encoding="utf-8"))
            if saved != results[key]:
                raise ValueError(f"Evaluation artifact mismatch: {relative}")
        elif is_jsonl:
            write_jsonl(path, results[key])
        else:
            write_json(path, results[key])
    print(f"Evaluation {'checked' if args.check else 'written'}: "
          f"{results['metrics']['heldout']['summary']['pass_before_dedupe']} held-out PASS; "
          f"{results['oracle']['counts']['cases']} independent checks; "
          f"{len(results['preferences'])} development preference pairs")


if __name__ == "__main__":
    main()
