"""A separate specification checker. Does not import environment or production verifier."""
import itertools
import json


def accepts(task, text):
    if type(text) is not str or len(text) > 20000:
        return False

    def object_from_pairs(pairs):
        if len(pairs) != len({key for key, _ in pairs}):
            raise ValueError("Repeated key")
        return dict(pairs)

    def invalid_constant(_):
        raise ValueError("Non-JSON constant")

    try:
        document = json.loads(text, object_pairs_hook=object_from_pairs, parse_constant=invalid_constant)
    except (ValueError, RecursionError):
        return False
    if type(document) is not dict or list(document) != ["actions"]:
        return False
    actions = document["actions"]
    if type(actions) is not list or len(actions) != len(task["courses"]):
        return False
    for action in actions:
        if type(action) is not dict or set(action) != {"course", "room", "slot"}:
            return False
        if any(type(value) is not str for value in action.values()):
            return False
    if sorted(a["course"] for a in actions) != sorted(c["id"] for c in task["courses"]):
        return False
    for action in actions:
        course = next(c for c in task["courses"] if c["id"] == action["course"])
        room_matches = [r for r in task["rooms"] if r["id"] == action["room"]]
        if not room_matches or room_matches[0]["capacity"] < course["students"]:
            return False
        slot = action["slot"]
        teacher = next(t for t in task["teachers"] if t["id"] == course["teacher"])
        if slot not in task["slots"] or slot not in course["allowed_slots"] or slot not in teacher["available_slots"]:
            return False
    for left, right in itertools.combinations(actions, 2):
        if left["slot"] != right["slot"]:
            continue
        if left["room"] == right["room"]:
            return False
        left_teacher = next(c["teacher"] for c in task["courses"] if c["id"] == left["course"])
        right_teacher = next(c["teacher"] for c in task["courses"] if c["id"] == right["course"])
        if left_teacher == right_teacher:
            return False
    return True
