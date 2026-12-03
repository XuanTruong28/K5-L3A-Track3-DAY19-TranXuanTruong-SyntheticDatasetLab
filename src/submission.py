"""Validate submission identity and remove ambiguity between templates and final reports."""
import json
from pathlib import Path
import re


def check_profile(root):
    root = Path(root)
    profile = json.loads((root / "team.json").read_text(encoding="utf-8"))
    for field in ("group_name", "class"):
        if type(profile.get(field)) is not str or not re.fullmatch(r"[A-Za-z0-9]+", profile[field]):
            raise ValueError(f"Invalid submission field: {field}")
    if type(profile.get("members")) is not list or len(profile["members"]) != 1:
        raise ValueError("This submission requires exactly one team member")
    member = profile["members"][0]
    for field in ("full_name", "student_id", "section_id", "role"):
        if type(member.get(field)) is not str or not member[field].strip():
            raise ValueError(f"Missing member field: {field}")
    if not re.fullmatch(r"[A-Za-z0-9]+", member["student_id"]):
        raise ValueError("Invalid student ID")
    if not member["section_id"].endswith("-" + member["student_id"]):
        raise ValueError("Individual section ID does not match student ID")
    team = (root / "TEAM.md").read_text(encoding="utf-8")
    readme = (root / "README.md").read_text(encoding="utf-8")
    for value in (profile["group_name"], profile["class"], member["full_name"], member["student_id"]):
        if value not in team or value not in readme:
            raise ValueError("Submission identity differs across team.json, TEAM.md and README.md")
    if f"## {member['section_id']}" not in team:
        raise ValueError("Missing named individual contribution section")
    archival = {"LAB_INSTRUCTIONS.md", "TEAM_TEMPLATE.md"}
    authored = [root / "README.md", root / "TEAM.md"] + [
        path for path in (root / "docs").glob("*.md") if path.name not in archival]
    draft_markers = ("TỰ ĐIỀN", "HoVaTen-MSSV", "người học còn", "còn chờ người học",
                     "tự chấm", "9–9,5/10", "theo xác nhận của người học", "theo tên repo")
    for path in authored:
        content = path.read_text(encoding="utf-8").casefold()
        if any(marker.casefold() in content for marker in draft_markers):
            raise ValueError(f"Draft or conversational note remains in {path.relative_to(root)}")
    return {**profile, "team_size": 1, "identity_consistent": True, "authored_reports_finalized": True}
