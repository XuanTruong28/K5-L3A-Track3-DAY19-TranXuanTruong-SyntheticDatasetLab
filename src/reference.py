"""Independent backtracking solver; never used as model-generated data."""


def solve(task):
    teachers = {t["id"]: set(t["available_slots"]) for t in task["teachers"]}
    # Most constrained first, independent of environment.step/action_error.
    options = {}
    for c in task["courses"]:
        options[c["id"]] = [
            {"course": c["id"], "room": r["id"], "slot": s}
            for s in task["slots"] for r in task["rooms"]
            if s in c["allowed_slots"] and s in teachers[c["teacher"]]
            and r["capacity"] >= c["students"]
        ]
    courses = sorted(task["courses"], key=lambda c: len(options[c["id"]]))

    def search(index, actions, occupied_rooms, occupied_teachers):
        if index == len(courses):
            return actions
        course = courses[index]
        for action in options[course["id"]]:
            room_key = (action["slot"], action["room"])
            teacher_key = (action["slot"], course["teacher"])
            if room_key in occupied_rooms or teacher_key in occupied_teachers:
                continue
            result = search(index + 1, actions + [action], occupied_rooms | {room_key},
                            occupied_teachers | {teacher_key})
            if result is not None:
                return result
        return None

    return search(0, [], set(), set())
