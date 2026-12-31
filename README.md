# termux-ai-builder

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue)](https://www.python.org/)
[![Stars](https://img.shields.io/github/stars/carlosdeugandaa/termux-ai-builder?style=flat-square&color=2563EB)](https://github.com/carlosdeugandaa/termux-ai-builder)

A **lightweight, AI‑powered coding assistant** designed for **Android Termux**, **Linux**, and **macOS**.  It leverages the **Groq API** (or alternative providers) to analyse a repository, generate a safe JSON‑based plan, and apply minimal, approved changes while keeping a full audit trail in `NOTES.md`.

---

## Table of Contents

- [Features](#features)
- [Quick Start](#quick-start)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
- [Safety Model](#safety-model)
- [Project Structure](#project-structure)
- [Security & Best Practices](#security--best-practices)
- [Contributing](#contributing)
- [License](#license)

---

## Features

- **Cross‑platform** – works on Termux (Android), Linux and macOS with only Python 3 and Git.
- **Zero‑node** – no npm/Yarn required; CI/CD can handle builds.
- **Safety‑first** – strict JSON plan, path validation, secret‑file protection, automatic backups, and explicit approval steps.
- **Provider agnostic** – Groq, GitHub Models, OpenRouter, Gemini (just add the key to `.env`).
- **Repair mode** – paste an error line and receive a minimal fix plan.
- **Task branches** – each operation runs on its own `agent/<task>` branch.
- **Append‑only notes** – every change is recorded in `NOTES.md` for full traceability.
- **Multi‑provider routing** – automatically falls back to alternative models if the primary provider fails or exceeds token limits.
- **Rich TUI** – interactive terminal UI for scanning, planning, and Git utilities.
- **Large‑file edit support** – efficient append/replace operations for files that exceed token budgets.

---

## Quick Start

```bash
# Clone the repository
git clone git@github.com:<your-username>/termux-ai-builder.git
cd termux-ai-builder

# Prepare environment
cp .env.example .env
chmod 600 .env   # keep the file private
```

Edit `.env` and add your Groq (or other) API key, then verify the setup:

```bash
python config.py   # → [CONFIG OK]
python groq_client.py   # → [GROQ OK]
```

Run the agent:

```bash
python agent.py
```

Follow the interactive menu to scan, plan, repair, or manage Git.

---

## Installation

### Prerequisites

| Platform | Required Packages |
|----------|-------------------|
| **Termux (Android)** | `python`, `git`, `openssh`, `nano` |
| **Linux / macOS** | `python3`, `git`, `ssh` (optional) |

#### Termux

```bash
pkg update && pkg upgrade -y
pkg install -y python git openssh nano
```

#### Linux / macOS

Use your favourite package manager, e.g.:

```bash
# Ubuntu/Debian
sudo apt-get install -y python3 git ssh

# macOS (Homebrew)
brew install python git
```

**Python dependencies** – the project now includes a few optional packages (e.g., `rich` for the TUI). Install them with:

```bash
pip install -r requirements.txt
```

If you prefer a pure‑standard‑library setup, the core functionality still works without them.

---

## Configuration

Copy the example environment file and insert your API credentials:

```bash
cp .env.example .env
```

```dotenv
# .env
GROQ_API_KEY=your-groq-key-here
GROQ_MODEL=llama3-8b-8192   # or any supported model
# Optional alternative providers
# OPENROUTER_API_KEY=...
# GEMINI_API_KEY=...
```

> **Important:** `.env` is listed in `.gitignore` and must never be committed.

Validate the configuration:

```bash
python config.py
```

You should see a masked success message.

---

## Usage

```bash
python agent.py
```

### Main Menu

1. **Scan repository** – summarises files, scripts, Git status.
2. **New task** – describe a change; the model returns a JSON plan; you approve before any modification.
3. **Repair from error** – paste a single‑line error; receive a minimal fix plan.
4. **Git utilities** – status, diff, recent commits, commit, push (all gated by confirmation).
5. **Exit**

All operations are logged in `NOTES.md` and can be reviewed later.

---

## Safety Model

- **JSON‑only plan** – `summary`, `operations` (`write` / `delete`), `checks`, `notes_summary`.
- **Path safety** – rejects absolute paths, `..` traversal, and paths outside the repository.
- **Secret protection** – files such as `.env`, keys, credentials, and tokens are never read or sent to the model.
- **Command allow‑list** – only vetted commands are executed; `shell=True` is never used.
- **Automatic backups** – original files are stored under `backups/` in the agent repository.
- **Branch isolation** – each task runs on its own `agent/<task>` branch.
- **Explicit approvals** – applying changes, committing, and pushing all require user confirmation.

---

## Project Structure

```
termux-ai-builder/
├── .agent/                # internal state, memory and archives
├── .env.example
├── .gitignore
├── LICENSE
├── NOTES.md
├── README.md
├── agent.py
├── config.py
├── command_runner.py
├── file_manager.py
├── git_manager.py
├── groq_client.py
├── planner.py
├── repo_scanner.py
├── safety.py
├── requirements.txt      # optional Python dependencies (e.g., rich)
├── providers.py          # multi‑provider routing logic
├── router.py
├── memory.py
├── context.py
├── tui.py                # rich terminal UI
└── ... (other modules)
```

---

## Security & Best Practices

- **Never commit** `.env` or any file containing secrets.
- **Never paste** real keys into prompts, `NOTES.md`, or chat logs.
- Review every generated plan before approval.
- Keep your dependencies up‑to‑date; the project uses only the Python standard library unless you install optional packages.

---

## Contributing

Contributions are welcome! Please:

1. Fork the repository.
2. Create a feature branch (`git checkout -b feat/your-feature`).
3. Ensure the code follows the existing style and passes any linting.
4. Open a Pull Request with a clear description of the change.

See `CONTRIBUTING.md` for detailed guidelines.

---

## License

MIT License – see the [LICENSE](LICENSE) file for details.
