"""
config.py — loads local .env safely.

- Reads GROQ_API_KEY, GROQ_MODEL, MAX_REPAIR_ATTEMPTS,
  GROQ_TIMEOUT_SECONDS, GROQ_API_URL from .env
- Never prints secrets
- Stdlib only
"""

import os
from pathlib import Path


def _load_env_file(path: Path) -> None:
    """Load KEY=VALUE lines from .env into os.environ (no overwrite)."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


# Load .env from the folder this file lives in
BASE_DIR = Path(__file__).resolve().parent
_load_env_file(BASE_DIR / ".env")


# ── Public config values ─────────────────────────────────────
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "").strip()
GROQ_API_URL = os.environ.get(
    "GROQ_API_URL", "https://api.groq.com/openai/v1/chat/completions"
).strip()

def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default

MAX_REPAIR_ATTEMPTS = _int_env("MAX_REPAIR_ATTEMPTS", 3)
GROQ_TIMEOUT_SECONDS = _int_env("GROQ_TIMEOUT_SECONDS", 60)


def validate_config() -> list[str]:
    """Return list of missing/invalid config issues (no secret values)."""
    issues: list[str] = []
    if not GROQ_API_KEY or GROQ_API_KEY == "put_your_key_here":
        issues.append("GROQ_API_KEY is missing or placeholder.")
    if not GROQ_MODEL or GROQ_MODEL == "choose_a_current_supported_model":
        issues.append("GROQ_MODEL is missing or placeholder.")
    if not GROQ_API_URL.startswith("https://"):
        issues.append("GROQ_API_URL must start with https://")
    return issues


if __name__ == "__main__":
    problems = validate_config()
    if problems:
        print("[CONFIG ERROR]")
        for p in problems:
            print(" -", p)
        raise SystemExit(1)
    print("[CONFIG OK]")
    print("Model:", GROQ_MODEL)
    print("API URL:", GROQ_API_URL)
    print("Timeout:", GROQ_TIMEOUT_SECONDS, "s")
    print("Max repair attempts:", MAX_REPAIR_ATTEMPTS)
    print("API key: [hidden]")
