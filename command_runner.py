"""
command_runner.py — runs only allowlisted, read-only commands safely.

- No shell=True
- Timeout + capped output
- No arbitrary shell strings from the model
"""

import subprocess
from pathlib import Path

ALLOWED_PREFIXES = (
    ("git", "status"),
    ("git", "diff", "--stat"),
    ("git", "log", "-5", "--oneline"),
)

MAX_OUTPUT_CHARS = 4000


def run_safe(repo_root: Path, args: list[str], timeout: int = 20) -> tuple[bool, str]:
    """Run an allowlisted command inside repo_root."""
    # Must match an allowed prefix
    matched = False
    for prefix in ALLOWED_PREFIXES:
        if tuple(args[: len(prefix)]) == prefix:
            matched = True
            break
    if not matched:
        return False, f"Blocked command: {' '.join(args)}"

    try:
        out = subprocess.check_output(
            args,
            cwd=str(repo_root),
            stderr=subprocess.STDOUT,
            timeout=timeout,
            shell=False,
        )
        text = out.decode("utf-8", errors="replace").strip()
        return True, text[:MAX_OUTPUT_CHARS]
    except subprocess.TimeoutExpired:
        return False, "Command timed out."
    except subprocess.CalledProcessError as e:
        out = (e.output or b"").decode("utf-8", errors="replace").strip()
        return False, out[:MAX_OUTPUT_CHARS] or f"Exit code {e.returncode}"
    except Exception as e:
        return False, f"Error: {e}"


if __name__ == "__main__":
    root = Path(".").resolve()
    ok, out = run_safe(root, ["git", "status"])
    print("git status ok:", ok)
    ok2, out2 = run_safe(root, ["rm", "-rf", "/"])
    print("dangerous blocked:", not ok2)
