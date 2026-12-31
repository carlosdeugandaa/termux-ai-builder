"""
tui.py — presentation layer for the agent.

Uses `rich` if available; otherwise falls back to plain print/input.
Every function here is display-only; no safety logic lives in this file.
"""

from typing import Iterable

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.prompt import Prompt, Confirm
    from rich import box
    _HAS_RICH = True
    console = Console()
except Exception:
    _HAS_RICH = False
    console = None


# ── Basic output ─────────────────────────────────────────────
def info(msg: str) -> None:
    if _HAS_RICH:
        console.print(f"[cyan]{msg}[/cyan]")
    else:
        print(msg)


def ok(msg: str) -> None:
    if _HAS_RICH:
        console.print(f"[green]{msg}[/green]")
    else:
        print(msg)


def warn(msg: str) -> None:
    if _HAS_RICH:
        console.print(f"[yellow]{msg}[/yellow]")
    else:
        print(msg)


def error(msg: str) -> None:
    if _HAS_RICH:
        console.print(f"[red]{msg}[/red]")
    else:
        print(msg)


# ── Header / status ──────────────────────────────────────────
def header(repo_root: str, active_provider: str, active_model: str, providers_status: dict, used_tokens: int, budget_tokens: int, branch: str = "") -> None:
    """Top status panel shown once at start and after key actions."""
    if _HAS_RICH:
        table = Table.grid(padding=(0, 2))
        table.add_row("Repo:", repo_root)
        if branch:
            table.add_row("Branch:", branch)
        table.add_row("Active:", f"{active_provider} · {active_model}")
        table.add_row("Context:", f"{used_tokens} / {budget_tokens} tokens")
        prov_lines = []
        for name, st in providers_status.items():
            if not st.get("configured"):
                prov_lines.append(f"[dim]{name}: no key[/dim]")
            elif st.get("disabled"):
                prov_lines.append(f"[red]{name}: disabled[/red]")
            elif st.get("cooldown_remaining", 0) > 0:
                prov_lines.append(f"[yellow]{name}: cooldown {st['cooldown_remaining']}s[/yellow]")
            elif st.get("last_ok"):
                prov_lines.append(f"[green]{name}: last ok[/green]")
            else:
                prov_lines.append(f"[white]{name}: ready[/white]")
        table.add_row("Providers:", "  ".join(prov_lines))
        console.print(Panel(table, title="termux-ai-builder", border_style="blue"))
    else:
        print("=== termux-ai-builder ===")
        print("Repo:", repo_root)
        if branch:
            print("Branch:", branch)
        print("Active:", active_provider, "·", active_model)
        print("Context:", used_tokens, "/", budget_tokens, "tokens")
        for name, st in providers_status.items():
            state = "no key" if not st.get("configured") else (
                "disabled" if st.get("disabled") else (
                    f"cooldown {st['cooldown_remaining']}s" if st.get("cooldown_remaining", 0) > 0 else (
                        "last ok" if st.get("last_ok") else "ready"
                    )
                )
            )
            print(f"  - {name}: {state}")


# ── Prompts ──────────────────────────────────────────────────
def ask(text: str, default: str = "") -> str:
    if _HAS_RICH:
        return Prompt.ask(text, default=default).strip()
    val = input(f"{text}{f' [{default}]' if default else ''}: ").strip()
    return val or default


def confirm(text: str, default: bool = False) -> bool:
    """
    Plain input() only. Empty Enter never triggers an action.
    Requires explicit 'y' or 'yes' to return True.
    """
    try:
        ans = input(f"{text} (y/N) ").strip().lower()
    except EOFError:
        return False
    if not ans:
        return False
    return ans in ("y", "yes")


# ── Plan preview ─────────────────────────────────────────────
def show_plan(plan: dict) -> None:
    if _HAS_RICH:
        console.print(Panel(plan.get("summary", "(no summary)"), title="PLAN SUMMARY", border_style="gold1"))
        if plan.get("notes_summary"):
            console.print(f"[dim]Notes:[/dim] {plan['notes_summary']}")
        table = Table(title="Operations", box=box.SIMPLE, show_lines=False)
        table.add_column("#", justify="right")
        table.add_column("Action")
        table.add_column("Path")
        table.add_column("Detail")
        for i, op in enumerate(plan["operations"], 1):
            action = op["action"].upper()
            path = op["path"]
            if action == "WRITE":
                content = op.get("content", "")
                lines = content.count("\n") + 1
                size = len(content)
                detail = f"{lines} lines, {size} bytes"
                table.add_row(str(i), f"[green]{action}[/green]", path, detail)
            else:
                table.add_row(str(i), f"[red]{action}[/red]", path, "")
        console.print(table)
    else:
        print("\n--- PLAN ---")
        print("Summary:", plan.get("summary", "(no summary)"))
        print("Notes:", plan.get("notes_summary", "(none)"))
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


# ── Provider table ───────────────────────────────────────────
def show_providers(status: dict, models: dict[str, str]) -> None:
    if _HAS_RICH:
        table = Table(title="Providers", box=box.SIMPLE_HEAVY)
        table.add_column("Name")
        table.add_column("Status")
        table.add_column("Model")
        for name, st in status.items():
            if not st.get("configured"):
                status_txt = "[dim]no key[/dim]"
            elif st.get("disabled"):
                status_txt = "[red]disabled[/red]"
            elif st.get("cooldown_remaining", 0) > 0:
                status_txt = f"[yellow]cooldown {st['cooldown_remaining']}s[/yellow]"
            else:
                status_txt = "[green]ready[/green]"
            table.add_row(name, status_txt, models.get(name, ""))
        console.print(table)
    else:
        print("\nProviders:")
        for name, st in status.items():
            state = "no key" if not st.get("configured") else (
                "disabled" if st.get("disabled") else (
                    f"cooldown {st['cooldown_remaining']}s" if st.get("cooldown_remaining", 0) > 0 else "ready"
                )
            )
            print(f"  - {name}: {state} | {models.get(name, '')}")


# ── Spinner (optional) ───────────────────────────────────────
def spinner(text: str):
    """Context manager-ish spinner. Use as: with tui.spinner('Calling...'): ..."""
    if _HAS_RICH:
        return console.status(text, spinner="dots")
    class _Null:
        def __enter__(self): print(text)
        def __exit__(self, *a): return False
    return _Null()
