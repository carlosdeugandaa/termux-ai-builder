"""
memory.py — shared, capped project memory inside the target repo.

Layout (inside target repo):
  .agent/INSTRUCTIONS.md     fixed system rules (small, never grows)
  .agent/MEMORY.md           evolving memory: goal, decisions, constraints (CAPPED)
  .agent/STATE.json          machine state: last provider, current task, files touched
  .agent/NOTES_SUMMARY.md    rolling summary of NOTES.md (CAPPED)
  .agent/archive/            old versions, never deleted

Caps (in characters, roughly tokens * 4):
  MEMORY.md        <= 4000 chars
  NOTES_SUMMARY.md <= 4000 chars
  INSTRUCTIONS.md  <= 2000 chars

When a cap is exceeded we archive the old file and replace with a trimmed
or summarized version. Summarization is done by the router (LLM) only when
explicitly requested (compact()); otherwise we just trim safely.
"""

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

CAP_MEMORY = 4000
CAP_NOTES_SUMMARY = 4000
CAP_INSTRUCTIONS = 2000

AGENT_DIR = ".agent"

DEFAULT_INSTRUCTIONS = """# Agent Instructions

You are a careful coding planner. Return ONLY valid JSON matching this contract:

{
  "summary": "short task summary",
  "operations": [
    {"action": "write",   "path": "relative/path", "content": "full file content"},
    {"action": "append",  "path": "relative/path", "content": "text to append"},
    {"action": "replace", "path": "relative/path", "find": "exact unique text", "replace": "new text"},
    {"action": "delete",  "path": "relative/path"}
  ],
  "checks": [],
  "notes_summary": "what changed and why"
}

Rules:
- Prefer the SMALLEST possible change.
- For large files (> 500 lines), use replace or append instead of write.
- Never touch .env, keys, credentials, or token files.
- Paths must be relative and inside the repo. No .. traversal.
- No markdown fences, no commentary outside the JSON.
"""

DEFAULT_MEMORY = """# Project Memory

## Goal
(describe the current business/project goal here)

## Decisions
- (none yet)

## Constraints
- Keep changes small and safe.

## Glossary
- (terms used in this project)
"""

DEFAULT_STATE = {
    "current_task": "",
    "last_provider": "",
    "last_model": "",
    "files_touched": [],
    "updated_at": "",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def agent_dir(repo_root: Path) -> Path:
    return repo_root / AGENT_DIR


def ensure(repo_root: Path) -> Path:
    """Create .agent/ and default files if missing. Returns the folder."""
    d = agent_dir(repo_root)
    (d / "archive").mkdir(parents=True, exist_ok=True)
    if not (d / "INSTRUCTIONS.md").exists():
        (d / "INSTRUCTIONS.md").write_text(DEFAULT_INSTRUCTIONS, encoding="utf-8")
    if not (d / "MEMORY.md").exists():
        (d / "MEMORY.md").write_text(DEFAULT_MEMORY, encoding="utf-8")
    if not (d / "STATE.json").exists():
        (d / "STATE.json").write_text(json.dumps(DEFAULT_STATE, indent=2), encoding="utf-8")
    if not (d / "NOTES_SUMMARY.md").exists():
        (d / "NOTES_SUMMARY.md").write_text("# Notes Summary\n\n(empty)\n", encoding="utf-8")
    return d


def _archive(d: Path, name: str) -> None:
    src = d / name
    if not src.exists():
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dst = d / "archive" / f"{name}.{stamp}"
    shutil.copy2(src, dst)


def _cap_trim(text: str, cap: int, keep_tail: bool = False) -> str:
    """Trim to cap. If keep_tail, keep the most recent end; else keep head."""
    if len(text) <= cap:
        return text
    if keep_tail:
        return text[-cap:]
    return text[:cap]


def read(repo_root: Path, name: str, cap: int | None = None) -> str:
    d = ensure(repo_root)
    p = d / name
    if not p.is_file():
        return ""
    text = p.read_text(encoding="utf-8", errors="replace")
    if cap:
        text = _cap_trim(text, cap)
    return text


def write(repo_root: Path, name: str, content: str, cap: int | None = None) -> None:
    """Write file with cap; archives old version if content would exceed cap."""
    d = ensure(repo_root)
    p = d / name
    if cap and len(content) > cap:
        _archive(d, name)
        content = _cap_trim(content, cap)
    p.write_text(content, encoding="utf-8")


def get_state(repo_root: Path) -> dict:
    d = ensure(repo_root)
    try:
        return json.loads((d / "STATE.json").read_text(encoding="utf-8"))
    except Exception:
        return dict(DEFAULT_STATE)


def set_state(repo_root: Path, **updates) -> None:
    d = ensure(repo_root)
    state = get_state(repo_root)
    state.update(updates)
    state["updated_at"] = _now_iso()
    (d / "STATE.json").write_text(json.dumps(state, indent=2), encoding="utf-8")


def context_snapshot(repo_root: Path) -> dict:
    """What the agent will send to the model each time (capped)."""
    return {
        "instructions": read(repo_root, "INSTRUCTIONS.md", cap=CAP_INSTRUCTIONS),
        "memory": read(repo_root, "MEMORY.md", cap=CAP_MEMORY),
        "notes_summary": read(repo_root, "NOTES_SUMMARY.md", cap=CAP_NOTES_SUMMARY),
    }


def compact_with_router(repo_root: Path, router) -> tuple[bool, str]:
    """
    Optional: ask the model to summarize MEMORY.md + NOTES_SUMMARY.md
    when they are too large. Archives old versions first.
    """
    d = ensure(repo_root)
    mem = read(repo_root, "MEMORY.md")
    notes = read(repo_root, "NOTES_SUMMARY.md")

    prompt = (
        "You are compacting project memory. Return a concise markdown that keeps "
        "goals, decisions, constraints, and glossary. Drop repetition. "
        "Maximum 3000 characters.\n\n"
        "=== MEMORY ===\n" + mem[:4000] + "\n\n=== NOTES SUMMARY ===\n" + notes[:4000]
    )
    ok, text = router.chat([
        {"role": "system", "content": "You compress project notes without losing key facts."},
        {"role": "user", "content": prompt},
    ])
    if not ok:
        return False, text

    _archive(d, "MEMORY.md")
    _archive(d, "NOTES_SUMMARY.md")
    write(repo_root, "MEMORY.md", text[:CAP_MEMORY], cap=CAP_MEMORY)
    write(repo_root, "NOTES_SUMMARY.md", "# Notes Summary\n\n(compacted)\n", cap=CAP_NOTES_SUMMARY)
    return True, "Memory compacted and archived."


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        d = ensure(root)
        print("agent dir exists:", d.is_dir())
        print("instructions len:", len(read(root, "INSTRUCTIONS.md")))
        print("memory len:", len(read(root, "MEMORY.md")))
        set_state(root, last_provider="groq", current_task="test")
        print("state:", get_state(root)["last_provider"])
        big = "A" * 10000
        write(root, "MEMORY.md", big, cap=CAP_MEMORY)
        print("memory capped to:", len(read(root, "MEMORY.md")))
        print("archive exists:", any((d / "archive").iterdir()))
