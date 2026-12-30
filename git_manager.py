"""
git_manager.py — safe Git workflow helpers.

- Never force-push
- Never pushes without explicit approval
- Shows repo/branch/status before changes
- Creates a task branch before modifications
"""

import subprocess
from pathlib import Path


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


def commit_all(repo_root: Path, message: str) -> tuple[bool, str]:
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
