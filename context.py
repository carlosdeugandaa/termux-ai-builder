"""
context.py — builds the messages sent to the model within a token budget.

Key improvements for large files:
- If the task text mentions a file by name, we try to send its FULL content
  when it fits in the budget.
- If it doesn't fit, we send:
    * head excerpt (first N chars)
    * tail excerpt (last N chars)
    * + matching lines for any terms quoted in the task
- Progressive trimming as before if still over budget.

Budget:
  input_budget = MAX_INPUT_TOKENS - OUTPUT_RESERVE_TOKENS
  tokens estimated as chars / 4.
"""

import json
import re
from pathlib import Path

import config
import memory
import repo_scanner


def est_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _input_budget() -> int:
    return max(1000, config.MAX_INPUT_TOKENS - config.OUTPUT_RESERVE_TOKENS)


def _last_notes_entries(repo_root: Path, count: int = 3) -> str:
    notes = repo_root / "NOTES.md"
    if not notes.is_file():
        return ""
    text = notes.read_text(encoding="utf-8", errors="replace")
    parts, current = [], []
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


def _find_quoted_terms(task: str) -> list[str]:
    """Return quoted terms like "app/page.tsx" or `foo` from the task text."""
    terms = re.findall(r'"([^"]+)"', task) + re.findall(r"`([^`]+)`", task)
    return [t.strip() for t in terms if t.strip()]


def _snippet_around_terms(text: str, terms: list[str], window: int = 240, max_hits: int = 12) -> str:
    """Return small line-based excerpts around matches for the given terms."""
    lines = text.splitlines()
    hits = []
    for i, line in enumerate(lines):
        for t in terms:
            if t and t in line:
                start = max(0, i - 2)
                end = min(len(lines), i + 3)
                hits.append((start, end))
                break
        if len(hits) >= max_hits:
            break
    if not hits:
        return ""
    # merge overlapping ranges
    hits.sort()
    merged = []
    for s, e in hits:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    chunks = ["\n".join(lines[s:e]) for s, e in merged]
    out = "\n...\n".join(chunks)
    return out[:window * 4]


def _excerpt_for_file(repo_root: Path, rel_path: str, max_chars: int, task: str) -> str:
    """Return full content if it fits, else head+tail+matched lines."""
    full = repo_scanner.read_safe_excerpt(repo_root, rel_path)
    if not full:
        return ""
    if len(full) <= max_chars:
        return full

    # Too big: give head + tail + matching snippets
    terms = _find_quoted_terms(task)
    snippets = _snippet_around_terms(full, terms) if terms else ""

    head_size = max_chars // 3
    tail_size = max_chars // 3
    snippet_size = max_chars - head_size - tail_size
    out = []
    out.append(f"[FILE TRUNCATED — head {head_size} chars below]")
    out.append(full[:head_size])
    if snippets:
        out.append(f"\n[MATCHING SNIPPETS]\n{snippets[:snippet_size]}")
    out.append(f"\n[TAIL {tail_size} chars]\n{full[-tail_size:]}")
    return "\n".join(out)


def _relevant_excerpts(repo_root: Path, task: str, files: list[str], limit_files: int, limit_chars: int) -> dict[str, str]:
    picked: dict[str, str] = {}

    # 1) Files whose name appears in the task text (or in backticks/quotes)
    terms = _find_quoted_terms(task)
    for f in files:
        name = Path(f).name
        if name in task or f in task or any(name in t or f in t for t in terms) or any(part in task for part in f.split("/")[-2:] if part):
            picked[f] = _excerpt_for_file(repo_root, f, limit_chars, task)
            if len(picked) >= limit_files:
                return picked

    # 2) Common top-level files as fallback
    for common in ("package.json", "README.md", "NOTES.md"):
        if common in files and common not in picked:
            picked[common] = _excerpt_for_file(repo_root, common, limit_chars, task)
            if len(picked) >= limit_files:
                break

    return picked


def build_messages(repo_root: Path, task: str, repo_info: dict | None = None) -> tuple[bool, list[dict] | str]:
    root = repo_root.resolve()
    memory.ensure(root)

    budget = _input_budget()
    snap = memory.context_snapshot(root)
    instructions = snap["instructions"]
    mem_text = snap["memory"]
    notes_summary = snap["notes_summary"]
    summary = _repo_summary(root)

    files = repo_info["files"] if repo_info else repo_scanner.scan(root)["files"]

    # Progressive trimming levels. Start generous so large files can fit.
    levels = [
        {"files": 6, "chars": 40000, "notes_entries": 3},
        {"files": 4, "chars": 20000, "notes_entries": 2},
        {"files": 3, "chars": 8000,  "notes_entries": 2},
        {"files": 2, "chars": 3000,  "notes_entries": 1},
        {"files": 1, "chars": 1200,  "notes_entries": 1},
        {"files": 0, "chars": 0,     "notes_entries": 0},
    ]

    last_error = "Context too large."
    for level in levels:
        excerpts = _relevant_excerpts(root, task, files, level["files"], level["chars"])
        recent_notes = _last_notes_entries(root, level["notes_entries"]) if level["notes_entries"] else ""
        context_block = "\n\n".join(
            f"### {path}\n{content}" for path, content in excerpts.items()
        )
        user_prompt = f"""TASK: {task}

PROJECT MEMORY (shared across models):
{mem_text}

NOTES SUMMARY:
{notes_summary}

RECENT NOTES:
{recent_notes[:3000]}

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
            "Reduce MEMORY.md or NOTES_SUMMARY.md, or raise MAX_INPUT_TOKENS in .env."
        )

    return False, last_error


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / ".git").mkdir()
        (root / "README.md").write_text("# Test repo\n" + ("line\n" * 500))
        ok, res = build_messages(root, 'Update README.md title "Test repo"')
        print("build ok:", ok)
        if ok:
            user_msg = res[1]["content"]
            print("has full README:", "line" in user_msg and len(user_msg) > 1000)
            print("approx chars:", len(user_msg))
        else:
            print("error:", res)
