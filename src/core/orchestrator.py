"""Orchestrátor — centrální koordinátor celého BrainStorm systému.

Zodpovědnosti:
- Inicializace vault struktury
- Koordinace agentů a file manageru
- Správa systémového stavu (state.json)
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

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
        """Inicializace orchestrátoru s file managerem."""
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
                "version": "0.1.0",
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

    # ── Učební cyklus ────────────────────────────────────────────────

    def start_learning(self, goal: str) -> tuple[PlannerAgent, str]:
        """Spustí nový učební cyklus.

        Vytvoří Plánovač agenta a zahájí klarifikační fázi.

        Args:
            goal: Učební cíl od uživatele.

        Returns:
            Tuple (planner_agent, first_response).

        Raises:
            ValueError: Pokud není nastaven API klíč.
        """
        self._planner = PlannerAgent()
        first_response = self._planner.clarify(goal)
        logger.info("Učební cyklus zahájen: '%s'", goal)
        return self._planner, first_response

    def continue_conversation(self, user_input: str) -> str:
        """Pokračuje v klarifikační konverzaci s Plánovačem.

        Args:
            user_input: Odpověď uživatele.

        Returns:
            Odpověď Plánovače.

        Raises:
            RuntimeError: Pokud neexistuje aktivní session.
        """
        if self._planner is None:
            raise RuntimeError(
                "Žádná aktivní session. Spusť nejdřív 'py run.py learn'."
            )
        return self._planner.follow_up(user_input)

    def generate_and_save_roadmap(self) -> dict[str, Any]:
        """Vygeneruje roadmapu z konverzace a uloží ji do vaultu.

        Kompletní pipeline:
        1. PlannerAgent generuje JSON roadmapu
        2. FileManager vytvoří soubory v Obsidian vaultu
        3. Aktualizuje se systémový stav

        Returns:
            Slovník s vygenerovanou roadmapou.

        Raises:
            RuntimeError: Pokud neexistuje aktivní session.
        """
        if self._planner is None:
            raise RuntimeError(
                "Žádná aktivní session. Spusť nejdřív 'py run.py learn'."
            )

        # 1. Generování JSON roadmapy přes Gemini API
        logger.info("Generuji roadmapu...")
        roadmap: dict[str, Any] = self._planner.generate_roadmap()
        topic = roadmap.get("topic", "Neznámé")
        logger.info("Roadmapa vygenerována: '%s'", topic)

        # 2. Vytvoření souborů ve vaultu
        created_files = self._file_manager.create_roadmap_structure(roadmap)
        logger.info(
            "Vytvořeno %d souborů pro roadmapu '%s'.",
            len(created_files),
            topic,
        )

        # 3. Aktualizace systémového stavu
        self._update_state(roadmap)

        return roadmap

    def _update_state(self, roadmap: dict[str, Any]) -> None:
        """Aktualizuje state.json s informacemi o nové roadmapě."""
        state_file = SYSTEM_PATH / "state.json"

        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            logger.warning("state.json poškozený nebo chybí, vytvářím nový.")
            state = {
                "version": "0.1.0",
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
