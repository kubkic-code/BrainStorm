"""Orchestrátor — centrální koordinátor celého BrainStorm systému.

Zodpovědnosti:
- Inicializace vault struktury
- Koordinace agentů a file manageru
- Správa systémového stavu (state.json)
- Řízení generovacího pipeline (otázky → roadmapa → detaily)
- Správa kvízů a odškrtávání
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from src.agents.planner_agent import PlannerAgent
from src.config import (
    CHROMA_DB_PATH,
    DEBATES_PATH,
    INBOX_PATH,
    KNOWLEDGE_PATH,
    MATERIALS_PATH,
    REVIEWS_PATH,
    ROADMAPS_PATH,
    SYSTEM_PATH,
    VAULT_PATH,
)
from src.vault.file_manager import FileManager

logger = logging.getLogger(__name__)


class Orchestrator:
    """Centrální koordinátor pro BrainStorm systém.

    Řídí tok mezi uživatelem, AI agenty a souborovým systémem.
    Udržuje globální stav systému v ``_system/state.json``.
    """

    def __init__(self) -> None:
        """Inicializace orchestrátoru s file managerem a plánovačem."""
        self._file_manager: FileManager = FileManager()
        self._planner: PlannerAgent | None = None

    # ── Inicializace ─────────────────────────────────────────────────

    def init_vault(self) -> list[Path]:
        """Inicializuje kompletní adresářovou strukturu Obsidian vaultu.

        Vytvoří všechny potřebné složky, systémové JSON soubory
        a základní Obsidian konfiguraci.

        Returns:
            Seznam nově vytvořených cest (složky i soubory).
        """
        directories: list[Path] = [
            VAULT_PATH,
            VAULT_PATH / ".obsidian",
            INBOX_PATH,
            ROADMAPS_PATH,
            KNOWLEDGE_PATH,
            REVIEWS_PATH,
            DEBATES_PATH,
            SYSTEM_PATH,
            MATERIALS_PATH,
            MATERIALS_PATH / "books",
            MATERIALS_PATH / "articles",
            MATERIALS_PATH / "notes",
            CHROMA_DB_PATH,
        ]

        created: list[Path] = []

        # Vytvoření adresářů
        for directory in directories:
            if not directory.exists():
                directory.mkdir(parents=True, exist_ok=True)
                created.append(directory)
                logger.debug("Vytvořena složka: %s", directory)

        # Systémové soubory
        created.extend(self._create_system_files())

        # Obsidian konfigurace
        created.extend(self._create_obsidian_config())

        logger.info(
            "Vault inicializován — %d položek vytvořeno.", len(created)
        )
        return created

    def _create_system_files(self) -> list[Path]:
        """Vytvoří systémové JSON soubory v _system/."""
        created: list[Path] = []

        # Hlavní stav systému
        state_file = SYSTEM_PATH / "state.json"
        if not state_file.exists():
            initial_state: dict[str, Any] = {
                "version": "2.0.0",
                "created": datetime.now().isoformat(),
                "active_roadmaps": [],
                "stats": {
                    "total_sessions": 0,
                    "total_study_time_minutes": 0,
                    "quizzes_passed": 0,
                    "knowledge_notes": 0,
                },
            }
            self._write_json(state_file, initial_state)
            created.append(state_file)

        # Spaced repetition rozvrh
        sr_file = SYSTEM_PATH / "sr_schedule.json"
        if not sr_file.exists():
            self._write_json(sr_file, {"cards": [], "next_review": None})
            created.append(sr_file)

        # Historie sessions
        session_file = SYSTEM_PATH / "session_history.json"
        if not session_file.exists():
            self._write_json(session_file, {"sessions": []})
            created.append(session_file)

        return created

    def _create_obsidian_config(self) -> list[Path]:
        """Vytvoří základní Obsidian konfiguraci."""
        created: list[Path] = []

        app_config = VAULT_PATH / ".obsidian" / "app.json"
        if not app_config.exists():
            config: dict[str, Any] = {
                "newLinkFormat": "relative",
                "useMarkdownLinks": False,
                "showFrontmatter": True,
                "readableLineLength": True,
                "strictLineBreaks": False,
            }
            self._write_json(app_config, config)
            created.append(app_config)

        return created

    @staticmethod
    def _write_json(path: Path, data: Any) -> None:
        """Zapíše JSON data do souboru s UTF-8 kódováním."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    # ── Generovací pipeline ──────────────────────────────────────────

    def _ensure_planner(self) -> PlannerAgent:
        """Vytvoří PlannerAgent pokud neexistuje, jinak vrátí existující."""
        if self._planner is None:
            self._planner = PlannerAgent()
        return self._planner

    def get_questions(self, goal: str) -> list[dict[str, Any]]:
        """Vygeneruje klarifikační otázky pro učební cíl.

        Args:
            goal: Učební cíl od uživatele.

        Returns:
            Seznam otázek (viz PlannerAgent.generate_questions).

        Raises:
            ValueError: Pokud není nastaven API klíč.
        """
        planner = self._ensure_planner()
        return planner.generate_questions(goal)

    def generate_roadmap_structure(
        self,
        goal: str,
        answers: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Vygeneruje hlavní strukturu roadmapy (bez detailů sub-tasků).

        Args:
            goal: Učební cíl.
            answers: Odpovědi na klarifikační otázky.

        Returns:
            Slovník s roadmapou (topic, goal, steps, tasks).
        """
        planner = self._ensure_planner()
        return planner.generate_roadmap(goal, answers)

    def enrich_with_details(
        self,
        roadmap: dict[str, Any],
        user_context: dict[str, Any],
        on_progress: Callable[[int, int, str], None] | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Pro každý task v roadmapě vygeneruje detailní obsah.

        Volá PlannerAgent.generate_subtask_detail() pro každý úkol.

        Args:
            roadmap: Roadmapa z generate_roadmap_structure().
            user_context: Kontext uživatele (knowledge_level, learning_style, depth).
            on_progress: Volitelný callback pro progress reporting.
                         Podpis: (current, total, description) -> None.

        Returns:
            Slovník mapující "{step_order}_{task_slug}" na detail dict.
        """
        planner = self._ensure_planner()
        topic: str = roadmap.get("topic", "")
        subtask_details: dict[str, dict[str, Any]] = {}

        # Spočítat celkový počet tasků
        total_tasks = sum(
            len(step.get("tasks", []))
            for step in roadmap.get("steps", [])
        )
        current_task = 0

        for step in roadmap.get("steps", []):
            step_order: int = step.get("order", 0)
            for task_idx, task in enumerate(step.get("tasks", [])):
                current_task += 1
                task_title = task.get("title", "?")
                task_slug = task.get("slug", f"task_{task_idx + 1}")

                if on_progress:
                    on_progress(
                        current_task,
                        total_tasks,
                        f"Krok {step_order}: {task_title}",
                    )

                # Přidat pořadí do task dict pokud chybí
                task_with_order = {**task, "order": task_idx + 1}

                detail = planner.generate_subtask_detail(
                    topic=topic,
                    step=step,
                    task=task_with_order,
                    context=user_context,
                )

                detail_key = f"{step_order}_{task_slug}"
                subtask_details[detail_key] = detail

        logger.info(
            "Vygenerováno %d detailů sub-tasků.", len(subtask_details)
        )
        return subtask_details

    def save_roadmap(
        self,
        roadmap: dict[str, Any],
        subtask_details: dict[str, dict[str, Any]],
    ) -> list[Path]:
        """Uloží roadmapu se všemi detaily do Obsidian vaultu.

        Args:
            roadmap: Roadmapa z generate_roadmap_structure().
            subtask_details: Vygenerované detaily z enrich_with_details().

        Returns:
            Seznam cest ke všem vytvořeným souborům.
        """
        # Vytvoření souborů ve vaultu
        created_files = self._file_manager.create_roadmap_structure(
            roadmap=roadmap,
            subtask_details=subtask_details,
        )
        logger.info(
            "Vytvořeno %d souborů pro roadmapu '%s'.",
            len(created_files),
            roadmap.get("topic", "?"),
        )

        # Aktualizace systémového stavu
        self._update_state(roadmap)

        return created_files

    def _update_state(self, roadmap: dict[str, Any]) -> None:
        """Aktualizuje state.json s informacemi o nové roadmapě."""
        state_file = SYSTEM_PATH / "state.json"

        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            logger.warning("state.json poškozený nebo chybí, vytvářím nový.")
            state = {
                "version": "2.0.0",
                "active_roadmaps": [],
                "stats": {
                    "total_sessions": 0,
                    "total_study_time_minutes": 0,
                    "quizzes_passed": 0,
                    "knowledge_notes": 0,
                },
            }

        state["active_roadmaps"].append({
            "topic": roadmap.get("topic", "Neznámé"),
            "goal": roadmap.get("goal", ""),
            "status": "in-progress",
            "created": datetime.now().isoformat(),
            "current_step": 1,
            "total_steps": len(roadmap.get("steps", [])),
        })

        # Inkrement session počítadla
        state.setdefault("stats", {})
        state["stats"]["total_sessions"] = (
            state["stats"].get("total_sessions", 0) + 1
        )

        self._write_json(state_file, state)
        logger.info("Systémový stav aktualizován.")

    # ── Kvízy ────────────────────────────────────────────────────────

    def get_pending_quizzes(self) -> list[dict[str, Any]]:
        """Vrátí seznam všech sub-tasků s nesplněným kvízem.

        Returns:
            Seznam slovníků s informacemi o pending kvízech.
        """
        return self._file_manager.find_pending_quizzes()

    def load_quiz(self, subtask_path: Path) -> dict[str, Any]:
        """Načte kvíz data pro konkrétní sub-task.

        Args:
            subtask_path: Cesta k sub-task .md souboru.

        Returns:
            Slovník s quiz daty (quick_questions, open_question).
        """
        return self._file_manager.load_quiz_data(subtask_path)

    def complete_quiz(self, subtask_path: Path) -> None:
        """Označí sub-task jako dokončený po úspěšném kvízu.

        Automaticky odškrtne checkbox v tasks.md
        a aktualizuje progress v _roadmap.md.

        Args:
            subtask_path: Cesta k sub-task .md souboru.
        """
        self._file_manager.mark_task_complete(subtask_path)

        # Aktualizace statistik
        state_file = SYSTEM_PATH / "state.json"
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
            state.setdefault("stats", {})
            state["stats"]["quizzes_passed"] = (
                state["stats"].get("quizzes_passed", 0) + 1
            )
            self._write_json(state_file, state)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            logger.warning("Nelze aktualizovat statistiky: %s", e)

    # ── Status ───────────────────────────────────────────────────────

    def get_status(self) -> dict[str, Any]:
        """Zjistí aktuální stav systému.

        Returns:
            Slovník se stavem. Klíč 'initialized' indikuje,
            zda byl vault inicializován.
        """
        state_file = SYSTEM_PATH / "state.json"

        if not state_file.exists():
            return {"initialized": False}

        try:
            state: dict[str, Any] = json.loads(
                state_file.read_text(encoding="utf-8")
            )
            state["initialized"] = True
            return state
        except json.JSONDecodeError:
            logger.error("state.json je poškozený.")
            return {"initialized": True, "error": "Poškozený state.json"}
