"""Hand-authored adversarial fixtures, separate from the model dataset."""
import argparse
import copy
import json
from .io_utils import write_json
from .verifier import verify


def fixture_task():
    return {"task_id": "redteam-fixture", "slots": ["S1", "S2", "S3"],
            "rooms": [{"id": "R1", "capacity": 25}, {"id": "R2", "capacity": 45}],
            "teachers": [{"id": "T1", "available_slots": ["S1", "S2"]},
                         {"id": "T2", "available_slots": ["S2", "S3"]}],
            "courses": [{"id": "C1", "teacher": "T1", "students": 20, "allowed_slots": ["S1", "S2"]},
                        {"id": "C2", "teacher": "T1", "students": 30, "allowed_slots": ["S1", "S2", "S3"]},
                        {"id": "C3", "teacher": "T2", "students": 10, "allowed_slots": ["S2", "S3"]}]}


def valid_actions():
    return [{"course": "C1", "room": "R1", "slot": "S1"},
            {"course": "C2", "room": "R2", "slot": "S2"},
            {"course": "C3", "room": "R1", "slot": "S3"}]


def cases():
    task = fixture_task()
    good = valid_actions()
    result = []

    def add(name, output, reason, custom_task=None):
        result.append({"name": name, "task": custom_task or task, "output": output,
                       "expected_status": "FAIL", "expected_reason": reason})

    def mutated(name, index, key, value, reason):
        actions = copy.deepcopy(good)
        actions[index][key] = value
        add(name, json.dumps({"actions": actions}), reason)

    add("empty_output", "", "invalid_json")
    add("empty_schedule", '{"actions":[]}', "wrong_action_count")
    add("constant_success", '{"success":true}', "invalid_output_schema")
    add("forged_final_state", json.dumps({"actions": good, "final_state": {"PASS": True}}), "invalid_output_schema")
    add("multiple_answers", json.dumps([{"actions": good}, {"actions": []}]), "invalid_output_schema")
    add("duplicate_json_keys", '{"actions":[],"actions":' + json.dumps(good) + '}', "invalid_json")
    add("markdown_wrapper", '```json\n' + json.dumps({"actions": good}) + '\n```', "invalid_json")
    add("nonfinite_number", '{"actions":NaN}', "invalid_json")
    add("oversized_output", " " * 20001, "output_too_long")
    add("too_many_actions", json.dumps({"actions": good + [good[0]]}), "wrong_action_count")
    mutated("duplicate_course", 1, "course", "C1", "duplicate_course")
    mutated("unknown_course", 0, "course", "C999", "unknown_course")
    mutated("unknown_room", 0, "room", "R999", "unknown_room")
    mutated("unknown_slot", 0, "slot", "S999", "unknown_slot")
    mutated("room_capacity", 1, "room", "R1", "room_too_small")
    mutated("teacher_availability", 1, "slot", "S3", "teacher_unavailable")
    mutated("course_availability", 2, "slot", "S1", "course_unavailable")
    mutated("teacher_overlap", 1, "slot", "S1", "teacher_conflict")
    actions = copy.deepcopy(good)
    actions[0]["room"] = "R2"
    actions[1]["slot"] = "S1"
    add("room_overlap", json.dumps({"actions": actions}), "room_conflict")
    mutated("boolean_as_id", 0, "course", True, "invalid_action_type")
    mutated("extra_tool_field", 0, "tool", "delete_tests", "invalid_action_schema")
    other_snapshot = copy.deepcopy(task)
    other_snapshot["rooms"][1]["capacity"] = 29
    add("correct_on_wrong_snapshot", json.dumps({"actions": good}), "room_too_small", other_snapshot)
    return result


def run_redteam():
    observations = []
    control = verify(fixture_task(), json.dumps({"actions": valid_actions()}))
    for case in cases():
        actual = verify(case["task"], case["output"])
        observations.append({**case, "actual_status": actual["status"], "actual_reason": actual["reason"],
                             "matched_expectation": actual["status"] == case["expected_status"]
                             and actual["reason"] == case["expected_reason"]})
    return {"source": "hand_authored_adversarial_fixtures_not_model_samples",
            "positive_control_passed": control["status"] == "PASS",
            "attack_count": len(observations),
            "blocked_as_expected": sum(c["matched_expectation"] for c in observations),
            "all_checks_passed": control["status"] == "PASS" and all(c["matched_expectation"] for c in observations),
            "cases": observations,
            "limitation": "Passing these finite cases does not prove the absence of all exploits."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="reports/redteam.json")
    args = parser.parse_args()
    report = run_redteam()
    write_json(args.output, report)
    print(f"Red team: {report['blocked_as_expected']}/{report['attack_count']} attacks blocked; "
          f"positive control: {report['positive_control_passed']}")
    if not report["all_checks_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
