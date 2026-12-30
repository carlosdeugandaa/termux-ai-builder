# termux-ai-builder

A lightweight, phone-friendly coding agent that runs in Android Termux, uses the Groq API, inspects a Git repo, proposes a structured plan, applies approved file changes safely, appends to NOTES.md, and performs approved git commit/push.

## Low-storage mode
- No local Node/npm required.
- Vercel handles final Next.js build verification.
- Groq API key lives only in local .env (ignored by git).

## Target repo (later)
- business-starter (sales website) — https://business-starter-templates.vercel.app
- Do NOT confuse with business-website-templatev2.

## Safety rules
- Python is the controller; the model returns strict JSON only.
- Reject unsafe paths and secret files.
- Allowlisted commands only; never shell=True.
- Backup/checkpoint before applying changes.
- Approval required before apply, commit, push.
- Never force-push.
- NOTES.md is append-only.

## Setup (Termux)
1. pkg install -y python git openssh
2. cd ~/termux-ai-builder
3. chmod +x setup.sh && ./setup.sh
4. Edit .env and set GROQ_API_KEY + GROQ_MODEL

## Milestones
- M1: scaffold
- M2: config + groq_client
- M3: repo_scanner
- M4: safety + planner + file_manager
- M5: notes_manager + git_manager + agent menu
- M6: push to GitHub, test on business-starter
