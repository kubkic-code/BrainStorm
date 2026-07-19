"""BrainStorm CLI — interaktivní rozhraní pro učení.

Příkazy:
    py run.py init              Inicializace Obsidian vaultu
    py run.py learn "cíl"       Spuštění nového učebního cyklu
    py run.py quiz              Interaktivní kvíz s automatickým odškrtáváním
    py run.py status            Přehled progressu a statistik
"""
from __future__ import annotations

import logging
import sys
from typing import Any

import questionary
import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table
from rich.tree import Tree

from src.config import APP_NAME, APP_VERSION, QUIZ_PASS_THRESHOLD, VAULT_PATH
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


def _extract_user_context(
    answers: list[dict[str, Any]],
) -> dict[str, Any]:
    """Extrahuje klíčové uživatelské preference z odpovědí.

    Args:
        answers: Seznam odpovědí [{question_id, question_text, answer}].

    Returns:
        Slovník s knowledge_level, learning_style, depth.
    """
    context: dict[str, Any] = {
        "knowledge_level": "neuvedeno",
        "learning_style": "neuvedeno",
        "depth": "neuvedeno",
    }
    for ans in answers:
        qid: str = ans.get("question_id", "")
        answer: str = ans.get("answer", "")
        if qid == "knowledge_level":
            context["knowledge_level"] = answer
        elif qid == "learning_style":
            context["learning_style"] = answer
        elif qid == "depth":
            context["depth"] = answer
    return context


# ── Questionary helpers ──────────────────────────────────────────────

_SKIP_CHOICE: str = "⏭️  Přeskočit"
_OTHER_CHOICE: str = "✏️  Jiné (vlastní odpověď)"
_NOTE_CHOICE: str = "📝 Přidat poznámku"


def _ask_question(question: dict[str, Any]) -> dict[str, Any]:
    """Zobrazí jednu interaktivní otázku a vrátí odpověď.

    Args:
        question: Slovník s otázkou (id, text, type, choices, is_required).

    Returns:
        Slovník {question_id, question_text, answer}.
    """
    q_id: str = question.get("id", "unknown")
    q_text: str = question.get("text", "")
    q_type: str = question.get("type", "text")
    q_choices: list[str] = question.get("choices", [])
    is_required: bool = question.get("is_required", True)

    answer: str = ""

    if q_type == "select" and q_choices:
        # Přidání speciálních možností
        extended_choices = list(q_choices)
        extended_choices.append(_OTHER_CHOICE)
        if not is_required:
            extended_choices.append(_SKIP_CHOICE)

        raw = questionary.select(
            q_text,
            choices=extended_choices,
            instruction="(šipky ↑↓ pro výběr, Enter pro potvrzení)",
        ).ask()

        if raw is None:
            answer = "přeskočeno"
        elif raw == _SKIP_CHOICE:
            answer = "přeskočeno"
        elif raw == _OTHER_CHOICE:
            custom = questionary.text(
                "  Tvoje odpověď:",
            ).ask()
            answer = custom if custom else "přeskočeno"
        else:
            answer = raw

    elif q_type == "multiselect" and q_choices:
        extended_choices = list(q_choices)

        raw_list = questionary.checkbox(
            q_text,
            choices=extended_choices,
            instruction="(mezerník pro výběr, Enter pro potvrzení)",
        ).ask()

        if raw_list is None or len(raw_list) == 0:
            if is_required:
                answer = q_choices[0] if q_choices else "neuvedeno"
            else:
                answer = "přeskočeno"
        else:
            answer = ", ".join(raw_list)

    else:
        # Textový vstup
        raw = questionary.text(
            q_text,
            instruction="(Enter pro potvrzení, prázdné pro přeskočení)"
            if not is_required
            else None,
        ).ask()
        answer = raw if raw else ("přeskočeno" if not is_required else "neuvedeno")

    # Nabídka přidání poznámky
    add_note = questionary.confirm(
        f"  {_NOTE_CHOICE} k této odpovědi?",
        default=False,
    ).ask()
    if add_note:
        note = questionary.text("  📝 Tvoje poznámka:").ask()
        if note:
            answer += f" (Poznámka: {note})"

    return {
        "question_id": q_id,
        "question_text": q_text,
        "answer": answer,
    }


def _should_show_question(
    question: dict[str, Any],
    answers: list[dict[str, Any]],
) -> bool:
    """Rozhodne, zda se má podmíněná otázka zobrazit.

    Args:
        question: Otázka s potenciálním depends_on polem.
        answers: Dosavadní odpovědi.

    Returns:
        True pokud se otázka má zobrazit.
    """
    depends_on = question.get("depends_on")
    if depends_on is None:
        return True

    dep_id: str = depends_on.get("question_id", "")
    dep_value: str = depends_on.get("answer_contains", "")

    for ans in answers:
        if ans.get("question_id") == dep_id:
            return dep_value.lower() in ans.get("answer", "").lower()

    return True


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

    # ── Fáze 1: Generování otázek ────────────────────────────────────
    console.print("[cyan]📋 Generuji otázky pro upřesnění tvého cíle...[/cyan]")
    console.print()

    try:
        with console.status("[cyan]🤖 Plánovač připravuje otázky...[/cyan]"):
            questions = orchestrator.get_questions(goal)
    except ValueError as e:
        console.print(f"[red]❌ Konfigurace: {e}[/red]")
        raise typer.Exit(1)
    except Exception as e:
        console.print(f"[red]❌ Chyba API: {e}[/red]")
        logger.exception("Selhala komunikace s Gemini API")
        raise typer.Exit(1)

    if not questions:
        console.print("[red]❌ Nepodařilo se vygenerovat otázky.[/red]")
        raise typer.Exit(1)

    console.print(
        f"[green]✅ Vygenerováno {len(questions)} otázek.[/green]"
    )
    console.print()
    console.print(
        "[dim]💡 Odpovídej na otázky šipkami, mezerníkem a Enterem.[/dim]"
    )
    console.print()

    # ── Fáze 2: Interaktivní dotazování ──────────────────────────────
    answers: list[dict[str, Any]] = []

    for question in questions:
        # Kontrola podmíněných otázek
        if not _should_show_question(question, answers):
            continue

        try:
            answer = _ask_question(question)
            answers.append(answer)
            console.print()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[yellow]👋 Ukončuji session.[/yellow]")
            raise typer.Exit(0)

    # ── Shrnutí odpovědí ─────────────────────────────────────────────
    console.print()
    table = Table(
        title="📊 Shrnutí tvých odpovědí",
        show_lines=True,
        border_style="cyan",
    )
    table.add_column("Otázka", style="bold", max_width=40)
    table.add_column("Odpověď", style="green", max_width=40)

    for ans in answers:
        table.add_row(
            ans.get("question_text", "?"),
            ans.get("answer", "—"),
        )
    console.print(table)
    console.print()

    # Potvrzení uživatelem
    confirmed = questionary.confirm(
        "Souhlasíš s těmito odpověďmi? Chceš vygenerovat roadmapu?",
        default=True,
    ).ask()

    if not confirmed:
        console.print("[yellow]👋 Session ukončena.[/yellow]")
        raise typer.Exit(0)

    # ── Fáze 3: Generování roadmapy ──────────────────────────────────
    console.print()

    with console.status(
        "[cyan]🗺️  Generuji strukturu roadmapy...[/cyan]",
        spinner="dots",
    ):
        try:
            roadmap = orchestrator.generate_roadmap_structure(goal, answers)
        except Exception as e:
            console.print(f"[red]❌ Generování roadmapy selhalo: {e}[/red]")
            logger.exception("Selhalo generování roadmapy")
            raise typer.Exit(1)

    topic: str = roadmap.get("topic", "?")
    steps: list[dict[str, Any]] = roadmap.get("steps", [])
    weeks: int = roadmap.get("estimated_weeks", 0)
    total_tasks = sum(len(s.get("tasks", [])) for s in steps)

    console.print(
        f"[green]✅ Roadmapa '{topic}' — {len(steps)} kroků, "
        f"{total_tasks} úkolů, ~{weeks} týdnů[/green]"
    )
    console.print()

    # ── Fáze 4: Generování detailů k úkolům ──────────────────────────
    user_context = _extract_user_context(answers)
    subtask_details = {}

    console.print()
    console.print("[cyan]🔮 Nyní generuji podrobný obsah pro každý úkol...[/cyan]")
    console.print()

    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeRemainingColumn

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        "[progress.percentage]{task.percentage:>3.0f}%",
        TimeRemainingColumn(),
        console=console,
    ) as progress:
        task_id = progress.add_task("Generuji obsah...", total=total_tasks)

        def update_progress(current: int, total: int, desc: str) -> None:
            progress.update(task_id, advance=1, description=f"Generuji: {desc}")

        try:
            subtask_details = orchestrator.enrich_with_details(
                roadmap=roadmap,
                user_context=user_context,
                on_progress=update_progress,
            )
        except Exception as e:
            console.print(f"[red]❌ Generování detailů selhalo: {e}[/red]")
            logger.exception("Selhalo generování detailů")
            raise typer.Exit(1)

    console.print("[green]✅ Všechny detaily byly vygenerovány.[/green]")
    console.print()

    # ── Fáze 5: Uložení struktury a obsahu do Obsidianu ──────────────
    with console.status("[cyan]💾 Ukládám vše do Obsidian vaultu...[/cyan]"):
        try:
            created_files = orchestrator.save_roadmap(
                roadmap=roadmap,
                subtask_details=subtask_details
            )
        except Exception as e:
            console.print(f"[red]❌ Ukládání selhalo: {e}[/red]")
            logger.exception("Selhalo ukládání roadmapy")
            raise typer.Exit(1)

    # ── Zobrazení výsledku ───────────────────────────────────────────
    tree = Tree(f"📁 [bold]{topic}[/bold]")
    tree.add("📄 _roadmap.md")
    for step in steps:
        s_order: int = step.get("order", 0)
        s_title: str = step.get("title", "?")
        s_slug: str = step.get("slug", "unknown")
        step_node = tree.add(
            f"📂 {s_order:02d}_{s_slug}/ — [italic]{s_title}[/italic]"
        )
        step_node.add("📄 metabox.md")
        step_node.add("📄 tasks.md")
        for t_idx, t in enumerate(step.get("tasks", []), start=1):
            t_slug: str = t.get("slug", f"task_{t_idx}")
            t_title: str = t.get("title", "?")
            step_node.add(
                f"📄 {t_idx:02d}_{t_slug}.md — [dim]{t_title}[/dim]"
            )
        step_node.add("📂 notes/")

    console.print(Panel(
        tree,
        title="[bold green]✅ Roadmapa úspěšně připravena![/bold green]",
        subtitle=(
            f"[dim]{len(steps)} kroků • {total_tasks} úkolů "
            f"• {len(created_files)} souborů • ~{weeks} týdnů[/dim]"
        ),
        border_style="green",
        padding=(1, 2),
    ))

    from src.vault.file_manager import FileManager
    topic_slug = FileManager.sanitize_filename(topic)

    console.print()
    console.print(
        f"[bold]📂 Cesta:[/bold] vault/01_Roadmaps/{topic_slug}/"
    )
    console.print(
        "[dim]💡 Otevři Obsidian a můžeš se rovnou začít učit z detailů![/dim]"
    )
    console.print(
        "[dim]📝 Až dokončíš první úkol a budeš chtít kvíz, spusť: "
        "[bold]py run.py quiz[/bold][/dim]"
    )
    console.print()


@app.command()
def quiz() -> None:
    """🎮 Interaktivní kvíz s automatickým odškrtáváním tasků."""
    _print_header("Kvíz — ověření znalostí")

    orchestrator = Orchestrator()

    # Kontrola inicializace vaultu
    system_status = orchestrator.get_status()
    if not system_status.get("initialized"):
        console.print("[red]❌ Vault není inicializován![/red]")
        console.print("[dim]Spusť nejdřív:[/dim] [bold]py run.py init[/bold]")
        raise typer.Exit(1)

    # ── Najít pending kvízy ──────────────────────────────────────────
    with console.status("[cyan]🔍 Hledám nesplněné kvízy...[/cyan]"):
        pending = orchestrator.get_pending_quizzes()

    if not pending:
        console.print("[green]🎉 Žádné nesplněné kvízy! Všechno máš hotovo.[/green]")
        console.print()
        return

    console.print(
        f"[bold]📋 Nalezeno {len(pending)} nesplněných úkolů:[/bold]"
    )
    console.print()

    # Připravit volby pro questionary
    quiz_choices: list[str] = []
    for p in pending:
        label = (
            f"[{p.get('roadmap_dir', '?')}] "
            f"Krok {p.get('step', '?')}: {p.get('task_title', '?')}"
        )
        quiz_choices.append(label)

    selected_label = questionary.select(
        "Který kvíz chceš splnit?",
        choices=quiz_choices,
        instruction="(šipky ↑↓ pro výběr, Enter pro potvrzení)",
    ).ask()

    if selected_label is None:
        console.print("[yellow]👋 Ukončuji.[/yellow]")
        raise typer.Exit(0)

    selected_idx = quiz_choices.index(selected_label)
    selected = pending[selected_idx]
    subtask_path = selected["path"]
    task_title: str = selected.get("task_title", "?")

    # ── Načíst kvíz data ─────────────────────────────────────────────
    quiz_data = orchestrator.load_quiz(subtask_path)

    if not quiz_data:
        console.print(
            "[red]❌ Kvíz data nenalezena pro tento úkol.[/red]"
        )
        raise typer.Exit(1)

    quick_questions: list[dict[str, Any]] = quiz_data.get(
        "quick_questions", []
    )
    open_question: dict[str, str] = quiz_data.get("open_question", {})

    if not quick_questions:
        console.print(
            "[yellow]⚠️  Tento úkol nemá žádné kvízové otázky.[/yellow]"
        )
        raise typer.Exit(1)

    # ── Spuštění kvízu ───────────────────────────────────────────────
    console.print()
    console.print(Panel.fit(
        f"[bold magenta]🎮 Kvíz: {task_title}[/bold magenta]",
        border_style="magenta",
        padding=(0, 2),
    ))
    console.print()

    # Rychlé otázky
    score: int = 0
    total_quick = len(quick_questions)
    letters = ["a", "b", "c", "d", "e", "f"]

    for qi, qq in enumerate(quick_questions, start=1):
        q_text: str = qq.get("question", "")
        q_choices: list[str] = qq.get("choices", [])
        correct_idx: int = qq.get("correct_index", 0)

        if not q_choices:
            continue

        # Formátovat volby s písmeny
        formatted_choices = [
            f"{letters[ci]}) {choice}"
            for ci, choice in enumerate(q_choices)
        ]

        console.print(f"[bold]Otázka {qi}/{total_quick}[/bold]")
        raw_answer = questionary.select(
            q_text,
            choices=formatted_choices,
        ).ask()

        if raw_answer is None:
            console.print("[yellow]👋 Kvíz přerušen.[/yellow]")
            raise typer.Exit(0)

        # Zjistit vybraný index
        selected_letter = raw_answer.split(")")[0].strip()
        selected_choice_idx = letters.index(selected_letter)

        if selected_choice_idx == correct_idx:
            score += 1
            console.print("[green]  ✅ Správně![/green]")
        else:
            correct_text = q_choices[correct_idx] if correct_idx < len(q_choices) else "?"
            explanation: str = qq.get("explanation", "")
            console.print(
                f"[red]  ❌ Špatně.[/red] "
                f"Správná odpověď: [bold]{letters[correct_idx]}) {correct_text}[/bold]"
            )
            if explanation:
                console.print(f"  [dim]{explanation}[/dim]")
        console.print()

    # Výsledek rychlých otázek
    console.print(
        f"[bold]⚡ Rychlé otázky: {score}/{total_quick}[/bold] "
        f"(minimum: {QUIZ_PASS_THRESHOLD}/{total_quick})"
    )
    quick_passed = score >= QUIZ_PASS_THRESHOLD
    if quick_passed:
        console.print("[green]  ✅ Rychlé otázky splněny![/green]")
    else:
        console.print("[red]  ❌ Nedostatečné skóre.[/red]")
    console.print()

    # Otevřená otázka
    open_passed = False
    if open_question and open_question.get("question"):
        oq_text: str = open_question["question"]
        oq_answer: str = open_question.get("model_answer", "")

        console.print("[bold]🧠 Otevřená otázka (Vysvětli to, jako by mi bylo 10 let):[/bold]")
        console.print()

        user_answer = questionary.text(
            oq_text,
            instruction="(napiš svou odpověď a stiskni Enter)",
        ).ask()

        if user_answer is None:
            console.print("[yellow]👋 Kvíz přerušen.[/yellow]")
            raise typer.Exit(0)

        console.print()
        console.print("[bold]📋 Vzorová odpověď:[/bold]")
        console.print(Panel(
            oq_answer,
            border_style="dim",
            padding=(1, 2),
        ))
        console.print()

        self_eval = questionary.confirm(
            "Odpověděl/a jsi správně? (porovnej se vzorovou odpovědí)",
            default=True,
        ).ask()

        open_passed = bool(self_eval)
        if open_passed:
            console.print("[green]  ✅ Otevřená otázka splněna![/green]")
        else:
            console.print("[red]  ❌ Otevřená otázka nesplněna.[/red]")
        console.print()
    else:
        open_passed = True  # Pokud není otevřená otázka, automaticky OK

    # ── Celkový výsledek ─────────────────────────────────────────────
    quiz_passed = quick_passed and open_passed

    if quiz_passed:
        console.print(Panel.fit(
            f"[bold green]🎉 KVÍZ SPLNĚN![/bold green]\n"
            f"[green]Úkol '{task_title}' byl automaticky odškrtnut.[/green]",
            border_style="green",
            padding=(1, 2),
        ))

        # Automatické odškrtnutí
        try:
            orchestrator.complete_quiz(subtask_path)
            console.print(
                "[dim]✅ tasks.md aktualizován • "
                "frontmatter aktualizován • "
                "progress v roadmapě aktualizován[/dim]"
            )
        except Exception as e:
            console.print(f"[red]⚠️  Chyba při odškrtávání: {e}[/red]")
            logger.exception("Selhalo odškrtnutí po kvízu")
    else:
        console.print(Panel.fit(
            "[bold red]❌ KVÍZ NESPLNĚN[/bold red]\n"
            "[red]Vrať se k materiálům a zkus to znovu.[/red]\n"
            f"[dim]Spusť [bold]py run.py quiz[/bold] kdykoli pro opakování.[/dim]",
            border_style="red",
            padding=(1, 2),
        ))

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
    roadmaps: list[dict[str, Any]] = state.get("active_roadmaps", [])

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
            'Spusť: [bold]py run.py learn "tvůj cíl"[/bold][/dim]'
        )

    # Pending kvízy
    pending = orchestrator.get_pending_quizzes()
    if pending:
        console.print()
        console.print(
            f"[bold]🎮 Nesplněné kvízy: {len(pending)}[/bold]"
        )
        console.print(
            "[dim]Spusť: [bold]py run.py quiz[/bold][/dim]"
        )

    # Statistiky
    stats: dict[str, Any] = state.get("stats", {})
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
