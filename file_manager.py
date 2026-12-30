"""
file_manager.py — safe apply of validated plans.

- Backs up existing files to backups/<timestamp>/ before changes
- Applies write/delete inside repo root only
- Returns structured result for NOTES / commit logging
"""

import shutil
from datetime import datetime, timezone
from pathlib import Path

from safety import is_secret_path, resolve_inside


def _backup_root(repo_root: Path) -> Path:
    """Store backups in the agent repo, not inside the target repo."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    agent_root = Path(__file__).resolve().parent
    b = agent_root / "backups" / stamp
    b.mkdir(parents=True, exist_ok=True)
    return b


def summarize_changes(plan: dict) -> str:
    """Human-readable list of planned file changes."""
    lines = []
    for op in plan["operations"]:
        lines.append(f"- {op['action'].upper()}: {op['path']}")
    return "\n".join(lines)


def apply_plan(repo_root: Path, plan: dict) -> tuple[bool, dict]:
    """Apply validated plan operations.

    Returns (ok, result) where result is a dict:
      - backup_dir: str
      - added: list[str]
      - modified: list[str]
      - deleted: list[str]
      - report: str
      - error: str (only if ok is False)
    """
    root = repo_root.resolve()
    backup_dir = _backup_root(root)
    added: list[str] = []
    modified: list[str] = []
    deleted: list[str] = []

    resolved_ops = []
    for op in plan["operations"]:
        target = resolve_inside(root, op["path"])
        if target is None:
            return False, {"error": f"Blocked unsafe path: {op['path']}"}
        if is_secret_path(target):
            return False, {"error": f"Blocked secret file: {op['path']}"}
        resolved_ops.append((op, target))

    for op, target in resolved_ops:
        existed = target.exists()
        if existed:
            rel = target.relative_to(root)
            backup_target = backup_dir / rel
            backup_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup_target)

        if op["action"] == "write":
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(op["content"], encoding="utf-8")
            if existed:
                modified.append(op["path"])
            else:
                added.append(op["path"])
        elif op["action"] == "delete":
            if existed:
                target.unlink()
                deleted.append(op["path"])

    report = "\n".join([
        f"Backup: {backup_dir}",
        f"Added ({len(added)}): {', '.join(added) or 'none'}",
        f"Modified ({len(modified)}): {', '.join(modified) or 'none'}",
        f"Deleted ({len(deleted)}): {', '.join(deleted) or 'none'}",
    ])
    return True, {
        "backup_dir": str(backup_dir),
        "added": added,
        "modified": modified,
        "deleted": deleted,
        "report": report,
    }


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        plan = {
            "operations": [
                {"action": "write", "path": "demo.txt", "content": "hello"},
            ]
        }
        ok, res = apply_plan(root, plan)
        print("apply ok:", ok)
        print("file exists:", (root / "demo.txt").is_file())
        print("added:", res.get("added"))
        print("modified:", res.get("modified"))
