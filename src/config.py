"""Centrální konfigurace pro BrainStorm.

Všechny cesty, API nastavení a konstanty na jednom místě.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Načtení .env souboru
load_dotenv()

# ── Cesty ──────────────────────────────────────────────────────────────
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
VAULT_PATH: Path = PROJECT_ROOT / "vault"
MATERIALS_PATH: Path = PROJECT_ROOT / "materials"
CHROMA_DB_PATH: Path = PROJECT_ROOT / "chroma_db"

# Podsložky vaultu
INBOX_PATH: Path = VAULT_PATH / "00_Inbox"
ROADMAPS_PATH: Path = VAULT_PATH / "01_Roadmaps"
KNOWLEDGE_PATH: Path = VAULT_PATH / "02_Knowledge"
REVIEWS_PATH: Path = VAULT_PATH / "03_Reviews"
DEBATES_PATH: Path = VAULT_PATH / "04_Debates"
SYSTEM_PATH: Path = VAULT_PATH / "_system"

# ── Gemini API ─────────────────────────────────────────────────────────
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL: str = "gemini-flash-latest"
GEMINI_EMBEDDING_MODEL: str = "text-embedding-004"

# ── Nastavení agentů ──────────────────────────────────────────────────
RESPONSE_LANGUAGE: str = "cs"  # čeština
MAX_RETRIES: int = 3
RETRY_BASE_DELAY: float = 2.0  # sekundy (exponenciální backoff)
AGENT_TEMPERATURE: float = 0.7

# ── Spaced Repetition (SM-2) ─────────────────────────────────────────
SR_INITIAL_INTERVAL: int = 1   # dny
SR_INITIAL_EASE: float = 2.5
SR_MIN_EASE: float = 1.3

# ── Metadata aplikace ────────────────────────────────────────────────
APP_NAME: str = "BrainStorm"
APP_VERSION: str = "0.1.0"
