import json
import unittest

from src.environment import make_task
from src.io_utils import digest
from src.upgrade_eval import independent_metrics
from src.verifier import verify


class UpgradeMetricTests(unittest.TestCase):
    def records(self):
        task, witness = make_task(0)
        rows = []
        for attempt, actions in enumerate(([], witness, [])):
            output = json.dumps({"actions": actions})
            rows.append({"sample_id": f"metric-fixture-a{attempt}", "task": task, "task_hash": digest(task),
                         "attempt": attempt, "run_id": "unit-test", "model": "NOT_A_REAL_MODEL",
                         "source": "unit_test_fixture", "generation_status": "ok", "output": output,
                         "verification": verify(task, output), "elapsed_seconds": 0, "usage": {}})
        return rows

    def test_response_rate_first_call_and_task_success_are_distinct(self):
        metrics = independent_metrics(self.records())
        self.assertAlmostEqual(metrics["summary"]["pass_rate_responses"], 1 / 3)
        self.assertEqual(metrics["first_call_task_rate"], 0)
        self.assertEqual(metrics["task_success_rate_within_3_calls"], 1)
        self.assertEqual(metrics["saved_call_records"], 3)

    def test_request_error_counts_as_a_call_but_not_a_failed_model_answer(self):
        rows = self.records()
        rows[2].update(generation_status="error", output=None)
        rows[2].pop("verification")
        metrics = independent_metrics(rows)
        self.assertEqual(metrics["saved_call_records"], 3)
        self.assertEqual(metrics["summary"]["generation_errors"], 1)
        self.assertEqual(metrics["summary"]["fail_verification"], 1)
        self.assertAlmostEqual(metrics["summary"]["pass_rate_responses"], 0.5)


if __name__ == "__main__":
    unittest.main()
