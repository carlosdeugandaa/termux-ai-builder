"""
router.py — multi-provider chat router with automatic fallback.

- Tries providers in PROVIDER_ORDER (only configured ones).
- Sticky to the last provider that worked.
- 429 → cooldown and fall back.
- 401/403 → disable for the session and fall back.
- 5xx / network → retry once, then fall back.
- max_tokens: uses config.OUTPUT_RESERVE_TOKENS, clamped to
  the provider's max_input_tokens so we never exceed the model limit.
- Never prints API keys.
"""

import json
import time
import urllib.error
import urllib.request

import config
import providers

_last_ok: str | None = None
_cooldown_until: dict[str, float] = {}
_disabled: set[str] = set()
_last_error: str = ""


def _now() -> float:
    return time.time()


def _in_cooldown(name: str) -> bool:
    return _cooldown_until.get(name, 0) > _now()


def _post(url: str, payload: dict, headers: dict, timeout: int) -> tuple[int, str]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        return e.code, body
    except urllib.error.URLError as e:
        return 0, f"Network error: {e.reason}"
    except TimeoutError:
        return 0, "Request timed out."


def _parse_content(body: str) -> tuple[bool, str]:
    """
    Try OpenAI-style JSON first. If the provider returns plain text
    (GitHub Models sometimes answers with a short plain string when the
    prompt is trivial), accept it.
    """
    stripped = (body or "").strip()
    if not stripped:
        return False, "Empty response body."
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        # Plain-text reply (not JSON) — accept as content
        return True, stripped

    # OpenAI-style response
    try:
        content = parsed["choices"][0]["message"]["content"]
        if isinstance(content, str):
            return True, content
        return False, "Malformed response: content not text."
    except (KeyError, IndexError, TypeError):
        # Some providers return {"error": "..."} or other shapes
        if isinstance(parsed, dict) and "error" in parsed:
            return False, f"Provider error: {parsed['error']}"
        return False, f"Unexpected response shape: {stripped[:200]}"


def _compute_max_tokens(p) -> int:
    """
    We send desired output = config.OUTPUT_RESERVE_TOKENS.
    But we must not exceed the provider's total budget.
    Approximate input tokens = len of messages (not known here), so keep a
    safe clamp: never ask for more than half the provider's max_input_tokens.
    """
    desired = config.OUTPUT_RESERVE_TOKENS
    ceiling = max(1024, p.max_input_tokens // 2)
    return min(desired, ceiling)


def _call_one(name: str, messages: list[dict], temperature: float) -> tuple[bool, str]:
    p = providers.get(name)
    if not p:
        return False, f"Unknown provider: {name}"

    headers = {
        "Content-Type": "application/json",
        "User-Agent": "termux-ai-builder/1.0",
    }
    headers.update(p.header_builder(p.key_value))

    payload = {
        "model": p.model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": _compute_max_tokens(p),
    }

    for attempt in (1, 2):
        status, body = _post(p.url, payload, headers, config.API_TIMEOUT_SECONDS)

        if status == 200:
            ok, text = _parse_content(body)
            return (True, text) if ok else (False, text)

        if status == 429:
            _cooldown_until[name] = _now() + config.RATE_LIMIT_COOLDOWN_SECONDS
            return False, f"Rate limited (429). Cooling down {config.RATE_LIMIT_COOLDOWN_SECONDS}s."

        if status in (401, 403):
            _disabled.add(name)
            return False, f"Auth failed ({status}). Disabling provider for this session."

        if status in (0, 500, 502, 503, 504):
            if attempt == 1:
                time.sleep(2)
                continue
            return False, f"Transient error ({status}): {body[:200]}"

        return False, f"HTTP {status}: {body[:200]}"

    return False, "Exhausted retries."


def _order() -> list[str]:
    configured = set(config.configured_providers())
    ordered: list[str] = []
    if _last_ok and _last_ok in configured and _last_ok not in _disabled:
        ordered.append(_last_ok)
    for name in config.PROVIDER_ORDER:
        if name in configured and name not in ordered:
            ordered.append(name)
    for name in providers.all_names():
        if name in configured and name not in ordered:
            ordered.append(name)
    return [n for n in ordered if n not in _disabled]


def _looks_like_json(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if t.startswith("```"):
        t = t.strip("`")
    return t.startswith("{") and t.endswith("}")


def chat(messages: list[dict], temperature: float = 0.2, require_json: bool = False) -> tuple[bool, str]:
    global _last_ok, _last_error
    candidates = _order()
    if not candidates:
        return False, "No provider configured. Set at least one key + model in .env."

    errors = []
    for name in candidates:
        if _in_cooldown(name):
            errors.append(f"{name}: in cooldown")
            continue
        ok, out = _call_one(name, messages, temperature)
        if ok:
            if require_json and not _looks_like_json(out):
                errors.append(f"{name}: non-JSON reply (trying next)")
                continue
            _last_ok = name
            _last_error = ""
            return True, out
        errors.append(f"{name}: {out}")

    _last_error = "; ".join(errors) or "All providers failed."
    return False, _last_error


def status_snapshot() -> dict:
    configured = set(config.configured_providers())
    snap = {}
    for name in providers.all_names():
        snap[name] = {
            "configured": name in configured,
            "disabled": name in _disabled,
            "cooldown_remaining": max(0, int(_cooldown_until.get(name, 0) - _now())),
            "last_ok": _last_ok == name,
        }
    return snap


if __name__ == "__main__":
    print("Available providers:", config.configured_providers())
    ok, out = chat([
        {"role": "system", "content": "Reply with exactly: ROUTER_OK"},
        {"role": "user", "content": "ping"},
    ])
    if ok:
        print("[ROUTER OK]", out.strip()[:120])
    else:
        print("[ROUTER FAILED]", out)
