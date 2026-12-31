"""
agent.py — interactive coding agent for termux-ai-builder.

Multi-provider + shared memory + rich TUI + self-edit guard.

Menu:
  1. Scan repository
  2. New task (plan + apply)
  3. Repair from error
  4. Models (providers, ping, force)
  5. Git menu
  6. Self-improve (edit this agent, protected files guarded)
  7. Exit
"""

from pathlib import Path

import command_runner
import config
import context
import file_manager
import git_manager
import memory
import notes_manager
import planner
import providers
import repo_scanner
import router
import tui


# ── Files the agent may NOT modify when editing itself ───────
PROTECTED_SELF_FILES = {
    "safety.py",
    "router.py",
    "providers.py",
    "config.py",
    "memory.py",
    ".env",
    ".env.example",
    ".gitignore",
}


def _is_protected(path: str) -> bool:
    return any(path.endswith(p) or path == p for p in PROTECTED_SELF_FILES)


def _active_label() -> tuple[str, str]:
    """Return (provider, model) of last successful call or first configured."""
    snap = router.status_snapshot()
    for name, st in snap.items():
        if st.get("last_ok"):
            p = providers.get(name)
            return name, (p.model if p else "")
    avail = config.configured_providers()
    if avail:
        p = providers.get(avail[0])
        return avail[0], (p.model if p else "")
    return "(none)", ""


def _models_map() -> dict[str, str]:
    return {n: p.model for n, p in providers.PROVIDERS.items()}


def choose_repo() -> Path | None:
    raw = tui.ask("Path to target repository (or . for current directory)", ".")
    path = Path(raw).expanduser().resolve()
    if not path.is_dir():
        tui.error(f"Not a directory: {path}")
        return None
    if not (path / ".git").is_dir():
        tui.warn("This folder is not a git repository.")
    return path


def show_header(repo_root: Path) -> None:
    memory.ensure(repo_root)
    info = repo_scanner.scan(repo_root)
    prov, model = _active_label()
    snap = router.status_snapshot()
    budget = max(1000, config.MAX_INPUT_TOKENS - config.OUTPUT_RESERVE_TOKENS)
    used = 0  # rough estimate; shown after context build
    tui.header(
        str(repo_root),
        prov,
        model,
        snap,
        used,
        budget,
        branch=info["git"]["branch"],
    )


def _print_plan_and_confirm(plan: dict, protect_self: bool) -> bool:
    tui.show_plan(plan)
    if protect_self:
        blocked = [op["path"] for op in plan["operations"] if _is_protected(op["path"])]
        if blocked:
            tui.error("Self-edit blocked on protected files: " + ", ".join(blocked))
            return False
    return tui.confirm("Apply this plan?", default=False)


def _apply_and_log(repo_root: Path, plan: dict, task: str) -> bool:
    ok, result = file_manager.apply_plan(repo_root, plan)
    if not ok:
        tui.error(f"Apply failed: {result.get('error')}")
        return False
    tui.ok("Applied.")
    tui.info(result["report"])

    notes_manager.append_entry(
        repo_root,
        title=task[:60],
        goal=task,
        files_added=result["added"],
        files_modified=result["modified"],
        files_deleted=result["deleted"],
        notes=plan.get("notes_summary", ""),
    )
    tui.ok("NOTES.md updated.")

    # update memory state
    prov, model = _active_label()
    memory.set_state(
        repo_root,
        current_task=task[:120],
        last_provider=prov,
        last_model=model,
        files_touched=result["added"] + result["modified"] + result["deleted"],
    )

    if tui.confirm("Commit changes?", default=False):
        msg = tui.ask("Commit message", f"chore: {task[:60]}")
        ok2, out = git_manager.commit_all(repo_root, msg)
        if not ok2:
            tui.error(f"Commit failed: {out}")
            return False
        tui.ok("Committed.")
        if tui.confirm("Push to origin?", default=False):
            ok3, out3 = git_manager.push_current(repo_root)
            tui.ok("Pushed.") if ok3 else tui.error(f"Push failed: {out3}")
    return True


def task_flow(repo_root: Path, protect_self: bool = False) -> None:
    task = tui.ask("Describe your task")
    if not task:
        return
    ok, messages = context.build_messages(repo_root, task)
    if not ok:
        tui.error(str(messages))
        return
    if tui._HAS_RICH:
        with tui.spinner("Asking model..."):
            ok2, raw = router.chat(messages, require_json=True)
    else:
        tui.info("Asking model...")
        ok2, raw = router.chat(messages, require_json=True)
    if not ok2:
        tui.error(f"Router: {raw}")
        return
    ok3, plan = planner.validate_plan(raw, repo_root)
    if not ok3:
        tui.error(f"Invalid plan: {plan}")
        tui.info("Raw response (first 500 chars):")
        print(raw[:500])
        return
    if not _print_plan_and_confirm(plan, protect_self):
        return
    # Auto task branch disabled.
    # Create a branch yourself (e.g. git checkout -b docs/...) before running a task.
    _apply_and_log(repo_root, plan, task)


def repair_flow(repo_root: Path) -> None:
    err = tui.ask("Error message (single line)")
    if not err:
        return
    task = f"Fix this error with a minimal change:\n\n{err}"
    ok, messages = context.build_messages(repo_root, task)
    if not ok:
        tui.error(str(messages))
        return
    tui.info("Asking model for a fix...")
    ok2, raw = router.chat(messages, require_json=True)
    if not ok2:
        tui.error(f"Router: {raw}")
        return
    ok3, plan = planner.validate_plan(raw, repo_root)
    if not ok3:
        tui.error(f"Invalid plan: {plan}")
        return
    if not _print_plan_and_confirm(plan, protect_self=False):
        return
    _apply_and_log(repo_root, plan, f"Repair: {err[:60]}")


def models_menu() -> None:
    snap = router.status_snapshot()
    tui.show_providers(snap, _models_map())
    choice = tui.ask("Ping test which provider? (name / blank to skip)", "")
    if choice and providers.get(choice):
        tui.info(f"Pinging {choice}...")
        ok, out = router._call_one(choice, [{"role": "user", "content": "Reply: PING_OK"}], 0.0)
        tui.ok(out.strip()[:120]) if ok else tui.error(out[:200])


def git_menu(repo_root: Path) -> None:
    c = tui.ask("Git: 1 status, 2 diff stat, 3 recent, 4 commit, 5 push, 6 back", "6")
    if c == "1":
        info = git_manager.status(repo_root)
        tui.info(f"Branch: {info['branch']}  Dirty: {info['dirty']}")
        print(info["status"] or "(clean)")
    elif c == "2":
        ok, out = command_runner.run_safe(repo_root, ["git", "diff", "--stat"])
        print(out if ok else out)
    elif c == "3":
        ok, out = command_runner.run_safe(repo_root, ["git", "log", "-5", "--oneline"])
        print(out)
    elif c == "4":
        msg = tui.ask("Commit message")
        if msg:
            ok, out = git_manager.commit_all(repo_root, msg)
            tui.ok("Committed.") if ok else tui.error(out)
    elif c == "5":
        if tui.confirm("Push current branch?"):
            ok, out = git_manager.push_current(repo_root)
            tui.ok("Pushed.") if ok else tui.error(out)


def run() -> None:
    issues = config.validate_config()
    if issues:
        tui.error("Config issues:")
        for i in issues:
            tui.error(" - " + i)
        return

    repo_root = choose_repo()
    if not repo_root:
        return

    show_header(repo_root)

    while True:
        tui.info("")
        tui.info("=== menu ===")
        tui.info("1. Scan repository")
        tui.info("2. New task (plan + apply)")
        tui.info("3. Repair from error")
        tui.info("4. Models")
        tui.info("5. Git menu")
        tui.info("6. Self-improve (edit this agent)")
        tui.info("7. Exit")
        choice = tui.ask("Choose", "7")

        if choice == "1":
            info = repo_scanner.scan(repo_root)
            tui.info(f"Files: {len(info['files'])}  Scripts: {list(info['package_scripts'].keys())}")
            tui.info(f"Branch: {info['git']['branch']}  Status: {info['git']['status'] or '(clean)'}")
        elif choice == "2":
            task_flow(repo_root)
        elif choice == "3":
            repair_flow(repo_root)
        elif choice == "4":
            models_menu()
        elif choice == "5":
            git_menu(repo_root)
        elif choice == "6":
            # Self-edit: target must be this agent repo
            agent_repo = Path(__file__).resolve().parent
            if repo_root.resolve() != agent_repo:
                tui.warn("Self-improve only works when target repo is this agent repo.")
                if tui.confirm("Switch target to the agent repo now?", default=True):
                    repo_root = agent_repo
                    show_header(repo_root)
                else:
                    continue
            task_flow(repo_root, protect_self=True)
        elif choice == "7":
            tui.info("Bye.")
            return


if __name__ == "__main__":
    run()
