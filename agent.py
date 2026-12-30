"""
agent.py — interactive coding agent for termux-ai-builder.

Full cycle:
  1. Scan a repository (read-only)
  2. New task: ask Groq to plan, review, approve, apply (create/edit/delete)
  3. Append NOTES.md entry after every applied change
  4. Optional commit + push (with approval)
  5. Repair: paste an error message, get a minimal fix plan, apply

Every risky action requires explicit user approval.
Never runs raw model-generated shell strings.
Never touches .env or secret files.
"""

from pathlib import Path

import command_runner
import config
import file_manager
import git_manager
import groq_client
import notes_manager
import planner
import repo_scanner


def prompt(text: str, default: str = "") -> str:
    val = input(f"{text}{f' [{default}]' if default else ''}: ").strip()
    return val or default


def confirm(text: str) -> bool:
    return prompt(f"{text} (y/N)", "n").lower() in ("y", "yes")




def ensure_task_branch(repo_root: Path, label: str) -> bool:
    """Create a task branch before applying changes. Returns True if ok."""
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in label)[:30].strip("-")
    if not safe:
        safe = "task"
    branch = f"agent/{safe}"
    ok, out = git_manager.create_task_branch(repo_root, branch)
    if not ok:
        # If branch already exists, just try to switch to it
        ok2, out2 = git_manager.create_task_branch(repo_root, branch)
        if not ok2:
            print("Could not create/switch task branch:", out2)
            return False
    print(f"On task branch: {branch}")
    return True


def choose_repo() -> Path | None:
    """Ask for any Git project path. No hardcoded repo name."""
    p = prompt("Path to target repository (or . for current directory)", ".")
    path = Path(p).expanduser().resolve()
    if not path.is_dir():
        print("Not a directory:", path)
        return None
    if not (path / ".git").is_dir():
        print("Warning: this folder is not a git repository.")
    return path


def show_plan(plan: dict) -> None:
    """Print a readable preview of the plan."""
    print("\n--- PLAN ---")
    print("Summary:", plan.get("summary", "(no summary)"))
    print("Notes:", plan.get("notes_summary", "(none)"))
    print("\nOperations:")
    for i, op in enumerate(plan["operations"], 1):
        action = op["action"].upper()
        path = op["path"]
        if action == "WRITE":
            content = op.get("content", "")
            lines = content.count("\n") + 1
            size = len(content)
            print(f"  {i}. {action} {path} ({lines} lines, {size} bytes)")
        else:
            print(f"  {i}. {action} {path}")
    print()


def get_context_files(repo_root: Path, info: dict, task: str) -> dict[str, str]:
    """Pick a small, relevant set of files to show Groq."""
    context: dict[str, str] = {}
    files = info.get("files", [])

    # 1) Files whose name appears in the task text
    for f in files:
        name = Path(f).name
        if name in task or f in task:
            context[f] = repo_scanner.read_safe_excerpt(repo_root, f)
            if len(context) >= 5:
                break

    # 2) Fall back to common top-level files
    for common in ("package.json", "README.md", "NOTES.md"):
        if common in files and common not in context:
            context[common] = repo_scanner.read_safe_excerpt(repo_root, common)

    return context


def task_flow(repo_root: Path) -> None:
    """Plan -> review -> apply -> notes -> optional commit/push."""
    task = prompt("Describe your task")
    if not task:
        print("Cancelled.")
        return

    info = repo_scanner.scan(repo_root)
    context = get_context_files(repo_root, info, task)

    print(f"Sending to Groq ({len(context)} context files)...")
    messages = planner.build_plan_prompt(task, info, context)
    ok, raw = groq_client.chat(messages)
    if not ok:
        print("Groq error:", raw)
        return

    ok2, plan = planner.validate_plan(raw, repo_root)
    if not ok2:
        print("Invalid plan:", plan)
        print("Raw response (first 500 chars):")
        print(raw[:500])
        return

    show_plan(plan)

    if not confirm("Apply this plan?"):
        print("Cancelled. Nothing changed.")
        return

    if not ensure_task_branch(repo_root, task[:30]):
        print("Aborted: could not switch to a task branch.")
        return

    ok3, result = file_manager.apply_plan(repo_root, plan)
    if not ok3:
        print("Apply failed:", result.get("error"))
        return

    print("\n--- APPLIED ---")
    print(result["report"])

    notes_manager.append_entry(
        repo_root,
        title=task[:60],
        goal=task,
        files_added=result["added"],
        files_modified=result["modified"],
        files_deleted=result["deleted"],
        notes=plan.get("notes_summary", ""),
    )
    print("NOTES.md updated.")

    if confirm("Commit changes?"):
        msg = prompt("Commit message", f"chore: {task[:60]}")
        ok4, out = git_manager.commit_all(repo_root, msg)
        if not ok4:
            print("Commit failed:", out)
            return
        print("Committed.")

        if confirm("Push to origin?"):
            ok5, out5 = git_manager.push_current(repo_root)
            print("Pushed." if ok5 else f"Push failed: {out5}")


def repair_flow(repo_root: Path) -> None:
    """Enter an error message (single line), get a minimal fix plan."""
    error_text = prompt("Error message (single line)")
    if not error_text:
        print("No error given.")
        return

    info = repo_scanner.scan(repo_root)
    context = get_context_files(repo_root, info, error_text)

    task = f"Fix this error with a minimal change:\n\n{error_text}"
    messages = planner.build_plan_prompt(task, info, context)

    print("Asking Groq for a fix...")
    ok, raw = groq_client.chat(messages)
    if not ok:
        print("Groq error:", raw)
        return

    ok2, plan = planner.validate_plan(raw, repo_root)
    if not ok2:
        print("Invalid plan:", plan)
        print("Raw:", raw[:500])
        return

    show_plan(plan)

    if not confirm("Apply this fix?"):
        print("Cancelled.")
        return

    if not ensure_task_branch(repo_root, "repair"):
        print("Aborted: could not switch to a task branch.")
        return

    ok3, result = file_manager.apply_plan(repo_root, plan)
    if not ok3:
        print("Apply failed:", result.get("error"))
        return

    print("\n--- APPLIED ---")
    print(result["report"])

    first_line = error_text.splitlines()[0][:60]
    notes_manager.append_entry(
        repo_root,
        title=f"Repair: {first_line}",
        goal="Fix error",
        files_added=result["added"],
        files_modified=result["modified"],
        files_deleted=result["deleted"],
        notes=plan.get("notes_summary", ""),
    )
    print("NOTES.md updated.")


def git_menu(repo_root: Path) -> None:
    print("\n--- GIT ---")
    print("1. Status")
    print("2. Diff stat")
    print("3. Recent commits")
    print("4. Commit all changes")
    print("5. Push current branch")
    print("6. Back")

    c = prompt("Choose", "6")
    if c == "1":
        info = git_manager.status(repo_root)
        print("Branch:", info["branch"])
        print("Dirty:", info["dirty"])
        print(info["status"] or "(clean)")
    elif c == "2":
        ok, out = command_runner.run_safe(repo_root, ["git", "diff", "--stat"])
        print(out if ok else f"Error: {out}")
    elif c == "3":
        ok, out = command_runner.run_safe(repo_root, ["git", "log", "-5", "--oneline"])
        print(out if ok else f"Error: {out}")
    elif c == "4":
        msg = prompt("Commit message")
        if not msg:
            print("Cancelled.")
            return
        ok, out = git_manager.commit_all(repo_root, msg)
        print("Committed." if ok else f"Failed: {out}")
    elif c == "5":
        if confirm("Push current branch to origin?"):
            ok, out = git_manager.push_current(repo_root)
            print("Pushed." if ok else f"Failed: {out}")


def menu() -> None:
    print("\n=== termux-ai-builder ===")
    print("1. Scan repository")
    print("2. New task (plan + apply)")
    print("3. Repair from error")
    print("4. Git menu")
    print("5. Exit")


def run() -> None:
    issues = config.validate_config()
    if issues:
        print("Config issues:")
        for i in issues:
            print(" -", i)
        return

    repo_root = choose_repo()
    if not repo_root:
        return

    print(f"Working on: {repo_root}")

    while True:
        menu()
        choice = prompt("Choose", "5")

        if choice == "1":
            info = repo_scanner.scan(repo_root)
            print("Files:", len(info["files"]))
            print("Scripts:", list(info["package_scripts"].keys()))
            print("Branch:", info["git"]["branch"])
            print("Status:", info["git"]["status"] or "(clean)")
        elif choice == "2":
            task_flow(repo_root)
        elif choice == "3":
            repair_flow(repo_root)
        elif choice == "4":
            git_menu(repo_root)
        elif choice == "5":
            print("Bye.")
            return


if __name__ == "__main__":
    run()
