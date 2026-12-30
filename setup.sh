#!/usr/bin/env bash
# setup.sh — Termux agent setup (lightweight mode)
# Checks tools, creates .env from .env.example if missing.

set -u

echo "=== Termux AI Builder Setup ==="

MISSING=""
check() {
  if command -v "$1" >/dev/null 2>&1; then
    echo "[OK] $1"
  else
    echo "[MISSING] $1"
    MISSING="$MISSING $1"
  fi
}

check python
check git
check ssh

if [ -n "$MISSING" ]; then
  echo "Missing:$MISSING"
  echo "Run: pkg install -y python git openssh"
  exit 1
fi

if [ ! -f .env.example ]; then
  echo "[ERROR] .env.example missing"
  exit 1
fi

if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
  echo "[OK] Created .env (permissions 600). Edit it and add your GROQ_API_KEY."
else
  echo "[OK] .env already exists"
fi

chmod +x setup.sh 2>/dev/null || true

if [ -d .git ]; then
  if git check-ignore .env >/dev/null 2>&1; then
    echo "[OK] .env is ignored by git"
  else
    echo "[WARN] .env is NOT ignored by git!"
  fi
fi

echo "=== Setup checks done ==="
