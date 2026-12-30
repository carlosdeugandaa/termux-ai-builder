"""
groq_client.py — minimal, safe Groq API client (OpenAI-compatible).

- Stdlib only (urllib), no third-party packages.
- Reads settings from config.py.
- Never logs API keys or Authorization headers.
- Handles timeouts, rate limits (429), transient errors with bounded retries.
- Returns (ok, text_or_error).
"""

import json
import time
import urllib.error
import urllib.request

import config

# Retry/backoff settings (conservative for mobile networks)
MAX_RETRIES = 3
BACKOFF_SECONDS = 2


def _post_json(url: str, payload: dict, headers: dict, timeout: int):
    """Low-level POST JSON using urllib. Returns (status, body_text)."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers=headers,
        method="POST",
    )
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


def chat(messages: list[dict], temperature: float = 0.2) -> tuple[bool, str]:
    """
    Send chat messages to Groq.
    messages: [{"role": "system"|"user"|"assistant", "content": "..."}]
    Returns (True, assistant_text) or (False, error_message).
    """
    issues = config.validate_config()
    if issues:
        return False, "Config error: " + "; ".join(issues)

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {config.GROQ_API_KEY}",
        "User-Agent": "termux-ai-builder/1.0",
    }

    payload = {
        "model": config.GROQ_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": 4096,
    }

    last_error = "Unknown error"

    for attempt in range(1, MAX_RETRIES + 1):
        status, body = _post_json(
            config.GROQ_API_URL, payload, headers, config.GROQ_TIMEOUT_SECONDS
        )

        # Success
        if status == 200:
            try:
                parsed = json.loads(body)
                content = parsed["choices"][0]["message"]["content"]
                if not isinstance(content, str):
                    return False, "Malformed response: content is not text."
                return True, content
            except (KeyError, IndexError, json.JSONDecodeError) as e:
                return False, f"Malformed response from Groq: {e}"

        # Rate limit — backoff and retry
        if status == 429:
            last_error = "Rate limit reached (429)."
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF_SECONDS * attempt)
                continue
            return False, last_error + " Try again later."

        # Server/transient errors — retry
        if status in (0, 500, 502, 503, 504):
            last_error = f"Transient error (status {status}): {body[:200]}"
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF_SECONDS * attempt)
                continue
            return False, last_error

        # Other HTTP errors — do not retry
        return False, f"HTTP {status}: {body[:300]}"

    return False, last_error


if __name__ == "__main__":
    # Simple connectivity test. No secrets are printed.
    ok, out = chat(
        [
            {"role": "system", "content": "Reply with exactly: GROQ_OK"},
            {"role": "user", "content": "ping"},
        ]
    )
    if ok:
        print("[GROQ OK] Response:", out.strip()[:120])
    else:
        print("[GROQ FAILED]", out)
