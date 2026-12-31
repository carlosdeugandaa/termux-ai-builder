"""
git_manager.py — safe Git workflow helpers.

- Never force-push
- Never pushes without explicit approval
- Shows repo/branch/status before changes
- Creates a task branch before modifications
"""

import subprocess
from pathlib import Path

import notes_manager


def _run(args: list[str], cwd: Path, timeout: int = 30) -> tuple[bool, str]:
    try:
        out = subprocess.check_output(
            args, cwd=str(cwd), stderr=subprocess.STDOUT, timeout=timeout, shell=False
        )
        return True, out.decode("utf-8", errors="replace").strip()
    except subprocess.CalledProcessError as e:
        return False, (e.output or b"").decode("utf-8", errors="replace").strip()
    except Exception as e:
        return False, str(e)


def status(repo_root: Path) -> dict:
    _, branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo_root)
    _, st = _run(["git", "status", "--porcelain"], repo_root)
    _, remote = _run(["git", "remote", "-v"], repo_root)
    return {"branch": branch, "dirty": bool(st.strip()), "status": st, "remote": remote}


def create_task_branch(repo_root: Path, name: str) -> tuple[bool, str]:
    ok, out = _run(["git", "checkout", "-b", name], repo_root)
    return ok, out or f"Switched to branch {name}"


def commit_all(repo_root: Path, message: str, *, notes_title: str | None = None, notes_details: str | None = None) -> tuple[bool, str]:
    """
    Stage all changes, auto-append a NOTES.md entry, then commit.
    The NOTES entry is included in the same commit so it never gets lost.
    """
    # 1) Auto-append NOTES entry BEFORE staging so it lands in this commit
    try:
        notes_manager.append_entry(
            repo_root,
            title=notes_title or message[:60],
            goal=message,
            notes=notes_details or "Auto-logged by git_manager.commit_all",
            commit="(pending)",
        )
    except Exception as e:
        # Never block commit on notes failure
        print(f"[warn] notes auto-log failed: {e}")

    ok, out = _run(["git", "add", "-A"], repo_root)
    if not ok:
        return False, out
    return _run(["git", "commit", "-m", message], repo_root)


def push_current(repo_root: Path) -> tuple[bool, str]:
    """Push current branch. Never force."""
    _, branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo_root)
    if not branch or branch == "HEAD":
        return False, "Could not determine branch."
    return _run(["git", "push", "-u", "origin", branch], repo_root, timeout=60)


if __name__ == "__main__":
    root = Path(".").resolve()
    info = status(root)
    print("branch:", info["branch"])
    print("dirty:", info["dirty"])
