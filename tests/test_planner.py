import copy
from datetime import datetime, timedelta, timezone
import json
import unittest

from src.environment import make_task
from src.generate import messages_for
from src.io_utils import digest
from src.planner import artifacts, draft_messages, final_messages, repair_messages, replay
from src.redteam import fixture_task, valid_actions
from src.verifier import verify


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.task, self.witness = make_task(0)
        self.config = {"model": "UNIT_TEST_NOT_LLM", "generation_seed": 100, "temperature": 0.8, "top_p": 0.95, "max_tokens": 400}
        self.plan = {"config": self.config, "task_seeds": [0], "draft_max_tokens": 600, "locked_at_utc": "2026-12-03T00:00:00+00:00"}

    def row(self, stage, previous=None, valid=True):
        index = ("draft", "final", "repair").index(stage)
        output = "Visible draft schedule table" if stage == "draft" else json.dumps({"actions": self.witness if valid else []})
        messages = draft_messages(self.task) if stage == "draft" else (final_messages(self.task, previous) if stage == "final" else repair_messages(self.task, previous))
        record = {"sample_id": f"{self.task['task_id']}-{stage}", "stage": stage, "task": self.task,
                  "task_hash": digest(self.task), "messages": messages, "parent_sample_id": previous["sample_id"] if previous else None,
                  "sampling_seed": 100 + index, "max_tokens": 600 if stage == "draft" else 400,
                  "source": "local_llm", "model": self.config["model"], "temperature": 0.8, "top_p": 0.95,
                  "timestamp_utc": f"2026-12-03T00:00:0{index+1}+00:00", "generation_status": "ok", "output": output,
                  "structured_output": stage != "draft", "json_mode": stage != "draft"}
        if stage != "draft":
            record["verification"] = verify(self.task, output)
        return record

    def test_successful_final_uses_two_calls_and_one_candidate(self):
        draft = self.row("draft")
        final = self.row("final", draft)
        result = artifacts([draft, final], self.plan)
        self.assertEqual(result["episodes"][0]["calls_used"], 2)
        self.assertEqual(len(result["accepted"]), 1)
        self.assertEqual(len(result["rejected"]), 0)

    def test_repair_can_succeed_on_third_and_last_call(self):
        draft = self.row("draft")
        final = self.row("final", draft, valid=False)
        repaired = self.row("repair", final)
        episode = replay([draft, final, repaired], self.plan)[0]
        self.assertEqual(episode["calls_used"], 3)
        self.assertTrue(episode["final_pass"])

    def test_free_format_draft_cannot_be_counted_as_pass(self):
        draft = self.row("draft")
        final = self.row("final", draft)
        draft["verification"] = {"status": "PASS"}
        with self.assertRaisesRegex(ValueError, "draft must not"):
            replay([draft, final], self.plan)

    def test_missing_or_unnecessary_repair_is_rejected(self):
        draft = self.row("draft")
        failed = self.row("final", draft, valid=False)
        with self.assertRaisesRegex(ValueError, "Incomplete planner"):
            replay([draft, failed], self.plan)
        passed = self.row("final", draft)
        extra = self.row("repair", failed)
        with self.assertRaisesRegex(ValueError, "Unexpected planner"):
            replay([draft, passed, extra], self.plan)


if __name__ == "__main__":
    unittest.main()
