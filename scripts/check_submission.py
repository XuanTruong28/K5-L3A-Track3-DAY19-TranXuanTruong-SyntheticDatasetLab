"""Verify ZIP hashes, local report links and offline execution in a clean extraction."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import unquote
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    profile = json.loads((ROOT / "team.json").read_text(encoding="utf-8"))
    archive = ROOT / "dist" / f"{profile['group_name']}-{profile['class']}-Lab19.zip"
    with zipfile.ZipFile(archive) as bundle:
        require(bundle.testzip() is None, "ZIP CRC failed")
        names = bundle.namelist()
        require(len(names) == len(set(names)), "Duplicate archive entries")
        require(not any(Path(n).is_absolute() or ".." in Path(n).parts or ":" in n for n in names),
                "Unsafe archive path")
        require(not any(n.startswith((".runtime/", ".git/", "dist/")) for n in names),
                "Runtime, Git or nested ZIP must not be included")
        manifest = json.loads(bundle.read("reports/submission_manifest.json"))
        require(set(names) == set(manifest["files"]) | {"reports/submission_manifest.json"},
                "Archive inventory differs from manifest")
        for name, expected in manifest["files"].items():
            require(hashlib.sha256(bundle.read(name)).hexdigest() == expected, f"ZIP hash mismatch: {name}")
            require(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected,
                    f"Workspace changed since packaging: {name}; package again before checking")
        # Temporary extraction remains inside dist and is removed after all child processes exit.
        with tempfile.TemporaryDirectory(prefix="submission-check-", dir=archive.parent) as temporary:
            extracted = Path(temporary).resolve()
            require(extracted.is_relative_to(archive.parent.resolve()), "Extraction escaped dist")
            bundle.extractall(extracted)
            source_count = 0
            for folder in ("src", "scripts", "tests"):
                for source in (extracted / folder).glob("*.py"):
                    compile(source.read_text(encoding="utf-8"), str(source), "exec")
                    source_count += 1
            checked_links = 0
            for doc in [extracted / "README.md", extracted / "TEAM.md", *(extracted / "docs").glob("*.md")]:
                if doc.name in {"LAB_INSTRUCTIONS.md", "TEAM_TEMPLATE.md"}:
                    continue
                for link in re.findall(r"\[[^\]]*\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
                    if "://" in link or link.startswith(("#", "mailto:")):
                        continue
                    relative = unquote(link.split("#", 1)[0].strip("<>"))
                    require((doc.parent / relative).exists(), f"Broken link in {doc.name}: {relative}")
                    checked_links += 1
            commands = [
                ["scripts/verify_all.py"],
                ["scripts/run_gpu_study.py"],
                ["scripts/run_planner.py"],
                ["scripts/run_upgrade.py"],
                ["-m", "src.demo", "--data-dir", "data/upgrade"],
            ]
            results = []
            for index, command in enumerate(commands):
                environment = dict(os.environ, PYTHONIOENCODING="cp1252" if index == 0 else "utf-8")
                result = subprocess.run([sys.executable, *command], cwd=extracted, env=environment,
                                        capture_output=True, timeout=60)
                require(result.returncode == 0,
                        f"Offline command failed: {command}: {result.stderr[-1500:]!r}")
                results.append({"command": ["python", *command], "exit_code": result.returncode})
            verification = json.loads((extracted / "reports/verification.json").read_text(encoding="utf-8"))
            require(verification["status"] == "PASS", "Extracted dataset verification failed")
            require(not (extracted / ".runtime").exists(), "Offline command unexpectedly created runtime")
    records = []
    for raw in (ROOT / "data").rglob("raw.jsonl"):
        records.extend(json.loads(line) for line in raw.read_text(encoding="utf-8").splitlines() if line)
    drafts = sum(r.get("stage") == "draft" for r in records)
    errors = sum(r.get("generation_status") == "error" for r in records)
    evidence = {"status": "PASS", "mode": "offline_clean_extraction_no_model_inference",
                "archive": archive.name, "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                "archive_files": len(names), "archive_bytes": archive.stat().st_size,
                "crc_and_all_file_hashes": "PASS", "python_sources_compiled": source_count,
                "relative_markdown_links_checked": checked_links, "offline_commands": results,
                "raw_records": len(records), "draft_records": drafts, "request_errors": errors,
                "candidate_response_records": len(records) - drafts - errors,
                "known_interrupted_requests_without_response": sum(
                    json.loads((ROOT / path).read_text(encoding="utf-8"))["inflight_request_without_saved_response"]
                    for path in ("reports/model3/interruption.json", "reports/upgrade/model15/interruption.json")),
                "limitation": "Saved real model outputs are replayed; this check makes no new inference requests"}
    destination = archive.parent / "submission_check.json"
    destination.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
