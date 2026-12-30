"""
context.py — builds the messages sent to the model within a token budget.

Order of context:
  1. INSTRUCTIONS.md        (fixed, small)
  2. MEMORY.md              (capped)
  3. NOTES_SUMMARY.md       (capped) + last 3 raw NOTES.md entries
  4. Repo scan summary      (file list, scripts, branch)
  5. Relevant file excerpts (biggest variable — trimmed first)
  6. The user task

Budget:
  input_budget = MAX_INPUT_TOKENS - OUTPUT_RESERVE_TOKENS
  Tokens are estimated as chars / 4 (no tokenizer dependency).

If over budget, we trim in this order:
  1. Drop low-relevance file excerpts
  2. Drop older NOTES entries
  3. Shrink file excerpts
  4. Shrink MEMORY.md
  5. If still over, return False with a clear message
"""

import json
from pathlib import Path

import config
import memory
import repo_scanner


def est_tokens(text: str) -> int:
    """Conservative estimate: 4 chars per token."""
    return max(1, len(text) // 4)


def _input_budget() -> int:
    return max(1000, config.MAX_INPUT_TOKENS - config.OUTPUT_RESERVE_TOKENS)


def _last_notes_entries(repo_root: Path, count: int = 3) -> str:
    notes = repo_root / "NOTES.md"
    if not notes.is_file():
        return ""
    text = notes.read_text(encoding="utf-8", errors="replace")
    # Split on lines starting with "## "
    parts = []
    current = []
    for line in text.splitlines():
        if line.startswith("## ") and current:
            parts.append("\n".join(current))
            current = [line]
        else:
            current.append(line)
    if current:
        parts.append("\n".join(current))
    tail = parts[-count:] if parts else []
    return "\n\n".join(tail)


def _repo_summary(repo_root: Path) -> str:
    info = repo_scanner.scan(repo_root)
    summary = {
        "files_count": len(info["files"]),
        "scripts": list(info["package_scripts"].keys()),
        "branch": info["git"]["branch"],
        "has_notes": info["has_notes"],
        "files_sample": info["files"][:30],
    }
    return json.dumps(summary, indent=2)


def _relevant_excerpts(repo_root: Path, task: str, files: list[str], limit_files: int, limit_chars: int) -> dict[str, str]:
    picked: dict[str, str] = {}

    # 1) Files whose name appears in the task text
    for f in files:
        name = Path(f).name
        if name in task or f in task:
            picked[f] = repo_scanner.read_safe_excerpt(repo_root, f)[:limit_chars]
            if len(picked) >= limit_files:
                return picked

    # 2) Common top-level files as fallback
    for common in ("package.json", "README.md", "NOTES.md"):
        if common in files and common not in picked:
            picked[common] = repo_scanner.read_safe_excerpt(repo_root, common)[:limit_chars]
            if len(picked) >= limit_files:
                break

    return picked


def build_messages(repo_root: Path, task: str, repo_info: dict | None = None) -> tuple[bool, list[dict] | str]:
    """
    Build the chat messages within the token budget.
    Returns (True, messages) or (False, error_reason).
    """
    root = repo_root.resolve()
    memory.ensure(root)

    budget = _input_budget()

    instructions = memory.context_snapshot(root)["instructions"]
    mem_text = memory.context_snapshot(root)["memory"]
    notes_summary = memory.context_snapshot(root)["notes_summary"]
    recent_notes = _last_notes_entries(root)
    summary = _repo_summary(root)

    files = repo_info["files"] if repo_info else repo_scanner.scan(root)["files"]

    # Progressive trimming levels
    levels = [
        {"files": 4, "chars": 4000, "notes_entries": 3},
        {"files": 3, "chars": 2500, "notes_entries": 2},
        {"files": 2, "chars": 1500, "notes_entries": 1},
        {"files": 1, "chars": 800, "notes_entries": 1},
        {"files": 0, "chars": 0, "notes_entries": 0},
    ]

    last_error = "Context too large."
    for level in levels:
        excerpts = _relevant_excerpts(root, task, files, level["files"], level["chars"])
        if level["notes_entries"] == 0:
            recent_notes_trimmed = ""
        else:
            recent_notes_trimmed = _last_notes_entries(root, level["notes_entries"])

        context_block = "\n\n".join(
            f"### {path}\n{content}" for path, content in excerpts.items()
        )

        user_prompt = f"""TASK: {task}

PROJECT MEMORY (shared across models):
{mem_text}

NOTES SUMMARY:
{notes_summary}

RECENT NOTES:
{recent_notes_trimmed[:3000]}

REPO SUMMARY:
{summary}

SELECTED FILES:
{context_block}

Return ONLY valid JSON matching the contract described in instructions."""

        messages = [
            {"role": "system", "content": instructions},
            {"role": "user", "content": user_prompt},
        ]

        total_chars = len(instructions) + len(user_prompt)
        est = est_tokens(str(total_chars))
        if est <= budget:
            return True, messages

        last_error = (
            f"Context still too large after trimming (est {est} > budget {budget} tokens). "
            "Reduce MEMORY.md or NOTES_SUMMARY.md."
        )

    return False, last_error


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / ".git").mkdir()
        (root / "README.md").write_text("# Test repo\n" * 100)
        ok, res = build_messages(root, "Update README.md title")
        print("build ok:", ok)
        if ok:
            print("messages:", len(res))
            print("first role:", res[0]["role"])
            print("second role:", res[1]["role"])
        else:
            print("error:", res)
