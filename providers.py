"""
providers.py — provider registry for multi-provider agent.

max_input_tokens values are conservative defaults per provider.
Adjust if you switch to a model with a bigger/smaller total context.
"""

from dataclasses import dataclass
from typing import Callable

import config


@dataclass(frozen=True)
class Provider:
    name: str
    url: str
    key_value: str
    model: str
    max_input_tokens: int
    header_builder: Callable[[str], dict]


def _bearer(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"}


PROVIDERS: dict[str, Provider] = {
    "groq": Provider(
        name="groq",
        url="https://api.groq.com/openai/v1/chat/completions",
        key_value=config.GROQ_API_KEY,
        model=config.GROQ_MODEL,
        # llama-3.3-70b-versatile = 32k total on Groq (conservative)
        max_input_tokens=32000,
        header_builder=_bearer,
    ),
    "github": Provider(
        name="github",
        url="https://models.github.ai/inference/chat/completions",
        key_value=config.GITHUB_TOKEN,
        model=config.GITHUB_MODEL,
        # gpt-4o-mini on GitHub Models = 128k total
        max_input_tokens=128000,
        header_builder=_bearer,
    ),
    "openrouter": Provider(
        name="openrouter",
        url="https://openrouter.ai/api/v1/chat/completions",
        key_value=config.OPENROUTER_API_KEY,
        model=config.OPENROUTER_MODEL,
        # Most :free models: 32k–128k; 32k is a safe default
        max_input_tokens=32000,
        header_builder=_bearer,
    ),
    "gemini": Provider(
        name="gemini",
        url="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        key_value=config.GEMINI_API_KEY,
        model=config.GEMINI_MODEL,
        # gemini-2.0-flash supports ~1M, but keep conservative for cost
        max_input_tokens=128000,
        header_builder=_bearer,
    ),
}


def get(name: str) -> Provider | None:
    return PROVIDERS.get(name.lower())


def all_names() -> list[str]:
    return list(PROVIDERS.keys())


def available() -> list[str]:
    return [n for n in all_names() if n in config.configured_providers()]


if __name__ == "__main__":
    print("All providers:", ", ".join(all_names()))
    print("Available:", ", ".join(available()) or "(none)")
    for n, p in PROVIDERS.items():
        has_key = bool(p.key_value)
        print(f"- {n}: url={p.url.split('/')[2]} model={p.model or '(unset)'} "
              f"key={'set' if has_key else 'missing'} max_in={p.max_input_tokens}")
