# termux-ai-builder

A lightweight coding agent for **Android Termux**, **Linux**, and **macOS**.

It connects to the **Groq API**, inspects any Git repository, proposes a structured JSON plan, applies approved file changes safely, appends to the project's `NOTES.md`, and performs approved `git commit` and `git push`.

> Python is the trusted controller. The AI model only proposes structured JSON operations; Python validates and applies them.

---

## Features

- Works on Termux (Android), Linux, and macOS (Python 3 + git).
- No local Node/npm required — use Vercel or your CI for builds.
- Safe by design: strict JSON plan, path validation, secret-file blocking, command allowlist, backups before changes.
- Approval gates before applying changes, committing, or pushing.
- Append-only `NOTES.md` in the target repository.
- Repair flow: paste an error and get a minimal fix plan.
- Task branches before changes (e.g., `agent/<task>`).
- No secrets in code: Groq API key is read only from a local `.env` (ignored by git).

---

## Requirements

- Python 3 (standard library only)
- git
- ssh (recommended for GitHub)
- Optional: nano for editing files

### Android (Termux)

Use Termux from F-Droid or official GitHub releases.

```bash
pkg update && pkg upgrade -y
pkg install -y python git openssh nano
```

### Linux / macOS

Install `python3`, `git`, and `ssh` using your package manager. No global Python packages are required.

---

## Installation

```bash
git clone git@github.com:<your-username>/termux-ai-builder.git
cd termux-ai-builder
cp .env.example .env
chmod 600 .env
```

Edit `.env` and set:

- `GROQ_API_KEY` — your own Groq key
- `GROQ_MODEL` — a currently supported Groq model

Verify:

```bash
python config.py
python groq_client.py
```

Expected: `[CONFIG OK]` (API key hidden) and `[GROQ OK]`.

---

## Getting a Groq API Key

1. Go to https://console.groq.com
2. Sign in or create an account.
3. Open **API Keys**.
4. Create a new key and copy it.
5. Paste it into your local `.env` file only.
6. Never commit `.env` or share your key.

If a key is ever exposed, revoke it in the Groq console and create a new one.

---

## Usage

```bash
python agent.py
```

You will be asked for a target repository path (press Enter to use the current directory).

Menu:

1. **Scan repository** — files, package scripts, git branch and status.
2. **New task (plan + apply)** — describe a task; Groq proposes a JSON plan; you review and approve before any file changes.
3. **Repair from error** — enter a single-line error; Groq proposes a minimal fix; approve to apply.
4. **Git menu** — status, diff stat, recent commits, commit, push (with confirmation).
5. **Exit**

---

## Safety Model

- The model returns strict JSON with `summary`, `operations` (`write` / `delete` only), `checks`, and `notes_summary`.
- Path validation rejects absolute paths, `..` traversal, and paths outside the repo.
- Secret files (`.env`, keys, credentials, tokens) are never read or sent to the model.
- Allowlisted commands only; never `shell=True`; never raw model-generated shell strings.
- Backups are created before changes (stored in the agent repo's `backups/` folder).
- A task branch is created before applying changes.
- Explicit approval is required before applying, committing, or pushing.
- Never force-push.
- `NOTES.md` in the target repo is append-only.

---

## Project Layout

```text
termux-ai-builder/
├── agent.py
├── config.py
├── groq_client.py
├── repo_scanner.py
├── planner.py
├── file_manager.py
├── command_runner.py
├── notes_manager.py
├── git_manager.py
├── safety.py
├── .env.example
├── .gitignore
├── NOTES.md
├── README.md
└── LICENSE
```

---

## Security Reminder

- Never commit `.env`.
- Never paste real keys into source files, prompts, `NOTES.md`, or chat logs.
- Stop if a plan or command looks unexpected.

---

## License

MIT — see `LICENSE`.
```



---

## Multi-Provider & Rich TUI (branch: feat/multi-provider-tui)

- Providers: Groq, GitHub Models, OpenRouter, Gemini (any one key in `.env` works).
- Auto-fallback on rate limit / auth failure / transient errors.
- Sticky: starts with the last provider that worked.
- Shared memory in `.agent/` inside the target repo: `INSTRUCTIONS.md`, `MEMORY.md`, `STATE.json`, `NOTES_SUMMARY.md`, `archive/`.
- Context budget enforced (`MAX_INPUT_TOKENS` − `OUTPUT_RESERVE_TOKENS`), trimmed in safe order.
- Rich TUI with header panel, provider table, plan preview; falls back to plain CLI if `rich` not installed.
- Self-improve menu item with protected-files guard (cannot edit `safety.py`, `router.py`, `providers.py`, `config.py`, `memory.py`, `.env`, `.env.example`, `.gitignore`).
