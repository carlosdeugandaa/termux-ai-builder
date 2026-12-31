"""
planner.py — builds the prompt and validates the model's JSON plan.

Allowed actions: write, append, replace, delete.
All paths validated by safety.py.

replace requires:
  - find: non-empty string
  - replace: string (may be empty to remove matched text)
  - find must occur exactly once in the target file (checked at apply time too)
"""

import json
import re
from pathlib import Path

from safety import is_safe_content, is_secret_path, resolve_inside

ALLOWED_ACTIONS = {"write", "append", "replace", "delete"}


def build_plan_prompt(user_task: str, repo_info: dict, context_files: dict[str, str]) -> list[dict]:
    """Fallback prompt builder. Prefer context.build_messages() in the new flow."""
    system = (
        "You are a careful coding planner. Return ONLY valid JSON matching the contract. "
        "No markdown, no commentary. Allowed actions: write, append, replace, delete. "
        "Never touch .env or secret files. Paths must be relative and inside the repo. "
        "IMPORTANT: prefer the SMALLEST possible change. Use replace for localized edits, "
        "append for new sections at the end. Do not rewrite whole large files."
    )

    context_block = "\n\n".join(
        f"### {path}\n{content[:2500]}" for path, content in context_files.items()
    )

    user = f"""TASK: {user_task}

REPO INFO:
{json.dumps(repo_info, indent=2)[:4000]}

SELECTED FILES:
{context_block[:6000]}

Return JSON:
{{
  "summary": "short task summary",
  "operations": [
    {{"action": "write",   "path": "relative/path", "content": "full file content"}},
    {{"action": "append",  "path": "relative/path", "content": "text to append"}},
    {{"action": "replace", "path": "relative/path", "find": "exact unique text", "replace": "new text"}}
  ],
  "checks": ["git status"],
  "notes_summary": "what changed and why"
}}"""
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _extract_json(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def validate_plan(raw_text: str, repo_root: Path) -> tuple[bool, dict | str]:
    """Parse and validate a model plan. Returns (True, plan) or (False, error)."""
    try:
        data = json.loads(_extract_json(raw_text))
    except json.JSONDecodeError as e:
        return False, f"Invalid JSON: {e}"

    if not isinstance(data, dict):
        return False, "Plan must be a JSON object."

    summary = data.get("summary", "")
    operations = data.get("operations", [])
    checks = data.get("checks", [])
    notes_summary = data.get("notes_summary", "")

    if not isinstance(operations, list) or not operations:
        return False, "operations must be a non-empty list."

    clean_ops = []
    for i, op in enumerate(operations):
        if not isinstance(op, dict):
            return False, f"Operation {i} is not an object."
        action = op.get("action")
        path = op.get("path")
        if action not in ALLOWED_ACTIONS:
            return False, f"Operation {i}: action '{action}' not allowed."
        if not isinstance(path, str) or not path:
            return False, f"Operation {i}: invalid path."

        resolved = resolve_inside(repo_root, path)
        if resolved is None:
            return False, f"Operation {i}: path escapes repo or is absolute ({path})."
        if is_secret_path(resolved):
            return False, f"Operation {i}: secret file rejected ({path})."

        if action == "write":
            content = op.get("content")
            if not isinstance(content, str):
                return False, f"Operation {i}: write requires string content."
            ok, err = is_safe_content(content)
            if not ok:
                return False, f"Operation {i}: {err}"

            # Guard: block write to existing file unless it is a stub replacement
            # (i.e. much smaller than the existing file).
            existing = (repo_root / path)
            if existing.exists():
                old_size = len(existing.read_text(encoding="utf-8", errors="replace"))
                new_size = len(content)
                if new_size < old_size * 0.5:
                    return False, (
                        f"Operation {i}: write would shrink existing {path} from "
                        f"{old_size} to {new_size} bytes. Use replace or append instead."
                    )

            clean_ops.append({"action": "write", "path": path, "content": content})

        elif action == "append":
            content = op.get("content")
            if not isinstance(content, str) or not content:
                return False, f"Operation {i}: append requires non-empty string content."
            ok, err = is_safe_content(content)
            if not ok:
                return False, f"Operation {i}: {err}"
            clean_ops.append({"action": "append", "path": path, "content": content})

        elif action == "replace":
            find_s = op.get("find")
            replace_s = op.get("replace")
            if not isinstance(find_s, str) or not find_s:
                return False, f"Operation {i}: replace requires non-empty 'find'."
            if not isinstance(replace_s, str):
                return False, f"Operation {i}: replace requires string 'replace'."
            ok, err = is_safe_content(replace_s)
            if not ok:
                return False, f"Operation {i}: {err}"
            clean_ops.append({
                "action": "replace",
                "path": path,
                "find": find_s,
                "replace": replace_s,
            })

        else:  # delete
            clean_ops.append({"action": "delete", "path": path})

    return True, {
        "summary": summary,
        "operations": clean_ops,
        "checks": checks if isinstance(checks, list) else [],
        "notes_summary": notes_summary,
    }


if __name__ == "__main__":
    root = Path(".").resolve()
    sample_ok = json.dumps({
        "summary": "add sections",
        "operations": [
            {"action": "replace", "path": "README.md", "find": "# termux", "replace": "# termux-ai-builder"},
            {"action": "append",  "path": "README.md", "content": "\n<!-- end -->\n"},
        ],
        "checks": [],
        "notes_summary": "tweak",
    })
    ok, res = validate_plan(sample_ok, root)
    print("valid plan:", ok)

    bad = json.dumps({
        "summary": "bad",
        "operations": [{"action": "replace", "path": "README.md", "find": "", "replace": "x"}],
        "checks": [],
        "notes_summary": "bad",
    })
    ok2, res2 = validate_plan(bad, root)
    print("empty find rejected:", not ok2)

    bad2 = json.dumps({
        "summary": "bad",
        "operations": [{"action": "write", "path": "../../etc/x", "content": "x"}],
        "checks": [],
        "notes_summary": "bad",
    })
    ok3, res3 = validate_plan(bad2, root)
    print("escape rejected:", not ok3)
