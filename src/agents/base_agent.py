"""Základní třída pro AI agenty — wrapper nad Gemini API.

Poskytuje:
- Chat mód (konverzační, stavový)
- Strukturované generování (JSON výstup)
- Automatický retry s exponenciálním backoffem
- Vynucení české odpovědi
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from google import genai
from google.genai import types

from src.config import (
    GEMINI_API_KEY,
    GEMINI_MODEL,
    MAX_RETRIES,
    RETRY_BASE_DELAY,
    AGENT_TEMPERATURE,
)

logger = logging.getLogger(__name__)


class BaseAgent:
    """Abstraktní základ pro všechny BrainStorm AI agenty.

    Zapouzdřuje Gemini API a poskytuje dvě metody komunikace:

    1. ``send_message()`` — konverzační chat s udržováním kontextu
    2. ``generate_structured()`` — jednorázové generování JSON výstupu
       s využitím dosavadní konverzace jako kontextu
    """

    def __init__(
        self,
        system_prompt: str,
        model: str = GEMINI_MODEL,
    ) -> None:
        """Inicializace agenta.

        Args:
            system_prompt: Systémový prompt definující roli a chování agenta.
            model: Název Gemini modelu (výchozí z config).

        Raises:
            ValueError: Pokud není nastaven GEMINI_API_KEY.
        """
        if not GEMINI_API_KEY:
            raise ValueError(
                "GEMINI_API_KEY není nastaven. "
                "Přidej ho do souboru .env ve formátu: GEMINI_API_KEY=tvůj_klíč"
            )

        self._client: genai.Client = genai.Client(api_key=GEMINI_API_KEY)
        self._model: str = model
        self._base_system_prompt: str = system_prompt
        self._chat: Any = None  # Gemini Chat objekt
        self._history: list[dict[str, str]] = []

    # ── System prompt ─────────────────────────────────────────────────

    def _build_system_prompt(self) -> str:
        """Sestaví plný system prompt s jazykovým požadavkem."""
        return (
            self._base_system_prompt
            + "\n\n## Language Requirement\n"
            "CRITICAL: You MUST respond in Czech (čeština). "
            "Internal reasoning can be in any language, but ALL output "
            "that the user sees MUST be written in Czech. "
            "Use proper Czech grammar with diacritics (háčky, čárky) "
            "and natural Czech phrasing."
        )

    # ── Chat management ──────────────────────────────────────────────

    def _init_chat(self) -> None:
        """Inicializuje novou chat session s Gemini."""
        self._chat = self._client.chats.create(
            model=self._model,
            config=types.GenerateContentConfig(
                system_instruction=self._build_system_prompt(),
                temperature=AGENT_TEMPERATURE,
            ),
        )
        logger.debug("Chat session initialized for model: %s", self._model)

    # ── Retry logika ─────────────────────────────────────────────────

    def _retry_call(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        """Spustí funkci s exponenciálním backoff retry.

        Args:
            fn: Funkce ke spuštění.
            *args, **kwargs: Argumenty pro funkci.

        Returns:
            Návratová hodnota funkce.

        Raises:
            Exception: Pokud všechny pokusy selžou (přeposílá poslední chybu).
        """
        last_error: Exception | None = None

        for attempt in range(MAX_RETRIES):
            try:
                return fn(*args, **kwargs)
            except Exception as e:
                last_error = e
                logger.warning(
                    "Pokus %d/%d selhal: %s",
                    attempt + 1,
                    MAX_RETRIES,
                    str(e),
                )
                if attempt < MAX_RETRIES - 1:
                    wait_time = RETRY_BASE_DELAY * (2 ** attempt)
                    logger.info("Zkouším znovu za %.1fs...", wait_time)
                    time.sleep(wait_time)

        logger.error("Všech %d pokusů selhalo.", MAX_RETRIES)
        raise last_error  # type: ignore[misc]

    # ── Veřejné metody ───────────────────────────────────────────────

    def send_message(self, user_input: str) -> str:
        """Pošle zprávu v konverzačním módu.

        Používá Gemini Chat API — udržuje kontext celé konverzace.

        Args:
            user_input: Zpráva od uživatele.

        Returns:
            Textová odpověď od AI agenta (v češtině).
        """
        if self._chat is None:
            self._init_chat()

        def _do_send() -> str:
            response = self._chat.send_message(user_input)
            return response.text

        text: str = self._retry_call(_do_send)

        # Uložení do paralelní historie (pro generate_structured)
        self._history.append({"role": "user", "content": user_input})
        self._history.append({"role": "model", "content": text})

        return text

    def generate_structured(self, prompt: str) -> dict[str, Any]:
        """Vygeneruje strukturovaný JSON výstup s konverzací jako kontextem.

        Na rozdíl od send_message() tato metoda:
        - Nevyužívá Chat API, ale jednorázový generate_content()
        - Vynucuje JSON výstup přes response_mime_type
        - Jako kontext použije celou dosavadní konverzaci (self._history)

        Args:
            prompt: Instrukce pro generování JSON výstupu.

        Returns:
            Parsovaný JSON slovník.
        """
        # Sestavení obsahu z historie konverzace
        contents: list[dict[str, Any]] = []
        for msg in self._history:
            contents.append({
                "role": msg["role"],
                "parts": [{"text": msg["content"]}],
            })

        # Přidání generovacího promptu
        contents.append({
            "role": "user",
            "parts": [{"text": prompt}],
        })

        config = types.GenerateContentConfig(
            system_instruction=self._build_system_prompt(),
            response_mime_type="application/json",
            temperature=AGENT_TEMPERATURE,
        )

        def _do_generate() -> dict[str, Any]:
            response = self._client.models.generate_content(
                model=self._model,
                contents=contents,
                config=config,
            )
            return json.loads(response.text)

        result: dict[str, Any] = self._retry_call(_do_generate)

        # Zaznamenat do historie
        self._history.append({"role": "user", "content": prompt})
        self._history.append({
            "role": "model",
            "content": json.dumps(result, ensure_ascii=False),
        })

        return result

    def reset(self) -> None:
        """Resetuje konverzaci a chat session."""
        self._chat = None
        self._history.clear()
        logger.debug("Agent reset.")

    @property
    def history(self) -> list[dict[str, str]]:
        """Vrátí kopii konverzační historie."""
        return self._history.copy()
