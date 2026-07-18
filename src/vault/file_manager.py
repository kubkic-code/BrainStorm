"""Správce souborů pro Obsidian vault.

Zodpovídá za:
- Vytváření adresářů a .md souborů
- Sanitizaci názvů (diakritika → ASCII)
- Orchestraci šablon do souborového systému
"""
from __future__ import annotations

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
    ) -> list[Path]:
        """Vytvoří kompletní adresářovou strukturu roadmapy.

        Pro každý krok (step) vytvoří:
        - Složku s prefixem pořadí (01_slug/)
        - metabox.md — kontext kroku
        - tasks.md — úkoly k odškrtnutí
        - notes/ — složka pro uživatelovy vlastní poznámky

        Args:
            roadmap: JSON slovník z PlannerAgent.generate_roadmap().

        Returns:
            Seznam cest ke všem vytvořeným souborům.
        """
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
    ) -> list[Path]:
        """Vytvoří adresář a soubory pro jeden krok roadmapy.

        Args:
            roadmap_dir: Cesta k nadřazené složce roadmapy.
            topic: Název tématu.
            step: Slovník s daty kroku (order, title, slug, metabox, tasks).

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
        tasks_content = self._templates.tasks(
            topic=topic,
            step_order=order,
            step_title=step["title"],
            tasks=step.get("tasks", []),
        )
        tasks_file = step_dir / "tasks.md"
        tasks_file.write_text(tasks_content, encoding="utf-8")
        created.append(tasks_file)
        logger.debug("  Vytvořen: %s", tasks_file.name)

        return created
