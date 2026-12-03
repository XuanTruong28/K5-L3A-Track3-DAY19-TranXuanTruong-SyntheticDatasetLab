import copy
import unittest
from src.model3_eval import paired_model_check


class ModelComparisonTests(unittest.TestCase):
    def setUp(self):
        self.left_config = {"model": "fixture-15", "temperature": 0.8, "max_tokens": 400}
        self.right_config = {**self.left_config, "model": "fixture-3"}
        self.row = {"sample_id": "fixture-a0", "task": {"seed": 200},
                    "messages": [{"role": "user", "content": "fixture, not a model sample"}],
                    "sampling_seed": 1, "response_schema": {"type": "object"}}

    def test_same_inputs_with_only_model_changed_are_paired(self):
        self.assertTrue(paired_model_check([self.row], [copy.deepcopy(self.row)], self.left_config, self.right_config))

    def test_temperature_confound_is_rejected(self):
        changed = {**self.right_config, "temperature": 0.9}
        with self.assertRaisesRegex(ValueError, "beyond model"):
            paired_model_check([self.row], [self.row], self.left_config, changed)

    def test_prompt_or_seed_mismatch_is_rejected(self):
        for field, value in (("messages", []), ("sampling_seed", 2)):
            changed = {**self.row, field: value}
            with self.assertRaisesRegex(ValueError, "differs in"):
                paired_model_check([self.row], [changed], self.left_config, self.right_config)

    def test_duplicate_or_missing_candidates_are_rejected(self):
        for current in ([], [self.row, self.row]):
            with self.assertRaisesRegex(ValueError, "uniquely paired"):
                paired_model_check([self.row], current, self.left_config, self.right_config)


if __name__ == "__main__":
    unittest.main()
