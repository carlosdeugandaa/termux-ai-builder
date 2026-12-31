"""
config.py — loads local .env safely (multi-provider).

Reads:
  GROQ_API_KEY, GROQ_MODEL
  GITHUB_TOKEN, GITHUB_MODEL
  OPENROUTER_API_KEY, OPENROUTER_MODEL
  GEMINI_API_KEY, GEMINI_MODEL
  PROVIDER_ORDER, RATE_LIMIT_COOLDOWN_SECONDS
  MAX_REPAIR_ATTEMPTS, API_TIMEOUT_SECONDS
  MAX_INPUT_TOKENS, OUTPUT_RESERVE_TOKENS

Never prints secrets. Stdlib only.
"""

import os
from pathlib import Path


def _load_env_file(path: Path) -> None:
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


BASE_DIR = Path(__file__).resolve().parent
_load_env_file(BASE_DIR / ".env")


def _str(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


# ── Per-provider credentials ─────────────────────────────────
GROQ_API_KEY = _str("GROQ_API_KEY")
GROQ_MODEL = _str("GROQ_MODEL")

GITHUB_TOKEN = _str("GITHUB_TOKEN")
GITHUB_MODEL = _str("GITHUB_MODEL", "openai/gpt-4o-mini")

OPENROUTER_API_KEY = _str("OPENROUTER_API_KEY")
OPENROUTER_MODEL = _str("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")

GEMINI_API_KEY = _str("GEMINI_API_KEY")
GEMINI_MODEL = _str("GEMINI_MODEL", "gemini-3.8-flash")

# ── Router settings ──────────────────────────────────────────
PROVIDER_ORDER = [
    p.strip().lower()
    for p in _str("PROVIDER_ORDER", "groq,github,openrouter,gemini").split(",")
    if p.strip()
]
RATE_LIMIT_COOLDOWN_SECONDS = _int("RATE_LIMIT_COOLDOWN_SECONDS", 60)

# ── Agent settings ───────────────────────────────────────────
MAX_REPAIR_ATTEMPTS = _int("MAX_REPAIR_ATTEMPTS", 3)
API_TIMEOUT_SECONDS = _int("API_TIMEOUT_SECONDS", 60)

# ── Context budget ───────────────────────────────────────────
MAX_INPUT_TOKENS = _int("MAX_INPUT_TOKENS", 8000)
OUTPUT_RESERVE_TOKENS = _int("OUTPUT_RESERVE_TOKENS", 2000)

# Placeholders that mean "not configured"
_PLACEHOLDERS = {
    "put_your_groq_key_here",
    "choose_a_groq_model",
    "put_your_github_token_here",
    "put_your_openrouter_key_here",
    "put_your_gemini_key_here",
}


def _is_set(value: str) -> bool:
    return bool(value) and value not in _PLACEHOLDERS


def configured_providers() -> list[str]:
    """Return provider names that have a valid key + model set."""
    out = []
    if _is_set(GROQ_API_KEY) and _is_set(GROQ_MODEL):
        out.append("groq")
    if _is_set(GITHUB_TOKEN) and _is_set(GITHUB_MODEL):
        out.append("github")
    if _is_set(OPENROUTER_API_KEY) and _is_set(OPENROUTER_MODEL):
        out.append("openrouter")
    if _is_set(GEMINI_API_KEY) and _is_set(GEMINI_MODEL):
        out.append("gemini")
    return out


def validate_config() -> list[str]:
    """Return list of config issues (no secret values)."""
    issues: list[str] = []
    available = configured_providers()
    if not available:
        issues.append(
            "No provider configured. Set at least one API key + model in .env "
            "(e.g. GROQ_API_KEY + GROQ_MODEL)."
        )
    if MAX_INPUT_TOKENS <= OUTPUT_RESERVE_TOKENS:
        issues.append(
            "MAX_INPUT_TOKENS must be greater than OUTPUT_RESERVE_TOKENS."
        )
    return issues


if __name__ == "__main__":
    issues = validate_config()
    if issues:
        print("[CONFIG ERROR]")
        for i in issues:
            print(" -", i)
        raise SystemExit(1)
    print("[CONFIG OK]")
    print("Configured providers:", ", ".join(configured_providers()))
    print("Provider order:", ", ".join(PROVIDER_ORDER))
    print("Cooldown after rate limit:", RATE_LIMIT_COOLDOWN_SECONDS, "s")
    print("Timeout:", API_TIMEOUT_SECONDS, "s")
    print("Max repair attempts:", MAX_REPAIR_ATTEMPTS)
    print("Input budget:", MAX_INPUT_TOKENS, "tokens")
    print("Output reserve:", OUTPUT_RESERVE_TOKENS, "tokens")
    print("Secrets: [hidden]")
