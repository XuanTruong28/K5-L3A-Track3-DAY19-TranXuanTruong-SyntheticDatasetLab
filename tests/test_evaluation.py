import copy
import itertools
import json
import unittest
from unittest.mock import patch

from src.environment import make_task
from src.evaluate import (count_solutions, independent_check, paired_mask_comparison,
                          preference_pairs, random_baseline)
from src.generate import messages_for
from src.io_utils import digest
from src.oracle import accepts
from src.redteam import cases, fixture_task, valid_actions
from src.verifier import verify


def record(identifier, task, actions):
    output = json.dumps({"actions": actions})
    return {"sample_id": identifier, "task": task, "task_hash": digest(task),
            "output": output, "generation_status": "ok", "messages": messages_for(task),
            "sampling_seed": 42, "verification": verify(task, output)}


class IndependentOracleTests(unittest.TestCase):
    def test_oracle_rejects_adversarial_cases_and_accepts_control(self):
        for case in cases():
            with self.subTest(case=case["name"]):
                self.assertFalse(accepts(case["task"], case["output"]))
        self.assertTrue(accepts(fixture_task(), json.dumps({"actions": valid_actions()})))

    def test_exact_solution_count_agrees_with_full_enumeration(self):
        task = fixture_task()
        options = list(itertools.product(("R1", "R2"), ("S1", "S2", "S3")))
        count = 0
        for placements in itertools.product(options, repeat=3):
            actions = [{"course": f"C{i+1}", "room": room, "slot": slot}
                       for i, (room, slot) in enumerate(placements)]
            count += accepts(task, json.dumps({"actions": actions}))
        self.assertEqual(count, 12)
        self.assertEqual(count_solutions(task), (12, 32))

    def test_independent_audit_detects_deliberately_broken_production_grader(self):
        with patch("src.evaluate.verify", return_value={"status": "PASS"}):
            report = independent_check([], 0)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["counts"]["false_acceptances"], 22)

    def test_generated_cases_have_both_positive_and_negative_examples(self):
        report = independent_check([], 3)
        self.assertEqual(report["status"], "PASS")
        self.assertGreater(report["counts"]["oracle_pass"], 0)
        self.assertGreater(report["counts"]["oracle_fail"], 0)


class EvaluationTests(unittest.TestCase):
    def test_random_baseline_reproduces_and_is_labeled_separately(self):
        task, _ = make_task(0)
        first = random_baseline([task], 8, 191919)
        self.assertEqual(first, random_baseline([task], 8, 191919))
        self.assertTrue(all(r["source"] == "python_random_baseline_not_llm" for r in first))

    def test_pairs_use_same_task_pass_and_fail_and_never_duplicate_as_negative(self):
        task, witness = make_task(0)
        positive = record("positive", task, witness)
        duplicate = record("duplicate", task, list(reversed(witness)))
        negative = record("negative", task, [])
        result = preference_pairs([positive, duplicate, negative])
        self.assertEqual(len(result), 1)
        self.assertTrue(accepts(task, result[0]["chosen"][0]["content"]))
        self.assertFalse(accepts(task, result[0]["rejected"][0]["content"]))
        self.assertEqual(result[0]["metadata"]["rejected_sample_id"], "negative")

    def test_paired_comparison_rejects_a_temperature_confound(self):
        config = {"temperature": 0.8, "mask_local_constraints": False}
        with self.assertRaisesRegex(ValueError, "differ beyond"):
            paired_mask_comparison([], [], config, {"temperature": 0.9, "mask_local_constraints": True})

    def test_paired_comparison_rejects_mismatched_sampling_seeds(self):
        task, witness = make_task(0)
        left = record("same", task, witness)
        right = copy.deepcopy(left)
        right["sampling_seed"] = 43
        with self.assertRaisesRegex(ValueError, "sampling seed mismatch"):
            paired_mask_comparison([left], [right], {"mask_local_constraints": False}, {"mask_local_constraints": True})


if __name__ == "__main__":
    unittest.main()
