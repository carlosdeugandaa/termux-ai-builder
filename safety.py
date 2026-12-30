"""
safety.py — shared safety helpers for the agent.

- Resolve paths and keep them inside a project root.
- Reject secret-like filenames (.env, keys, credentials).
- Reject oversized or binary payloads.
"""

from pathlib import Path

# File names that must never be read or sent to the model.
SECRET_PATTERNS = (
    ".env",
    ".env.",
    "id_rsa",
    "id_ed25519",
    ".pem",
    ".key",
    "credentials",
    "secret",
    "token",
)

MAX_CONTENT_BYTES = 200_000  # ~200 KB cap for any single file operation


def is_secret_path(path: Path) -> bool:
    """True if the path looks like a secret/credential file."""
    name = path.name.lower()
    if name == ".env.example":
        return False
    for pat in SECRET_PATTERNS:
        if pat in name:
            return True
    return False


def resolve_inside(root: Path, relative_path: str) -> Path | None:
    """
    Resolve relative_path inside root.
    Returns resolved Path, or None if it escapes root or is absolute.
    """
    if not relative_path or relative_path.startswith("/"):
        return None
    root_resolved = root.resolve()
    candidate = (root_resolved / relative_path).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        return None
    return candidate


def is_safe_content(content: str) -> tuple[bool, str]:
    """Reject overly large content or NUL bytes (likely binary)."""
    encoded = content.encode("utf-8", errors="replace")
    if len(encoded) > MAX_CONTENT_BYTES:
        return False, f"Content too large ({len(encoded)} bytes)."
    if "\x00" in content:
        return False, "Binary content (NUL byte) rejected."
    return True, ""


if __name__ == "__main__":
    # Quick self-test
    root = Path(".").resolve()
    print("inside ok:", resolve_inside(root, "README.md") is not None)
    print("escape blocked:", resolve_inside(root, "../../etc/passwd") is None)
    print("secret blocked:", is_secret_path(Path(".env")))
    print("env example allowed:", not is_secret_path(Path(".env.example")))
    print("binary blocked:", not is_safe_content("a\x00b")[0])
