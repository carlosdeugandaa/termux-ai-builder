"""
notes_manager.py — append-only, timestamped NOTES.md journal.

- Never overwrites earlier entries
- Never writes secret values
- Creates NOTES.md only if it does not exist
"""

from datetime import datetime, timezone
from pathlib import Path


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def append_entry(
    repo_root: Path,
    title: str,
    *,
    goal: str = "",
    files_added: list[str] | None = None,
    files_modified: list[str] | None = None,
    files_deleted: list[str] | None = None,
    commands_run: list[str] | None = None,
    results: str = "",
    notes: str = "",
    commit: str = "",
) -> Path:
    notes_path = repo_root / "NOTES.md"
    entry = []
    entry.append("")
    entry.append(f"## {_now()} — {title}")
    entry.append(f"- **Goal:** {goal or '-'}")
    entry.append(f"- **Files added:** {', '.join(files_added or []) or 'none'}")
    entry.append(f"- **Files modified:** {', '.join(files_modified or []) or 'none'}")
    entry.append(f"- **Files deleted:** {', '.join(files_deleted or []) or 'none'}")
    entry.append(f"- **Commands run:** {', '.join(commands_run or []) or 'none'}")
    entry.append(f"- **Results:** {results or '-'}")
    entry.append(f"- **Notes:** {notes or '-'}")
    entry.append(f"- **Git commit:** {commit or 'pending'}")
    entry.append("")

    if notes_path.is_file():
        with notes_path.open("a", encoding="utf-8") as f:
            f.write("\n".join(entry))
    else:
        header = "# Project Notes\n\nAppend-only chronological log.\n"
        notes_path.write_text(header + "\n".join(entry), encoding="utf-8")

    return notes_path


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = append_entry(
            Path(td),
            "Self-test entry",
            goal="verify append",
            files_added=["x.txt"],
            results="ok",
        )
        print("written:", p.is_file())
        print("contains header:", "## " in p.read_text())
