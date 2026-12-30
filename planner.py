"""
planner.py — builds the prompt and validates the model's JSON plan.

Contract (strict JSON):
{
  "summary": "...",
  "operations": [
    {"action": "write", "path": "app/page.tsx", "content": "..."},
    {"action": "delete", "path": "old.ts", "reason": "..."}
  ],
  "checks": ["git status"],
  "notes_summary": "..."
}

Only write/delete actions are allowed. Paths validated by safety.py.
"""

import json
import re
from pathlib import Path

from safety import is_safe_content, is_secret_path, resolve_inside

ALLOWED_ACTIONS = {"write", "delete"}


def build_plan_prompt(user_task: str, repo_info: dict, context_files: dict[str, str]) -> list[dict]:
    """Create messages for Groq requesting a strict JSON plan."""
    system = (
        "You are a careful coding planner. Return ONLY valid JSON matching the contract. "
        "No markdown, no commentary. Allowed actions: write, delete. "
        "Never touch .env or secret files. Paths must be relative and inside the repo. "
        "IMPORTANT: prefer the SMALLEST possible change. Do NOT rewrite whole files unless truly required. "
        "For edits, output only the modified file content, not comments or explanations. "
        "If a file is large, fix only the specific lines instead of replacing the whole file."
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
    {{"action": "write", "path": "relative/path", "content": "full file content"}}
  ],
  "checks": ["git status"],
  "notes_summary": "what changed and why"
}}"""
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _extract_json(text: str) -> str:
    """Strip code fences and grab the outermost JSON object."""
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
            clean_ops.append({"action": "write", "path": path, "content": content})
        else:
            clean_ops.append({"action": "delete", "path": path})

    return True, {
        "summary": summary,
        "operations": clean_ops,
        "checks": checks if isinstance(checks, list) else [],
        "notes_summary": notes_summary,
    }


if __name__ == "__main__":
    sample = json.dumps({
        "summary": "test",
        "operations": [{"action": "write", "path": "tmp_test.txt", "content": "hi"}],
        "checks": [],
        "notes_summary": "test only"
    })
    root = Path(".").resolve()
    ok, res = validate_plan(sample, root)
    print("valid plan:", ok)
    bad = json.dumps({
        "summary": "bad",
        "operations": [{"action": "write", "path": "../../etc/x", "content": "x"}],
        "checks": [],
        "notes_summary": "bad"
    })
    ok2, res2 = validate_plan(bad, root)
    print("escape rejected:", not ok2)
