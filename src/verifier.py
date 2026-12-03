"""Strict parsing + replay + an independent final-state constraint check."""
import json
from .environment import ScheduleEnv

VERIFIER_VERSION = "1.0.0"
MAX_OUTPUT_CHARS = 20000


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("nonfinite_json_number")


def final_state_error(task, state):
    """Recheck all invariants without relying on the action validator."""
    expected = {c["id"] for c in task["courses"]}
    if set(state) != expected:
        return "incomplete_schedule"
    rooms = {r["id"]: r["capacity"] for r in task["rooms"]}
    teachers = {t["id"]: set(t["available_slots"]) for t in task["teachers"]}
    occupied_rooms, occupied_teachers = set(), set()
    for course in task["courses"]:
        item = state[course["id"]]
        room, slot = item.get("room"), item.get("slot")
        if room not in rooms or slot not in task["slots"]:
            return "invalid_final_assignment"
        if rooms[room] < course["students"]:
            return "room_too_small"
        if slot not in course["allowed_slots"]:
            return "course_unavailable"
        if slot not in teachers[course["teacher"]]:
            return "teacher_unavailable"
        rk, tk = (room, slot), (course["teacher"], slot)
        if rk in occupied_rooms:
            return "room_conflict"
        if tk in occupied_teachers:
            return "teacher_conflict"
        occupied_rooms.add(rk)
        occupied_teachers.add(tk)
    return None


def verify(task, output):
    result = {"verifier_version": VERIFIER_VERSION, "status": "FAIL", "reason": None,
              "trajectory": [], "final_state": {}}
    if type(output) is not str:
        result["reason"] = "output_not_text"
        return result
    if len(output) > MAX_OUTPUT_CHARS:
        result["reason"] = "output_too_long"
        return result
    try:
        parsed = json.loads(output, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (ValueError, RecursionError):
        result["reason"] = "invalid_json"
        return result
    if type(parsed) is not dict or set(parsed) != {"actions"} or type(parsed["actions"]) is not list:
        result["reason"] = "invalid_output_schema"
        return result
    actions = parsed["actions"]
    if len(actions) != len(task["courses"]):
        result["reason"] = "wrong_action_count"
        return result
    env = ScheduleEnv(task)
    for action in actions:
        event = env.step(action)
        if not event["accepted"]:
            result.update(reason=event["reason"], trajectory=env.trajectory,
                          final_state=env.assignments)
            return result
    error = final_state_error(task, env.assignments)
    result.update(status="FAIL" if error else "PASS", reason=error or "all_constraints_satisfied",
                  trajectory=env.trajectory, final_state=env.assignments)
    return result
