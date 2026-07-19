"""Správce souborů pro Obsidian vault.

Zodpovídá za:
- Vytváření adresářů a .md souborů
- Sanitizaci názvů (diakritika → ASCII)
- Orchestraci šablon do souborového systému
- Vytváření detailních sub-task souborů s kvízy
- Automatické odškrtávání tasků po splnění kvízu
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
from pathlib import Path
from typing import Any

from src.config import ROADMAPS_PATH
from src.vault.templates import Templates

logger = logging.getLogger(__name__)


class FileManager:
    """Správce souborů v Obsidian vaultu.

    Vytváří a organizuje Markdown soubory s YAML frontmatter
    kompatibilním s Dataview a Templater pluginy.
    """

    def __init__(self) -> None:
        """Inicializace s instancí šablon."""
        self._templates: Templates = Templates()

    # ── Pomocné metody ────────────────────────────────────────────────

    @staticmethod
    def sanitize_filename(name: str) -> str:
        """Převede řetězec na filesystem-safe název.

        Operace:
        1. Normalizace Unicode (NFKD) — oddělí diakritiku
        2. Odstranění non-ASCII znaků (diakritika)
        3. Nahrazení mezer a pomlček podtržítky
        4. Odstranění speciálních znaků
        5. Kolaps vícenásobných podtržítek

        Args:
            name: Originální název (může obsahovat diakritiku).

        Returns:
            Čistý ASCII název s podtržítky.

        Examples:
            >>> FileManager.sanitize_filename("Antická filozofie")
            'Anticka_filozofie'
            >>> FileManager.sanitize_filename("Descartův racionalismus")
            'Cartuv_racionalismus'
        """
        # Normalize unicode — split diacritics from base characters
        normalized = unicodedata.normalize("NFKD", name)
        # Strip non-ASCII (removes diacritics)
        ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
        # Replace spaces and hyphens with underscores
        cleaned = re.sub(r"[\s\-]+", "_", ascii_text)
        # Remove anything not alphanumeric or underscore
        cleaned = re.sub(r"[^\w]", "", cleaned)
        # Collapse multiple underscores, strip edges
        cleaned = re.sub(r"_+", "_", cleaned).strip("_")

        return cleaned

    # ── Hlavní metody ────────────────────────────────────────────────

    def create_roadmap_structure(
        self,
        roadmap: dict[str, Any],
        subtask_details: dict[str, dict[str, Any]] | None = None,
    ) -> list[Path]:
        """Vytvoří kompletní adresářovou strukturu roadmapy.

        Pro každý krok (step) vytvoří:
        - Složku s prefixem pořadí (01_slug/)
        - metabox.md — kontext kroku
        - tasks.md — přehled úkolů s odkazy na detaily
        - Detailní .md soubory pro každý task
        - _quizzes.json — strukturovaná kvíz data
        - notes/ — složka pro uživatelovy vlastní poznámky

        Args:
            roadmap: JSON slovník z PlannerAgent.generate_roadmap().
            subtask_details: Slovník mapující task slugy na detaily
                             z PlannerAgent.generate_subtask_detail().
                             Klíč: "{step_order}_{task_slug}", hodnota: detail dict.

        Returns:
            Seznam cest ke všem vytvořeným souborům.
        """
        if subtask_details is None:
            subtask_details = {}

        topic: str = roadmap["topic"]
        topic_slug = self.sanitize_filename(topic)
        roadmap_dir: Path = ROADMAPS_PATH / topic_slug
        created_files: list[Path] = []

        # Vytvoření hlavní složky roadmapy
        roadmap_dir.mkdir(parents=True, exist_ok=True)
        logger.info("Vytvořena složka roadmapy: %s", roadmap_dir)

        # Vytvoření hlavního souboru roadmapy
        roadmap_content = self._templates.roadmap(
            topic=topic,
            goal=roadmap["goal"],
            estimated_weeks=roadmap.get("estimated_weeks", 4),
            steps=roadmap["steps"],
        )
        roadmap_file = roadmap_dir / "_roadmap.md"
        roadmap_file.write_text(roadmap_content, encoding="utf-8")
        created_files.append(roadmap_file)
        logger.info("Vytvořen soubor: %s", roadmap_file.name)

        # Vytvoření složek a souborů pro každý krok
        for step in roadmap["steps"]:
            step_files = self._create_step(
                roadmap_dir=roadmap_dir,
                topic=topic,
                step=step,
                subtask_details=subtask_details,
            )
            created_files.extend(step_files)

        logger.info(
            "Roadmapa '%s' dokončena — %d souborů vytvořeno.",
            topic,
            len(created_files),
        )
        return created_files

    def _create_step(
        self,
        roadmap_dir: Path,
        topic: str,
        step: dict[str, Any],
        subtask_details: dict[str, dict[str, Any]],
    ) -> list[Path]:
        """Vytvoří adresář a soubory pro jeden krok roadmapy.

        Args:
            roadmap_dir: Cesta k nadřazené složce roadmapy.
            topic: Název tématu.
            step: Slovník s daty kroku (order, title, slug, metabox, tasks).
            subtask_details: Slovník s detaily pro sub-tasky.

        Returns:
            Seznam cest ke vytvořeným souborům.
        """
        order: int = step["order"]
        # Použij slug z JSON nebo vygeneruj z titulku
        slug: str = step.get("slug") or self.sanitize_filename(step["title"])
        step_dir_name = f"{order:02d}_{slug}"
        step_dir: Path = roadmap_dir / step_dir_name

        step_dir.mkdir(parents=True, exist_ok=True)
        created: list[Path] = []

        # Složka pro uživatelovy poznámky
        notes_dir = step_dir / "notes"
        notes_dir.mkdir(exist_ok=True)

        # ── Metabox ──────────────────────────────────────────────────
        metabox_data: dict[str, Any] = step.get("metabox", {})
        metabox_content = self._templates.metabox(
            topic=topic,
            step_order=order,
            step_title=step["title"],
            prerequisites=metabox_data.get("prerequisites", ["Žádné"]),
            step_goal=metabox_data.get("step_goal", ""),
            why=metabox_data.get("why", ""),
            how=metabox_data.get("how", ""),
        )
        metabox_file = step_dir / "metabox.md"
        metabox_file.write_text(metabox_content, encoding="utf-8")
        created.append(metabox_file)
        logger.debug("  Vytvořen: %s", metabox_file.name)

        # ── Tasks ────────────────────────────────────────────────────
        tasks: list[dict[str, Any]] = step.get("tasks", [])
        tasks_content = self._templates.tasks(
            topic=topic,
            step_order=order,
            step_title=step["title"],
            tasks=tasks,
        )
        tasks_file = step_dir / "tasks.md"
        tasks_file.write_text(tasks_content, encoding="utf-8")
        created.append(tasks_file)
        logger.debug("  Vytvořen: %s", tasks_file.name)

        # ── Sub-task soubory ─────────────────────────────────────────
        quizzes_data: dict[str, Any] = {}

        for task_idx, task in enumerate(tasks):
            task_order = task_idx + 1
            task_slug: str = task.get("slug") or self.sanitize_filename(
                task["title"]
            )
            detail_key = f"{order}_{task_slug}"
            detail = subtask_details.get(detail_key, {})

            # Chaining — odkazy na předchozí/další sub-task
            prev_link: str | None = None
            next_link: str | None = None
            if task_idx > 0:
                prev_task = tasks[task_idx - 1]
                prev_slug = prev_task.get("slug") or self.sanitize_filename(
                    prev_task["title"]
                )
                prev_link = f"{task_idx:02d}_{prev_slug}"
            if task_idx < len(tasks) - 1:
                next_task = tasks[task_idx + 1]
                next_slug = next_task.get("slug") or self.sanitize_filename(
                    next_task["title"]
                )
                next_link = f"{task_order + 1:02d}_{next_slug}"

            subtask_files = self._create_subtask_file(
                step_dir=step_dir,
                topic=topic,
                step_order=order,
                step_title=step["title"],
                task_order=task_order,
                task=task,
                detail=detail,
                prev_link=prev_link,
                next_link=next_link,
            )
            created.extend(subtask_files)

            # Sbíráme kvíz data pro _quizzes.json
            quiz_data = detail.get("quiz", {})
            if quiz_data:
                subtask_filename = f"{task_order:02d}_{task_slug}"
                quizzes_data[subtask_filename] = quiz_data

        # ── _quizzes.json ────────────────────────────────────────────
        if quizzes_data:
            quizzes_file = step_dir / "_quizzes.json"
            quizzes_file.write_text(
                json.dumps(quizzes_data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            created.append(quizzes_file)
            logger.debug("  Vytvořen: %s", quizzes_file.name)

        return created

    def _create_subtask_file(
        self,
        step_dir: Path,
        topic: str,
        step_order: int,
        step_title: str,
        task_order: int,
        task: dict[str, Any],
        detail: dict[str, Any],
        prev_link: str | None,
        next_link: str | None,
    ) -> list[Path]:
        """Vytvoří detailní .md soubor pro jeden sub-task.

        Soubor má sémantický název (např. 01_Toulminuv_model.md)
        a obsahuje podrobný postup, zdroje, klíčové pojmy, kvíz
        a NotebookLM instrukce.

        Args:
            step_dir: Cesta ke složce kroku.
            topic: Název tématu.
            step_order: Pořadí kroku.
            step_title: Název kroku.
            task_order: Pořadí úkolu v kroku.
            task: Slovník s daty úkolu.
            detail: Slovník s detaily z AI.
            prev_link: Odkaz na předchozí sub-task.
            next_link: Odkaz na další sub-task.

        Returns:
            Seznam vytvořených cest (typicky jeden soubor).
        """
        task_slug: str = task.get("slug") or self.sanitize_filename(
            task["title"]
        )
        filename = f"{task_order:02d}_{task_slug}.md"

        subtask_content = self._templates.subtask_detail(
            topic=topic,
            step_order=step_order,
            step_title=step_title,
            task_order=task_order,
            task=task,
            detail=detail,
            prev_link=prev_link,
            next_link=next_link,
        )

        subtask_file = step_dir / filename
        subtask_file.write_text(subtask_content, encoding="utf-8")
        logger.debug("    Vytvořen sub-task: %s", subtask_file.name)

        return [subtask_file]

    # ── Odškrtávání tasků ────────────────────────────────────────────

    def mark_task_complete(self, subtask_path: Path) -> None:
        """Označí sub-task jako dokončený po úspěšném kvízu.

        Provede tři operace:
        1. Aktualizuje frontmatter sub-tasku (quiz_passed, status)
        2. Odškrtne checkbox v tasks.md
        3. Pokud jsou všechny tasky v kroku hotové, aktualizuje _roadmap.md

        Args:
            subtask_path: Absolutní cesta k sub-task .md souboru.
        """
        step_dir = subtask_path.parent
        subtask_name = subtask_path.stem  # e.g. "01_Toulminuv_model"

        # ── 1. Aktualizace sub-task souboru ──────────────────────────
        try:
            content = subtask_path.read_text(encoding="utf-8")
            content = content.replace("quiz_passed: false", "quiz_passed: true")
            content = content.replace("status: pending", "status: done")
            subtask_path.write_text(content, encoding="utf-8")
            logger.info("Sub-task označen jako hotový: %s", subtask_name)
        except Exception as e:
            logger.error("Selhala aktualizace sub-tasku: %s", e)
            return

        # ── 2. Odškrtnutí v tasks.md ─────────────────────────────────
        tasks_file = step_dir / "tasks.md"
        if tasks_file.exists():
            try:
                tasks_content = tasks_file.read_text(encoding="utf-8")
                lines = tasks_content.split("\n")
                for i, line in enumerate(lines):
                    if subtask_name in line and "- [ ]" in line:
                        lines[i] = line.replace("- [ ]", "- [x]", 1)
                        break
                tasks_content = "\n".join(lines)

                # Aktualizace completed_tasks ve frontmatteru
                completed_count = sum(
                    1 for ln in lines if ln.strip().startswith("- [x]")
                )
                tasks_content = re.sub(
                    r"completed_tasks: \d+",
                    f"completed_tasks: {completed_count}",
                    tasks_content,
                )
                # Aktualizace statusu pokud všechny hotové
                total_match = re.search(
                    r"total_tasks: (\d+)", tasks_content
                )
                if total_match:
                    total = int(total_match.group(1))
                    if completed_count >= total:
                        tasks_content = tasks_content.replace(
                            "status: pending", "status: done"
                        )

                tasks_file.write_text(tasks_content, encoding="utf-8")
                logger.info(
                    "Tasks.md aktualizován: %d dokončených", completed_count
                )
            except Exception as e:
                logger.error("Selhala aktualizace tasks.md: %s", e)

        # ── 3. Aktualizace _roadmap.md ───────────────────────────────
        self._update_roadmap_progress(step_dir)

    def _update_roadmap_progress(self, step_dir: Path) -> None:
        """Zkontroluje, zda jsou všechny sub-tasky v kroku hotové,
        a pokud ano, aktualizuje _roadmap.md.

        Args:
            step_dir: Cesta ke složce kroku.
        """
        # Zjistit, zda jsou všechny sub-tasky v kroku hotové
        subtask_files = [
            f for f in step_dir.iterdir()
            if f.suffix == ".md"
            and f.name not in ("metabox.md", "tasks.md")
            and not f.name.startswith("_")
        ]

        if not subtask_files:
            return

        all_done = all(
            "quiz_passed: true" in f.read_text(encoding="utf-8")
            for f in subtask_files
        )

        if not all_done:
            return

        # Všechny tasky v kroku jsou hotové → aktualizovat roadmapu
        roadmap_file = step_dir.parent / "_roadmap.md"
        if not roadmap_file.exists():
            return

        try:
            roadmap_content = roadmap_file.read_text(encoding="utf-8")
            step_dir_name = step_dir.name  # e.g. "01_zaklady_logiky"

            # Odškrtnout krok v roadmapě
            lines = roadmap_content.split("\n")
            for i, line in enumerate(lines):
                if step_dir_name in line and "- [ ]" in line:
                    lines[i] = line.replace("- [ ]", "- [x]", 1)
                    break
            roadmap_content = "\n".join(lines)

            # Inkrementovat completed_steps
            match = re.search(r"completed_steps: (\d+)", roadmap_content)
            if match:
                current = int(match.group(1))
                roadmap_content = roadmap_content.replace(
                    f"completed_steps: {current}",
                    f"completed_steps: {current + 1}",
                )

            # Zkontrolovat, zda je celá roadmapa hotová
            total_match = re.search(
                r"total_steps: (\d+)", roadmap_content
            )
            completed_match = re.search(
                r"completed_steps: (\d+)", roadmap_content
            )
            if total_match and completed_match:
                total = int(total_match.group(1))
                completed = int(completed_match.group(1))
                if completed >= total:
                    roadmap_content = roadmap_content.replace(
                        "status: in-progress", "status: completed"
                    )

            roadmap_file.write_text(roadmap_content, encoding="utf-8")
            logger.info(
                "Krok '%s' dokončen v roadmapě.", step_dir_name
            )
        except Exception as e:
            logger.error("Selhala aktualizace _roadmap.md: %s", e)

    # ── Skenování vaultu (Kvízy) ───────────────────────────────────────

    def find_pending_quizzes(self) -> list[dict[str, Any]]:
        """Najde všechny sub-tasky s nesplněným kvízem ve vaultu.

        Skenuje všechny roadmapy a vrátí seznam sub-tasků
        kde quiz_passed je false.

        Returns:
            Seznam slovníků: [{path, topic, step_title, task_title, slug}, ...]
        """
        pending: list[dict[str, Any]] = []

        if not ROADMAPS_PATH.exists():
            return pending

        for roadmap_dir in sorted(ROADMAPS_PATH.iterdir()):
            if not roadmap_dir.is_dir() or roadmap_dir.name.startswith("."):
                continue

            for step_dir in sorted(roadmap_dir.iterdir()):
                if not step_dir.is_dir() or step_dir.name.startswith((".", "_")):
                    continue

                for subtask_file in sorted(step_dir.iterdir()):
                    if (
                        not subtask_file.is_file()
                        or subtask_file.suffix != ".md"
                        or subtask_file.name in ("metabox.md", "tasks.md")
                        or subtask_file.name.startswith("_")
                    ):
                        continue

                    try:
                        content = subtask_file.read_text(encoding="utf-8")
                        if "quiz_passed: false" in content:
                            # Parsovat metadata z frontmatteru
                            info = self._extract_subtask_info(content)
                            info["path"] = subtask_file
                            info["roadmap_dir"] = roadmap_dir.name
                            info["step_dir"] = step_dir.name
                            pending.append(info)
                    except Exception as e:
                        logger.warning(
                            "Nelze přečíst soubor %s: %s",
                            subtask_file,
                            e,
                        )

        return pending

    @staticmethod
    def _extract_subtask_info(content: str) -> dict[str, Any]:
        """Extrahuje základní informace z frontmatteru sub-task souboru.

        Args:
            content: Celý obsah .md souboru.

        Returns:
            Slovník s topic, step_title, task_title, slug.
        """
        info: dict[str, Any] = {
            "topic": "?",
            "step_title": "?",
            "task_title": "?",
            "slug": "?",
            "step": 0,
            "task_order": 0,
        }
        # Jednoduchý parser pro náš kontrolovaný formát
        simple_keys = {
            "topic": "topic",
            "step_title": "step_title",
            "task_title": "task_title",
            "slug": "slug",
        }
        int_keys = {"step": "step", "task_order": "task_order"}

        for line in content.split("\n"):
            line = line.strip()
            if line == "---":
                # Konec frontmatteru (druhý ---)
                if info["topic"] != "?":
                    break
                continue
            if ": " in line:
                key, value = line.split(": ", 1)
                key = key.strip()
                value = value.strip().strip('"')
                if key in simple_keys:
                    info[simple_keys[key]] = value
                elif key in int_keys:
                    try:
                        info[int_keys[key]] = int(value)
                    except ValueError:
                        pass

        return info

    def load_quiz_data(
        self,
        subtask_path: Path,
    ) -> dict[str, Any]:
        """Načte kvíz data pro daný sub-task z _quizzes.json.

        Args:
            subtask_path: Cesta k sub-task .md souboru.

        Returns:
            Slovník s quiz daty (quick_questions, open_question).
            Prázdný slovník pokud data nenalezena.
        """
        step_dir = subtask_path.parent
        quizzes_file = step_dir / "_quizzes.json"
        subtask_name = subtask_path.stem

        if not quizzes_file.exists():
            logger.warning("Soubor _quizzes.json nenalezen v: %s", step_dir)
            return {}

        try:
            quizzes = json.loads(
                quizzes_file.read_text(encoding="utf-8")
            )
            quiz_data: dict[str, Any] = quizzes.get(subtask_name, {})
            if not quiz_data:
                logger.warning(
                    "Kvíz pro '%s' nenalezen v _quizzes.json",
                    subtask_name,
                )
            return quiz_data
        except (json.JSONDecodeError, Exception) as e:
            logger.error("Selhalo načtení _quizzes.json: %s", e)
            return {}
