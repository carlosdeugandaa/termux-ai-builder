"""
repo_scanner.py — safe, read-only repository inspection.

- Summarizes stack, scripts, folders, git status, recent commits.
- Skips node_modules, .next, .git, dist, build, and secret files.
- Never sends secrets to the model.
"""

import json
import subprocess
from pathlib import Path

from safety import is_secret_path

SKIP_DIRS = {
    ".git", "node_modules", ".next", "dist", "build", "out",
    "__pycache__", ".venv", "venv", "backups",
}

MAX_FILES = 200
MAX_FILE_BYTES = 20_000


def _run(cmd: list[str], cwd: Path) -> str:
    try:
        out = subprocess.check_output(cmd, cwd=str(cwd), stderr=subprocess.STDOUT, timeout=15)
        return out.decode("utf-8", errors="replace").strip()
    except Exception as e:
        return f"(error: {e})"


def _git_summary(root: Path) -> dict:
    return {
        "branch": _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], root),
        "status": _run(["git", "status", "--porcelain"], root),
        "recent": _run(["git", "log", "-5", "--oneline"], root),
    }


def _list_files(root: Path) -> list[str]:
    results = []
    for path in root.rglob("*"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file():
            if is_secret_path(path):
                continue
            results.append(str(path.relative_to(root)))
            if len(results) >= MAX_FILES:
                break
    return sorted(results)


def _package_scripts(root: Path) -> dict:
    pkg = root / "package.json"
    if not pkg.is_file():
        return {}
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
        return data.get("scripts", {}) or {}
    except Exception as e:
        return {"_error": str(e)}


def scan(root: Path) -> dict:
    root = root.resolve()
    return {
        "root": str(root),
        "files": _list_files(root),
        "package_scripts": _package_scripts(root),
        "git": _git_summary(root),
        "has_notes": (root / "NOTES.md").is_file(),
        "has_readme": (root / "README.md").is_file(),
    }


def read_safe_excerpt(root: Path, rel_path: str) -> str:
    p = (root / rel_path).resolve()
    if is_secret_path(p) or not p.is_file():
        return ""
    data = p.read_text(encoding="utf-8", errors="replace")
    return data[:MAX_FILE_BYTES]


if __name__ == "__main__":
    import sys
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    info = scan(target)
    print("Root:", info["root"])
    print("Files:", len(info["files"]))
    print("Scripts:", list(info["package_scripts"].keys()))
    print("Branch:", info["git"]["branch"])
    print("Recent:", info["git"]["recent"].splitlines()[:1])
