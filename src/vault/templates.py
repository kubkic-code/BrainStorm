"""Markdown šablony pro generování Obsidian souborů.

Všechny šablony produkují Markdown s YAML frontmatter
kompatibilním s Dataview a Templater pluginy.

Šablony:
- roadmap()        — hlavní rozcestník s manuálem
- metabox()        — kontext kroku (co/proč/jak)
- tasks()          — přehled úkolů s odkazy na detaily
- subtask_detail() — detailní sub-task s kvízem, NLM, chaining
"""
from __future__ import annotations

from datetime import datetime
from typing import Any


class Templates:
    """Generátor Markdown šablon pro Obsidian vault."""

    # ── Helpers ────────────────────────────────────────────────────────

    @staticmethod
    def _frontmatter(data: dict[str, Any]) -> str:
        """Vygeneruje YAML frontmatter blok.

        Podporuje: str, int, float, bool, list, datetime, None.
        Automaticky quotuje stringy se speciálními YAML znaky.
        """
        yaml_special_chars: set[str] = set(":{}[]#&*!|>'\"%@`,?")

        def _format_value(value: Any) -> str:
            if value is None:
                return "null"
            if isinstance(value, bool):
                return "true" if value else "false"
            if isinstance(value, (int, float)):
                return str(value)
            if isinstance(value, datetime):
                return value.strftime("%Y-%m-%d %H:%M")
            if isinstance(value, str):
                if any(c in value for c in yaml_special_chars) or value == "":
                    escaped = value.replace('"', '\\"')
                    return f'"{escaped}"'
                return value
            return str(value)

        lines: list[str] = ["---"]
        for key, value in data.items():
            if isinstance(value, list):
                lines.append(f"{key}:")
                for item in value:
                    lines.append(f"  - {_format_value(item)}")
            else:
                lines.append(f"{key}: {_format_value(value)}")
        lines.append("---")
        return "\n".join(lines)

    # ── Roadmapa ──────────────────────────────────────────────────────

    def roadmap(
        self,
        topic: str,
        goal: str,
        estimated_weeks: int,
        steps: list[dict[str, Any]],
    ) -> str:
        """Vygeneruje hlavní soubor roadmapy (_roadmap.md).

        Obsahuje přehled všech kroků, manuál pro uživatele
        a odkazy na metaboxy, úkoly a sub-task soubory.
        """
        now = datetime.now()

        frontmatter = self._frontmatter({
            "type": "roadmap",
            "topic": topic,
            "status": "in-progress",
            "created": now,
            "goal": goal,
            "estimated_weeks": estimated_weeks,
            "total_steps": len(steps),
            "completed_steps": 0,
            "tags": [
                "brainstorm",
                "brainstorm/roadmap",
                topic.lower().replace(" ", "-"),
            ],
        })

        content = f"# 🗺️ Roadmapa: {topic}\n\n"
        content += "> [!info] Přehled\n"
        content += f"> **Cíl:** {goal}\n"
        content += f"> **Odhadovaná doba:** {estimated_weeks} týdnů\n"
        content += f"> **Celkem kroků:** {len(steps)}\n\n"

        # Manuál pro uživatele
        content += "---\n\n"
        content += "## 📖 Jak pracovat s tímto systémem\n\n"
        content += "> [!tip] Pracovní postup\n"
        content += "> 1. **Otevři krok** — začni prvním krokem a přečti si Metabox (kontext)\n"
        content += "> 2. **Projdi úkoly** — každý úkol má vlastní detailní soubor s instrukcemi\n"
        content += "> 3. **Hledej zdroje** — v každém úkolu najdeš, co hledat na YouTube, v knihách atd.\n"
        content += "> 4. **Použij NotebookLM** — nahraj zdroje do NotebookLM a uč se interaktivně\n"
        content += "> 5. **Splň kvíz** — spusť `py run.py quiz` v terminálu pro ověření znalostí\n"
        content += "> 6. **Pokračuj dál** — po splnění kvízu se úkol automaticky odškrtne ✅\n\n"

        content += "---\n\n"
        content += "## Kroky\n\n"

        for step in steps:
            order: int = step["order"]
            title: str = step["title"]
            slug: str = step.get("slug", "unknown")
            desc: str = step.get("description", "")
            step_dir = f"{order:02d}_{slug}"
            task_count = len(step.get("tasks", []))

            content += f"### {order}. {title}\n\n"
            content += f"{desc}\n\n"
            content += f"- [ ] ✅ Krok dokončen ({task_count} úkolů)\n"
            content += f"- 📦 [[{step_dir}/metabox|Metabox — {title}]]\n"
            content += f"- 📋 [[{step_dir}/tasks|Úkoly — {title}]]\n\n"

        content += "---\n\n"
        content += "> [!success] Po dokončení všech kroků\n"
        content += "> Spusť `py run.py status` pro přehled tvého učení.\n"

        return frontmatter + "\n\n" + content

    # ── Metabox ───────────────────────────────────────────────────────

    def metabox(
        self,
        topic: str,
        step_order: int,
        step_title: str,
        prerequisites: list[str],
        step_goal: str,
        why: str,
        how: str,
    ) -> str:
        """Vygeneruje metabox soubor (metabox.md) pro jeden krok.

        Obsahuje kontext: co musím znát, cíl, proč, jak.
        Používá Obsidian callouts pro přehledné zobrazení.
        """
        now = datetime.now()
        status = "active" if step_order == 1 else "locked"

        frontmatter = self._frontmatter({
            "type": "metabox",
            "topic": topic,
            "step": step_order,
            "step_title": step_title,
            "parent": '"[[_roadmap]]"',
            "status": status,
            "created": now,
            "tags": [
                "brainstorm",
                "brainstorm/metabox",
                topic.lower().replace(" ", "-"),
            ],
        })

        content = f"# 📦 Metabox: {step_title}\n\n"
        content += f"*Krok {step_order} v roadmapě [[_roadmap|{topic}]]*\n\n"
        content += "---\n\n"

        # Prerequisites
        content += "> [!info] 📋 Co musím znát předem\n"
        if prerequisites:
            for prereq in prerequisites:
                content += f"> - {prereq}\n"
        else:
            content += "> - Žádné speciální předpoklady\n"
        content += "\n"

        # Goal
        content += "> [!tip] 🎯 Cíl tohoto kroku\n"
        content += f"> {step_goal}\n\n"

        # Why
        content += "> [!question] ❓ Proč to dělám\n"
        content += f"> {why}\n\n"

        # How
        content += "> [!example] 🛠️ Jak toho docílím\n"
        content += f"> {how}\n\n"

        content += "---\n\n"
        content += "**Další krok:** [[tasks|Přejít na úkoly →]]\n"

        return frontmatter + "\n\n" + content

    # ── Úkoly ─────────────────────────────────────────────────────────

    def tasks(
        self,
        topic: str,
        step_order: int,
        step_title: str,
        tasks: list[dict[str, Any]],
    ) -> str:
        """Vygeneruje seznam úkolů (tasks.md) pro jeden krok.

        Každý úkol má checkbox a odkaz na svůj detailní soubor.
        """
        now = datetime.now()

        type_emoji: dict[str, str] = {
            "study": "📖",
            "read": "📕",
            "watch": "🎬",
            "practice": "💪",
            "write": "✍️",
        }

        frontmatter = self._frontmatter({
            "type": "tasks",
            "topic": topic,
            "step": step_order,
            "step_title": step_title,
            "parent": '"[[metabox]]"',
            "status": "pending",
            "total_tasks": len(tasks),
            "completed_tasks": 0,
            "created": now,
            "tags": [
                "brainstorm",
                "brainstorm/tasks",
                topic.lower().replace(" ", "-"),
            ],
        })

        content = f"# ✅ Úkoly: {step_title}\n\n"
        content += f"*Krok {step_order} v roadmapě [[_roadmap|{topic}]]*\n\n"
        content += "---\n\n"

        for i, task in enumerate(tasks, start=1):
            emoji = type_emoji.get(task.get("type", "study"), "📌")
            title: str = task["title"]
            desc: str = task.get("description", "")
            slug: str = task.get("slug", f"task_{i}")
            subtask_filename = f"{i:02d}_{slug}"

            content += f"- [ ] {emoji} **{title}** → [[{subtask_filename}|📄 detail]]\n"
            if desc:
                content += f"    - {desc}\n"

        content += "\n---\n\n"
        content += "> [!success] Po dokončení všech úkolů\n"
        content += "> Spusť `py run.py quiz` pro ověření znalostí z tohoto kroku.\n"
        content += "> Po splnění kvízu se úkol automaticky odškrtne ✅\n"

        return frontmatter + "\n\n" + content

    # ── Detailní sub-task ─────────────────────────────────────────────

    def subtask_detail(
        self,
        topic: str,
        step_order: int,
        step_title: str,
        task_order: int,
        task: dict[str, Any],
        detail: dict[str, Any],
        prev_link: str | None,
        next_link: str | None,
    ) -> str:
        """Vygeneruje detailní soubor pro jeden sub-task.

        Obsahuje:
        - Podrobný postup učení
        - Zdroje k vyhledání (YouTube, knihy, články)
        - Klíčové pojmy s vysvětlením
        - NotebookLM instrukce
        - Kvíz (4 rychlé + 1 otevřená) se spoilery
        - Navigační chaining (předchozí/další krok)
        """
        now = datetime.now()
        title: str = task["title"]
        slug: str = task.get("slug", f"task_{task_order}")

        frontmatter = self._frontmatter({
            "type": "subtask",
            "topic": topic,
            "step": step_order,
            "step_title": step_title,
            "task_order": task_order,
            "task_title": title,
            "slug": slug,
            "parent": '"[[tasks]]"',
            "prev_step": prev_link if prev_link else None,
            "next_step": next_link if next_link else None,
            "status": "pending",
            "quiz_passed": False,
            "created": now,
            "tags": [
                "brainstorm",
                "brainstorm/subtask",
                topic.lower().replace(" ", "-"),
            ],
        })

        type_emoji: dict[str, str] = {
            "study": "📖",
            "read": "📕",
            "watch": "🎬",
            "practice": "💪",
            "write": "✍️",
        }
        emoji = type_emoji.get(task.get("type", "study"), "📌")

        content = f"# {emoji} {title}\n\n"
        content += (
            f"*Krok {step_order}.{task_order} v roadmapě "
            f"[[_roadmap|{topic}]]*\n\n"
        )
        content += "---\n\n"

        # Navigace
        nav_parts: list[str] = []
        if prev_link:
            nav_parts.append(f"[[{prev_link}|← Předchozí krok]]")
        nav_parts.append("[[_roadmap|📍 Roadmapa]]")
        if next_link:
            nav_parts.append(f"[[{next_link}|Další krok →]]")
        content += "**Navigace:** " + " | ".join(nav_parts) + "\n\n"

        # ── Sekce: Co se naučíš ──────────────────────────────────────
        learning_content: str = detail.get("learning_content", "")
        if learning_content:
            content += "## 📖 Co se naučíš\n\n"
            content += f"{learning_content}\n\n"
            content += "---\n\n"

        # ── Sekce: Co hledat ─────────────────────────────────────────
        search_terms: list[dict[str, str]] = detail.get("search_terms", [])
        if search_terms:
            source_emoji: dict[str, str] = {
                "youtube": "🎬",
                "book": "📕",
                "article": "🌐",
                "course": "🎓",
            }
            content += "## 🔍 Co hledat (zdroje)\n\n"
            for source in search_terms:
                s_type: str = source.get("type", "other")
                s_emoji = source_emoji.get(s_type, "🔍")
                s_query: str = source.get("query", "")
                content += f"- {s_emoji} **{s_type.capitalize()}:** {s_query}\n"
            content += "\n---\n\n"

        # ── Sekce: Klíčové pojmy ─────────────────────────────────────
        key_concepts: list[dict[str, str]] = detail.get("key_concepts", [])
        if key_concepts:
            content += "## 📝 Klíčové pojmy\n\n"
            content += "| Pojem | Vysvětlení |\n"
            content += "|-------|------------|\n"
            for concept in key_concepts:
                term: str = concept.get("term", "")
                definition: str = concept.get("definition", "")
                content += f"| {term} | {definition} |\n"
            content += "\n---\n\n"

        # ── Sekce: NotebookLM ────────────────────────────────────────
        nlm_instructions: str = detail.get("notebooklm_instructions", "")
        if nlm_instructions:
            content += "## 📓 NotebookLM — Pracovní postup\n\n"
            content += "> [!info] Poloautomatický workflow\n"
            content += "> Google NotebookLM zatím nemá API. Následuj tyto kroky ručně:\n\n"
            content += f"{nlm_instructions}\n\n"
            content += "---\n\n"

        # ── Sekce: Kvíz ──────────────────────────────────────────────
        quiz: dict[str, Any] = detail.get("quiz", {})
        quick_questions: list[dict[str, Any]] = quiz.get("quick_questions", [])
        open_question: dict[str, str] = quiz.get("open_question", {})

        content += "## ❓ Kvíz pro sebe-testování\n\n"
        content += "> [!warning] 🎮 Interaktivní kvíz\n"
        content += "> Pro automatické odškrtnutí tohoto úkolu spusť v terminálu:\n"
        content += "> ```\n"
        content += "> py run.py quiz\n"
        content += "> ```\n\n"

        if quick_questions:
            content += "### ⚡ Rychlé otázky\n\n"
            letters = ["a", "b", "c", "d", "e", "f"]
            for qi, qq in enumerate(quick_questions, start=1):
                q_text: str = qq.get("question", "")
                q_choices: list[str] = qq.get("choices", [])
                content += f"**{qi}.** {q_text}\n"
                for ci, choice in enumerate(q_choices):
                    content += f"- {letters[ci]}) {choice}\n"
                content += "\n"

        if open_question:
            oq_text: str = open_question.get("question", "")
            content += "### 🧠 Vysvětli to, jako by mi bylo 10 let\n\n"
            content += f"> {oq_text}\n\n"

        # Odpovědi ve spoileru
        if quick_questions or open_question:
            content += "<details>\n"
            content += "<summary>📋 Zobrazit správné odpovědi</summary>\n\n"
            for qi, qq in enumerate(quick_questions, start=1):
                correct_idx: int = qq.get("correct_index", 0)
                q_choices = qq.get("choices", [])
                explanation: str = qq.get("explanation", "")
                if correct_idx < len(q_choices):
                    correct_letter = letters[correct_idx]
                    correct_text = q_choices[correct_idx]
                    content += (
                        f"**{qi}.** {correct_letter}) {correct_text}"
                    )
                    if explanation:
                        content += f" — {explanation}"
                    content += "\n\n"
            if open_question:
                model_answer: str = open_question.get("model_answer", "")
                content += f"**Otevřená otázka — vzorová odpověď:**\n{model_answer}\n\n"
            content += "</details>\n\n"

        content += "---\n\n"

        # ── Navigace ─────────────────────────────────────────────────
        nav_parts: list[str] = []
        if prev_link:
            nav_parts.append(f"[[{prev_link}|← Předchozí krok]]")
        nav_parts.append("[[_roadmap|📍 Roadmapa]]")
        if next_link:
            nav_parts.append(f"[[{next_link}|Další krok →]]")
        content += "**Navigace:** " + " | ".join(nav_parts) + "\n"

        return frontmatter + "\n\n" + content
