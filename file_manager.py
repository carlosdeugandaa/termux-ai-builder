"""
file_manager.py — safe apply of validated plans.

Actions supported:
  - write   : replace file content (creates file if missing)
  - append  : append content to end of file (creates file if missing)
  - replace : replace a unique occurrence of 'find' with 'replace' (fails if
              'find' is not present exactly once)
  - delete  : delete the file if it exists

Safety:
  - All operations validated again against repo root and secret files
  - Existing files backed up to the agent repo's backups/ folder
  - Returns structured result for NOTES/commit logging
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
    lines = []
    for op in plan["operations"]:
        extra = ""
        if op["action"] == "replace":
            extra = f"  (find {len(op.get('find',''))} chars → replace {len(op.get('replace',''))} chars)"
        elif op["action"] in ("write", "append"):
            extra = f"  ({len(op.get('content',''))} chars)"
        lines.append(f"- {op['action'].upper()}: {op['path']}{extra}")
    return "\n".join(lines)


def apply_plan(repo_root: Path, plan: dict) -> tuple[bool, dict]:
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
        action = op["action"]
        existed = target.exists()

        # backup existing file
        if existed and action in ("write", "append", "replace", "delete"):
            rel = target.relative_to(root)
            backup_target = backup_dir / rel
            backup_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup_target)

        if action == "write":
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(op["content"], encoding="utf-8")
            (added if not existed else modified).append(op["path"])

        elif action == "append":
            target.parent.mkdir(parents=True, exist_ok=True)
            if existed:
                with target.open("a", encoding="utf-8") as f:
                    f.write(op["content"])
                modified.append(op["path"])
            else:
                target.write_text(op["content"], encoding="utf-8")
                added.append(op["path"])

        elif action == "replace":
            if not existed:
                return False, {"error": f"replace: file does not exist: {op['path']}"}
            text = target.read_text(encoding="utf-8", errors="replace")
            find_s = op["find"]
            count = text.count(find_s)
            if count != 1:
                return False, {
                    "error": f"replace: expected exactly 1 match in {op['path']} but found {count}. "
                             "Refusing to apply."
                }
            new_text = text.replace(find_s, op["replace"], 1)
            target.write_text(new_text, encoding="utf-8")
            modified.append(op["path"])

        elif action == "delete":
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
        (root / "demo.txt").write_text("hello world\n")

        # replace
        ok, res = apply_plan(root, {"operations": [
            {"action": "replace", "path": "demo.txt", "find": "world", "replace": "termux"}
        ]})
        print("replace ok:", ok, "->", (root / "demo.txt").read_text().strip())

        # append
        ok2, res2 = apply_plan(root, {"operations": [
            {"action": "append", "path": "demo.txt", "content": "second line\n"}
        ]})
        print("append ok:", ok2, "lines:", (root / "demo.txt").read_text().count("\n"))

        # replace with ambiguous find (should fail)
        (root / "demo.txt").write_text("a a\n")
        ok3, res3 = apply_plan(root, {"operations": [
            {"action": "replace", "path": "demo.txt", "find": "a", "replace": "b"}
        ]})
        print("ambiguous replace rejected:", not ok3)

        # delete
        ok4, _ = apply_plan(root, {"operations": [{"action": "delete", "path": "demo.txt"}]})
        print("delete ok:", ok4, "exists:", (root / "demo.txt").exists())
