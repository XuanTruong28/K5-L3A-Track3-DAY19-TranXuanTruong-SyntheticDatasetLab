"""Package source, evidence and data; exclude model weights and local caches."""
import hashlib
import json
from pathlib import Path
import sys
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.io_utils import write_json
from src.submission import check_profile


def main():
    subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_all.py")], cwd=ROOT, check=True)
    verification = json.loads((ROOT / "reports" / "verification.json").read_text(encoding="utf-8"))
    if verification["status"] != "PASS":
        raise SystemExit("Run python scripts/verify_all.py successfully before packaging")
    profile = check_profile(ROOT)
    roots = ["README.md", "TEAM.md", "team.json", "RUBRIC.md", ".gitignore", ".gitattributes", "config.json",
             "configs", "src", "scripts", "tests", "docs", "data", "reports", "assets", "guide", ".vscode"]
    files = []
    manifest_path = ROOT / "reports" / "submission_manifest.json"
    for name in roots:
        path = ROOT / name
        for candidate in ([path] if path.is_file() else sorted(path.rglob("*"))):
            if (candidate.is_file() and "__pycache__" not in candidate.parts
                    and candidate.suffix != ".pyc" and candidate != manifest_path):
                files.append(candidate)
    manifest = {"group_name": profile["group_name"], "class": profile["class"], "team_size": profile["team_size"],
                "excluded": [".git", ".runtime", ".venv", "__pycache__", "dist"],
                "student_identity": profile["members"][0],
                "files": {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in sorted(files)}}
    write_json(manifest_path, manifest)
    files.append(manifest_path)
    destination = ROOT / "dist" / f"{profile['group_name']}-{profile['class']}-Lab19.zip"
    destination.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for path in sorted(files):
            bundle.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(destination) as bundle:
        if bundle.testzip() is not None:
            raise RuntimeError("Archive failed CRC verification")
        expected = set(manifest["files"]) | {"reports/submission_manifest.json"}
        if set(bundle.namelist()) != expected:
            raise RuntimeError("Archive file inventory mismatch")
        for name, expected_hash in manifest["files"].items():
            if hashlib.sha256(bundle.read(name)).hexdigest() != expected_hash:
                raise RuntimeError(f"Archive hash mismatch: {name}")
    print(f"Created {destination.name}: {destination.stat().st_size} bytes, {len(files)} files; CRC and hashes PASS")


if __name__ == "__main__":
    main()
