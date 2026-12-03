"""Deterministic, solvable scheduling tasks and a constrained action environment."""
import copy
import random

VERSION = "schedule-v1"
DIFFICULTIES = ("easy", "medium", "hard")


def make_task(seed, difficulty=None):
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a nonnegative integer")
    difficulty = difficulty or DIFFICULTIES[seed % 3]
    if difficulty not in DIFFICULTIES:
        raise ValueError("unknown difficulty")
    rng = random.Random(seed)
    count = {"easy": 3, "medium": 4, "hard": 6}[difficulty]
    slots = ["S1", "S2", "S3"]
    rooms = [{"id": "R1", "capacity": 25}, {"id": "R2", "capacity": 45}]
    positions = [(s, r["id"]) for s in slots for r in rooms]
    rng.shuffle(positions)
    used_by_slot = {s: set() for s in slots}
    witness = []
    courses = []
    required = {f"T{i}": set() for i in range(1, 4)}
    for index, (slot, room) in enumerate(positions[:count], 1):
        available_teachers = [t for t in required if t not in used_by_slot[slot]]
        teacher = rng.choice(available_teachers)
        used_by_slot[slot].add(teacher)
        required[teacher].add(slot)
        capacity = next(r["capacity"] for r in rooms if r["id"] == room)
        students = rng.randint(10, capacity)
        # A planted feasible slot is always retained. The witness stays private.
        allowed = [s for s in slots if s == slot or rng.random() < 0.65]
        course_id = f"C{index}"
        courses.append({"id": course_id, "teacher": teacher, "students": students,
                        "allowed_slots": allowed})
        witness.append({"course": course_id, "room": room, "slot": slot})
    teachers = [{"id": t, "available_slots": [s for s in slots if s in required[t] or rng.random() < 0.5]}
                for t in required]
    task = {"task_id": f"schedule-{seed:04d}-{difficulty}", "version": VERSION,
            "seed": seed, "difficulty": difficulty, "slots": slots,
            "rooms": rooms, "teachers": teachers, "courses": courses}
    return task, witness


def action_error(task, assignments, action):
    if type(action) is not dict or set(action) != {"course", "room", "slot"}:
        return "invalid_action_schema"
    if not all(type(value) is str for value in action.values()):
        return "invalid_action_type"
    courses = {c["id"]: c for c in task["courses"]}
    rooms = {r["id"]: r for r in task["rooms"]}
    teachers = {t["id"]: t for t in task["teachers"]}
    cid, rid, slot = action["course"], action["room"], action["slot"]
    if cid not in courses:
        return "unknown_course"
    if rid not in rooms:
        return "unknown_room"
    if slot not in task["slots"]:
        return "unknown_slot"
    if cid in assignments:
        return "duplicate_course"
    course = courses[cid]
    if rooms[rid]["capacity"] < course["students"]:
        return "room_too_small"
    if slot not in course["allowed_slots"]:
        return "course_unavailable"
    if slot not in teachers[course["teacher"]]["available_slots"]:
        return "teacher_unavailable"
    for other_cid, other in assignments.items():
        if other["slot"] == slot and other["room"] == rid:
            return "room_conflict"
        if other["slot"] == slot and courses[other_cid]["teacher"] == course["teacher"]:
            return "teacher_conflict"
    return None


class ScheduleEnv:
    def __init__(self, task):
        self.task = copy.deepcopy(task)
        self.assignments = {}
        self.trajectory = []
        self.closed = False

    @classmethod
    def reset(cls, seed, difficulty=None):
        task, _ = make_task(seed, difficulty)
        return cls(task)

    def step(self, action):
        before = copy.deepcopy(self.assignments)
        if self.closed:
            error = "episode_closed"
        elif len(self.trajectory) >= len(self.task["courses"]):
            error = "step_limit"
        else:
            error = action_error(self.task, self.assignments, action)
        if not error:
            self.assignments[action["course"]] = {"room": action["room"], "slot": action["slot"]}
        self.closed = bool(error) or len(self.assignments) == len(self.task["courses"])
        event = {"step": len(self.trajectory) + 1, "action": copy.deepcopy(action),
                 "before": before, "after": copy.deepcopy(self.assignments),
                 "accepted": error is None, "reason": error or "ok"}
        self.trajectory.append(event)
        return copy.deepcopy(event)
