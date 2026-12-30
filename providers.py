"""
providers.py — provider registry for multi-provider agent.

Each provider describes:
  - endpoint URL (OpenAI-compatible /chat/completions)
  - which env key holds the API key
  - which env key holds the model name
  - max_input_tokens (safety cap; some providers may allow more)
  - headers builder

No secrets printed. Keys are read from config.py only.
"""

from dataclasses import dataclass
from typing import Callable

import config


@dataclass(frozen=True)
class Provider:
    name: str
    url: str
    key_value: str        # the actual key (from config)
    model: str            # the actual model name (from config)
    max_input_tokens: int
    header_builder: Callable[[str], dict]


def _bearer(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"}


# ── Registry ─────────────────────────────────────────────────
PROVIDERS: dict[str, Provider] = {
    "groq": Provider(
        name="groq",
        url="https://api.groq.com/openai/v1/chat/completions",
        key_value=config.GROQ_API_KEY,
        model=config.GROQ_MODEL,
        max_input_tokens=8192,
        header_builder=_bearer,
    ),
    "github": Provider(
        name="github",
        url="https://models.github.ai/inference/chat/completions",
        key_value=config.GITHUB_TOKEN,
        model=config.GITHUB_MODEL,
        max_input_tokens=8192,
        header_builder=_bearer,
    ),
    "openrouter": Provider(
        name="openrouter",
        url="https://openrouter.ai/api/v1/chat/completions",
        key_value=config.OPENROUTER_API_KEY,
        model=config.OPENROUTER_MODEL,
        max_input_tokens=16384,
        header_builder=_bearer,
    ),
    "gemini": Provider(
        name="gemini",
        url="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        key_value=config.GEMINI_API_KEY,
        model=config.GEMINI_MODEL,
        max_input_tokens=16384,
        header_builder=_bearer,
    ),
}


def get(name: str) -> Provider | None:
    return PROVIDERS.get(name.lower())


def all_names() -> list[str]:
    return list(PROVIDERS.keys())


def available() -> list[str]:
    """Providers whose key + model are configured (via config.py)."""
    return [n for n in all_names() if n in config.configured_providers()]


if __name__ == "__main__":
    print("All providers:", ", ".join(all_names()))
    print("Available:", ", ".join(available()) or "(none)")
    for n, p in PROVIDERS.items():
        has_key = bool(p.key_value)
        print(f"- {n}: url={p.url.split('/')[2]} model={p.model or '(unset)'} key={'set' if has_key else 'missing'} max_in={p.max_input_tokens}")
