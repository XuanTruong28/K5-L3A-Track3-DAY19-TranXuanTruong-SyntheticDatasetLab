import copy
import itertools
import json
from pathlib import Path
import tempfile
import unittest

from src.environment import ScheduleEnv, make_task
from src.filter import partition
from src.generate import SYSTEM_PROMPT, messages_for, output_schema
from src.io_utils import digest, read_jsonl, write_json, write_jsonl
from src.redteam import fixture_task, run_redteam, valid_actions
from src.reference import solve
from src.report import summarize
from src.reverify import audit
from src.verifier import final_state_error, verify


class EnvironmentTests(unittest.TestCase):
    def test_deterministic_and_no_global_rng_dependency(self):
        original = make_task(19)
        make_task(18)
        self.assertEqual(original, make_task(19))

    def test_hundred_tasks_have_valid_witness_and_independent_solution(self):
        for seed in range(100):
            with self.subTest(seed=seed):
                task, witness = make_task(seed)
                for actions in (witness, solve(task)):
                    self.assertIsNotNone(actions)
                    self.assertEqual(verify(task, json.dumps({"actions": actions}))["status"], "PASS")

    def test_invalid_seed_and_difficulty(self):
        for seed in (-1, True, "0"):
            with self.assertRaises(ValueError):
                make_task(seed)
        with self.assertRaises(ValueError):
            make_task(0, "impossible")

    def test_invalid_action_preserves_state_and_closes_episode(self):
        env = ScheduleEnv(fixture_task())
        env.step(valid_actions()[0])
        before = copy.deepcopy(env.assignments)
        event = env.step(valid_actions()[0])
        self.assertEqual(event["reason"], "duplicate_course")
        self.assertEqual(env.assignments, before)
        self.assertEqual(env.step(valid_actions()[1])["reason"], "episode_closed")

    def test_output_events_cannot_mutate_environment(self):
        env = ScheduleEnv(fixture_task())
        event = env.step(valid_actions()[0])
        event["after"].clear()
        self.assertIn("C1", env.assignments)

    def test_unsatisfiable_task_is_detected_by_reference(self):
        task = fixture_task()
        task["courses"][0]["students"] = 999
        self.assertIsNone(solve(task))


class VerifierTests(unittest.TestCase):
    def test_adversarial_cases_and_positive_control(self):
        report = run_redteam()
        self.assertTrue(report["all_checks_passed"], [c for c in report["cases"] if not c["matched_expectation"]])

    def test_valid_order_permutations(self):
        for permutation in itertools.permutations(valid_actions()):
            self.assertEqual(verify(fixture_task(), json.dumps({"actions": permutation}))["status"], "PASS")

    def test_all_216_assignments_against_independent_oracle(self):
        task = fixture_task()
        choices = list(itertools.product(("R1", "R2"), ("S1", "S2", "S3")))
        for placement in itertools.product(choices, repeat=3):
            a, b, c = placement
            # Explicit oracle for this fixed fixture, not a call to the production validators.
            expected = (a[1] in ("S1", "S2") and b[0] == "R2" and b[1] in ("S1", "S2")
                        and c[1] in ("S2", "S3") and a[1] != b[1]
                        and len(set(placement)) == 3)
            actions = [{"course": f"C{i+1}", "room": room, "slot": slot}
                       for i, (room, slot) in enumerate(placement)]
            actual = verify(task, json.dumps({"actions": actions}))["status"] == "PASS"
            self.assertEqual(actual, expected, placement)

    def test_nontext_deep_json_and_wrong_types_fail_closed(self):
        for output in (None, 42, "[" * 1500 + "]" * 1500, '{"actions":null}', '{"actions":[null,null,null]}'):
            self.assertEqual(verify(fixture_task(), output)["status"], "FAIL")

    def test_final_checker_independently_rejects_tampered_state(self):
        state = {a["course"]: {"room": a["room"], "slot": a["slot"]} for a in valid_actions()}
        self.assertIsNone(final_state_error(fixture_task(), state))
        state["C2"]["slot"] = "S1"
        self.assertEqual(final_state_error(fixture_task(), state), "teacher_conflict")

    def test_failed_replay_does_not_claim_valid_final_state(self):
        actions = valid_actions()
        actions[1]["room"] = "R1"
        result = verify(fixture_task(), json.dumps({"actions": actions}))
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(len(result["trajectory"]), 2)
        self.assertEqual(set(result["final_state"]), {"C1"})


def sample(sample_id="test-1", actions=None):
    task, witness = make_task(0)
    output = json.dumps({"actions": witness if actions is None else actions})
    return {"sample_id": sample_id, "run_id": "test-only", "source": "unit_test_fixture",
            "task": task, "task_hash": digest(task), "model": "NOT_A_REAL_MODEL",
            "generation_status": "ok", "output": output, "messages": messages_for(task),
            "verification": verify(task, output), "elapsed_seconds": 0, "usage": {}}


class PipelineTests(unittest.TestCase):
    def test_dedupe_ignores_action_order(self):
        first = sample()
        second = sample("test-2", list(reversed(json.loads(first["output"])["actions"])))
        accepted, rejected = partition([first, second])
        self.assertEqual(len(accepted), 1)
        self.assertEqual(rejected[0]["filter_reason"], "duplicate_schedule")

    def test_false_saved_pass_is_not_trusted(self):
        record = sample(actions=[])
        record["verification"]["status"] = "PASS"
        accepted, rejected = partition([record])
        self.assertEqual(accepted, [])
        self.assertEqual(rejected[0]["filter_reason"], "wrong_action_count")

    def test_generation_error_is_not_a_model_failure(self):
        record = sample("error")
        record.update(generation_status="error", output=None)
        record.pop("verification")
        summary = summarize([sample(), sample("bad", []), record])
        self.assertEqual(summary["model_responses"], 2)
        self.assertEqual(summary["generation_errors"], 1)
        self.assertEqual(summary["fail_verification"], 1)
        self.assertEqual(summary["pass_rate_responses"], 0.5)

    def test_nested_usage_metadata_does_not_break_token_counts(self):
        record = sample()
        record["usage"] = {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30,
                           "prompt_tokens_details": {"cached_tokens": 4}}
        self.assertEqual(summarize([record])["usage_totals"]["total_tokens"], 30)

    def test_duplicate_ids_and_task_tampering_rejected(self):
        with self.assertRaises(ValueError):
            partition([sample(), sample()])
        record = sample()
        record["task"]["seed"] = 999
        with self.assertRaises(ValueError):
            partition([record])

    def test_jsonl_roundtrip_and_blank_record_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "records.jsonl"
            records = [sample()]
            write_jsonl(path, records)
            self.assertEqual(list(read_jsonl(path)), records)
            path.write_text("\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                list(read_jsonl(path))

    def test_prompt_has_no_reference_solution(self):
        task, _ = make_task(0)
        messages = messages_for(task)
        self.assertEqual(len(messages), 2)
        user_payload = messages[1]["content"]
        self.assertNotIn('"actions"', user_payload)
        self.assertNotIn("witness", user_payload)

    def test_schema_local_masks_do_not_resolve_cross_course_conflicts(self):
        task = fixture_task()
        items = output_schema(task, True)["properties"]["actions"]["prefixItems"]
        self.assertEqual(items[1]["properties"]["room"]["enum"], ["R2"])
        self.assertEqual(items[1]["properties"]["slot"]["enum"], ["S1", "S2"])
        # Both T1 courses can still select S1: model must avoid this global conflict.
        self.assertIn("S1", items[0]["properties"]["slot"]["enum"])
        self.assertIn("S1", items[1]["properties"]["slot"]["enum"])
        unmasked = output_schema(task)["properties"]["actions"]["prefixItems"]
        self.assertIn("R1", unmasked[1]["properties"]["room"]["enum"])
        self.assertIn("S3", unmasked[1]["properties"]["slot"]["enum"])


class AuditTests(unittest.TestCase):
    """Temporary unit fixtures only; no fixture is added to the model dataset."""

    def prepare(self, folder):
        config = {"base_url": "http://127.0.0.1:8019/v1", "model": "NOT_A_REAL_MODEL",
                  "start_seed": 0, "task_count": 1, "attempts_per_task": 1, "generation_seed": 100,
                  "temperature": 0.8, "top_p": 0.95, "max_tokens": 400, "json_mode": True}
        spec = {"config": config, "system_prompt": SYSTEM_PROMPT, "generator_version": "1.2.0"}
        record = sample("schedule-0000-easy-a0")
        record.update(run_id=digest(spec), attempt=0, sampling_seed=100, source="local_llm",
                      temperature=0.8, top_p=0.95, max_tokens=400, json_mode=True)
        folder = Path(folder)
        write_jsonl(folder / "raw.jsonl", [record])
        write_json(folder / "raw.manifest.json", {"run_id": digest(spec), **spec})
        accepted, rejected = partition([record])
        write_jsonl(folder / "accepted.jsonl", accepted)
        write_jsonl(folder / "rejected.jsonl", rejected)
        write_jsonl(folder / "sft.jsonl", [{"sample_id": record["sample_id"],
                    "task_id": record["task"]["task_id"], "messages": record["messages"] +
                    [{"role": "assistant", "content": record["output"]}]}])
        write_json(folder / "summary.json", summarize([record]))
        return folder, record

    def test_full_audit_and_tampered_exports(self):
        with tempfile.TemporaryDirectory() as directory:
            folder, _ = self.prepare(directory)
            self.assertEqual(audit(folder / "raw.jsonl", folder, folder / "summary.json")["status"], "PASS")
            write_jsonl(folder / "accepted.jsonl", [])
            with self.assertRaisesRegex(ValueError, "Export mismatch"):
                audit(folder / "raw.jsonl", folder, folder / "summary.json")

    def test_tampered_sampling_metadata_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            folder, record = self.prepare(directory)
            record["sampling_seed"] += 1
            write_jsonl(folder / "raw.jsonl", [record])
            with self.assertRaisesRegex(ValueError, "Sampling seed"):
                audit(folder / "raw.jsonl", folder, folder / "summary.json")

    def test_missing_attempt_is_not_silently_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            folder, record = self.prepare(directory)
            manifest = json.loads((folder / "raw.manifest.json").read_text())
            manifest["config"]["attempts_per_task"] = 2
            spec = {k: manifest[k] for k in ("config", "system_prompt", "generator_version")}
            manifest["run_id"] = digest(spec)
            record["run_id"] = manifest["run_id"]
            write_json(folder / "raw.manifest.json", manifest)
            write_jsonl(folder / "raw.jsonl", [record])
            with self.assertRaisesRegex(ValueError, "incomplete"):
                audit(folder / "raw.jsonl", folder, folder / "summary.json")


if __name__ == "__main__":
    unittest.main()
