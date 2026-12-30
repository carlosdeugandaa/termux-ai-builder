"""
router.py — multi-provider chat router with automatic fallback.

- Tries providers in PROVIDER_ORDER (only configured ones).
- Sticky: starts with the last provider that worked.
- On 429: cooldown that provider, move to next.
- On 401/403: disable provider for the session, move to next.
- On 5xx / network: retry once, then move to next.
- Tracks per-provider cooldown until a timestamp.
- Never prints API keys.
"""

import json
import time
import urllib.error
import urllib.request

import config
import providers

# Session state
_last_ok: str | None = None                 # provider name
_cooldown_until: dict[str, float] = {}      # provider -> unix time
_disabled: set[str] = set()                 # auth failures for the session
_last_error: str = ""


def _now() -> float:
    return time.time()


def _in_cooldown(name: str) -> bool:
    until = _cooldown_until.get(name, 0)
    return until > _now()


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
    try:
        parsed = json.loads(body)
        content = parsed["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            return False, "Malformed response: content not text."
        return True, content
    except (KeyError, IndexError, json.JSONDecodeError) as e:
        return False, f"Malformed response: {e}"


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
        "max_tokens": 4096,
    }

    for attempt in (1, 2):
        status, body = _post(p.url, payload, headers, config.API_TIMEOUT_SECONDS)

        if status == 200:
            ok, text = _parse_content(body)
            if ok:
                return True, text
            return False, text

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

    # start with last working provider if still valid
    if _last_ok and _last_ok in configured and _last_ok not in _disabled:
        ordered.append(_last_ok)

    for name in config.PROVIDER_ORDER:
        if name in configured and name not in ordered:
            ordered.append(name)

    # include any configured providers not listed in PROVIDER_ORDER
    for name in providers.all_names():
        if name in configured and name not in ordered:
            ordered.append(name)

    return [n for n in ordered if n not in _disabled]


def chat(messages: list[dict], temperature: float = 0.2) -> tuple[bool, str]:
    """
    Try providers in order until one succeeds.
    Returns (True, text) or (False, last_error).
    """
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
            _last_ok = name
            _last_error = ""
            return True, out
        errors.append(f"{name}: {out}")

    _last_error = "; ".join(errors) or "All providers failed."
    return False, _last_error


def status_snapshot() -> dict:
    """For the TUI: current state of each provider."""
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
