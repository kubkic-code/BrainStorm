"""BrainStorm CLI — interaktivní rozhraní pro učení.

Příkazy:
    py run.py init              Inicializace Obsidian vaultu
    py run.py learn "cíl"       Spuštění nového učebního cyklu
    py run.py status            Přehled progressu a statistik
"""
from __future__ import annotations

import logging
import sys

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.tree import Tree

from src.config import APP_NAME, APP_VERSION, VAULT_PATH
from src.core.orchestrator import Orchestrator

# ── Setup ────────────────────────────────────────────────────────────

app = typer.Typer(
    name="brain",
    help=f"🧠 {APP_NAME} v{APP_VERSION} — Osobní AI mentor pro hluboké učení",
    add_completion=False,
    no_args_is_help=True,
)
console = Console()

# Logging — pouze WARNING+ do konzole (INFO+ do souboru v budoucnu)
logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stderr)],
)
logger = logging.getLogger("brainstorm")


# ── Helpers ──────────────────────────────────────────────────────────

def _print_header(subtitle: str) -> None:
    """Vytiskne stylizovanou hlavičku."""
    console.print()
    console.print(Panel.fit(
        f"[bold cyan]🧠 {APP_NAME}[/bold cyan] [dim]v{APP_VERSION}[/dim]\n"
        f"[white]{subtitle}[/white]",
        border_style="cyan",
        padding=(0, 2),
    ))
    console.print()


def _print_ai_response(response: str) -> None:
    """Zobrazí odpověď AI agenta ve stylizovaném panelu."""
    console.print(Panel(
        Markdown(response),
        title="[bold magenta]🤖 Plánovač[/bold magenta]",
        border_style="magenta",
        padding=(1, 2),
    ))


# ── Příkazy ──────────────────────────────────────────────────────────

@app.command()
def init() -> None:
    """🏗️  Inicializace vault struktury a systémových souborů."""
    _print_header("Inicializace vaultu")

    orchestrator = Orchestrator()

    with console.status("[cyan]Vytvářím strukturu vaultu...[/cyan]"):
        created = orchestrator.init_vault()

    if created:
        tree = Tree("📁 [bold]Vytvořené položky[/bold]")
        for path in sorted(created):
            try:
                relative = path.relative_to(VAULT_PATH.parent)
            except ValueError:
                relative = path
            icon = "📂" if path.is_dir() else "📄"
            tree.add(f"{icon} {relative}")
        console.print(tree)
    else:
        console.print(
            "[yellow]ℹ️  Vault již existuje — nic nebylo vytvořeno.[/yellow]"
        )

    console.print()
    console.print("[green]✅ Vault je připraven![/green]")
    console.print(
        f"[dim]📂 Otevři v Obsidianu: [bold]{VAULT_PATH.resolve()}[/bold][/dim]"
    )
    console.print(
        "[dim]💡 Doporučené pluginy: Dataview, Templater[/dim]"
    )
    console.print()


@app.command()
def learn(
    goal: str = typer.Argument(
        ...,
        help='Tvůj učební cíl v uvozovkách, např. "Chci znát základy filozofie"',
    ),
) -> None:
    """📚 Spuštění nového učebního cyklu s AI Plánovačem."""
    _print_header("Nový učební cyklus")

    console.print(f'[bold]🎯 Cíl:[/bold] [italic]"{goal}"[/italic]')
    console.print()

    orchestrator = Orchestrator()

    # Kontrola inicializace vaultu
    system_status = orchestrator.get_status()
    if not system_status.get("initialized"):
        console.print("[red]❌ Vault není inicializován![/red]")
        console.print("[dim]Spusť nejdřív:[/dim] [bold]py run.py init[/bold]")
        raise typer.Exit(1)

    # ── Fáze 1: Klarifikace ──────────────────────────────────────────
    console.print("[cyan]📋 Plánovač analyzuje tvůj cíl...[/cyan]")
    console.print()

    try:
        _planner, first_response = orchestrator.start_learning(goal)
    except ValueError as e:
        console.print(f"[red]❌ Konfigurace: {e}[/red]")
        raise typer.Exit(1)
    except Exception as e:
        console.print(f"[red]❌ Chyba API: {e}[/red]")
        logger.exception("Selhala komunikace s Gemini API")
        raise typer.Exit(1)

    _print_ai_response(first_response)

    # Konverzační smyčka
    console.print()
    console.print(
        "[dim]💡 Odpovídej na otázky plánovače.\n"
        "   Až budeš spokojený, napiš cokoliv souhlasného\n"
        "   (např. [bold]'hotovo'[/bold], [bold]'schvaluji'[/bold], "
        "[bold]'vygeneruj'[/bold], ...).\n"
        "   Napiš [bold]'konec'[/bold] pro ukončení.[/dim]"
    )

    while True:
        console.print()
        try:
            user_input = console.input("[bold green]📝 Ty → [/bold green]")
        except (KeyboardInterrupt, EOFError):
            console.print("\n[yellow]👋 Ukončuji session.[/yellow]")
            raise typer.Exit(0)

        stripped = user_input.strip()
        if not stripped:
            continue

        # Ukončovací příkazy
        if stripped.lower() in ("quit", "exit", "konec", "q"):
            console.print("[yellow]👋 Session ukončena.[/yellow]")
            raise typer.Exit(0)

        # ── Detekce schválení (AI-powered) ───────────────────────────
        with console.status("[cyan]Analyzuji odpověď...[/cyan]"):
            is_approval = _planner.detect_approval(stripped)

        if is_approval:
            console.print()
            console.print(
                "[bold green]✅ Plán schválen![/bold green] "
                "[cyan]Přecházím na generování roadmapy...[/cyan]"
            )
            break

        # Pokračování konverzace (uživatel ještě nedal souhlas)
        with console.status("[cyan]Plánovač přemýšlí...[/cyan]"):
            try:
                response = orchestrator.continue_conversation(stripped)
            except Exception as e:
                console.print(f"[red]❌ Chyba: {e}[/red]")
                logger.exception("Selhala konverzace s Plánovačem")
                continue

        console.print()
        _print_ai_response(response)

    # ── Fáze 2: Generování roadmapy ──────────────────────────────────
    console.print()

    with console.status(
        "[cyan]🔮 Plánovač generuje strukturovanou roadmapu...[/cyan]",
        spinner="dots",
    ):
        try:
            roadmap = orchestrator.generate_and_save_roadmap()
        except Exception as e:
            console.print(f"[red]❌ Generování selhalo: {e}[/red]")
            logger.exception("Selhalo generování roadmapy")
            raise typer.Exit(1)

    # Zobrazení výsledku
    topic: str = roadmap.get("topic", "?")
    steps: list[dict] = roadmap.get("steps", [])
    weeks: int = roadmap.get("estimated_weeks", 0)

    tree = Tree(f"📁 [bold]{topic}[/bold]")
    tree.add("📄 _roadmap.md")
    for step in steps:
        order: int = step.get("order", 0)
        title: str = step.get("title", "?")
        slug: str = step.get("slug", "unknown")
        step_node = tree.add(f"📂 {order:02d}_{slug}/ — [italic]{title}[/italic]")
        step_node.add("📄 metabox.md")
        step_node.add("📄 tasks.md")
        step_node.add("📂 notes/")

    console.print(Panel(
        tree,
        title="[bold green]✅ Roadmapa vytvořena![/bold green]",
        subtitle=f"[dim]{len(steps)} kroků • ~{weeks} týdnů[/dim]",
        border_style="green",
        padding=(1, 2),
    ))

    # Zobraz cestu k roadmapě
    from src.vault.file_manager import FileManager
    topic_slug = FileManager.sanitize_filename(topic)

    console.print()
    console.print(
        f"[bold]📂 Cesta:[/bold] vault/01_Roadmaps/{topic_slug}/"
    )
    console.print(
        "[dim]💡 Otevři Obsidian a podívej se na svou novou roadmapu![/dim]"
    )
    console.print()


@app.command()
def status() -> None:
    """📊 Zobrazení aktuálního stavu a progressu."""
    _print_header("Status systému")

    orchestrator = Orchestrator()
    state = orchestrator.get_status()

    if not state.get("initialized"):
        console.print("[yellow]⚠️  Vault není inicializován.[/yellow]")
        console.print("[dim]Spusť: [bold]py run.py init[/bold][/dim]")
        console.print()
        return

    if state.get("error"):
        console.print(f"[red]⚠️  {state['error']}[/red]")
        console.print()
        return

    # Aktivní roadmapy
    roadmaps: list[dict] = state.get("active_roadmaps", [])

    if roadmaps:
        console.print("[bold]🗺️  Aktivní roadmapy:[/bold]")
        console.print()
        for rm in roadmaps:
            rm_topic: str = rm.get("topic", "?")
            rm_status: str = rm.get("status", "?")
            current: int = rm.get("current_step", 0)
            total: int = rm.get("total_steps", 0)

            # Barva podle stavu
            status_color = {
                "completed": "green",
                "in-progress": "yellow",
                "archived": "dim",
            }.get(rm_status, "white")

            # Progress bar (textový)
            if total > 0:
                filled = int((current - 1) / total * 10)
                bar = "█" * filled + "░" * (10 - filled)
                progress_text = f"[{bar}] {current - 1}/{total}"
            else:
                progress_text = "0/0"

            console.print(
                f"  📚 [bold]{rm_topic}[/bold]  "
                f"[{status_color}]{rm_status}[/{status_color}]  "
                f"{progress_text}"
            )
    else:
        console.print(
            "[dim]Žádné aktivní roadmapy.\n"
            "Spusť: [bold]py run.py learn \"tvůj cíl\"[/bold][/dim]"
        )

    # Statistiky
    stats: dict = state.get("stats", {})
    console.print()
    console.print("[bold]📊 Statistiky:[/bold]")
    console.print(f"  📝 Učební sessions: {stats.get('total_sessions', 0)}")
    console.print(
        f"  ⏱️  Čas studia: {stats.get('total_study_time_minutes', 0)} min"
    )
    console.print(f"  ✅ Kvízy splněné: {stats.get('quizzes_passed', 0)}")
    console.print(f"  🧠 Knowledge notes: {stats.get('knowledge_notes', 0)}")
    console.print()


# ── Entry point ──────────────────────────────────────────────────────

if __name__ == "__main__":
    app()
