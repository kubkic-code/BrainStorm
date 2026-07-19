"""Základní třída pro AI agenty — wrapper nad Gemini API.

Poskytuje:
- Chat mód (konverzační, stavový)
- Strukturované generování (JSON výstup) s kontextem i bez
- Automatický retry s exponenciálním backoffem
- Vynucení české odpovědi
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable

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

# Jazykový požadavek přidávaný ke každému system promptu
_CZECH_LANGUAGE_SUFFIX: str = (
    "\n\n## Language Requirement\n"
    "CRITICAL: You MUST respond in Czech (čeština). "
    "Internal reasoning can be in any language, but ALL output "
    "that the user sees MUST be written in Czech. "
    "Use proper Czech grammar with diacritics (háčky, čárky) "
    "and natural Czech phrasing."
)


class BaseAgent:
    """Abstraktní základ pro všechny BrainStorm AI agenty.

    Zapouzdřuje Gemini API a poskytuje tři metody komunikace:

    1. ``send_message()`` — konverzační chat s udržováním kontextu
    2. ``generate_structured()`` — JSON generování s konverzačním kontextem
    3. ``generate_json()`` — bezstavové JSON generování (bez historie)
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

    def _build_system_prompt(
        self,
        override: str | None = None,
    ) -> str:
        """Sestaví plný system prompt s jazykovým požadavkem.

        Args:
            override: Pokud zadán, použije se místo výchozího promptu.

        Returns:
            Kompletní system prompt s jazykovým požadavkem.
        """
        base = override if override is not None else self._base_system_prompt
        return base + _CZECH_LANGUAGE_SUFFIX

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

    def _retry_call(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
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
            return self._clean_and_parse_json(response.text)

        result: dict[str, Any] = self._retry_call(_do_generate)

        # Zaznamenat do historie
        self._history.append({"role": "user", "content": prompt})
        self._history.append({
            "role": "model",
            "content": json.dumps(result, ensure_ascii=False),
        })

        return result

    def generate_json(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
    ) -> dict[str, Any]:
        """Bezstavové generování strukturovaného JSON výstupu.

        Na rozdíl od generate_structured():
        - Nepoužívá historii konverzace
        - Umožňuje přepsat system prompt pro každé volání
        - Vhodné pro nezávislá, jednorázová generování

        Args:
            prompt: Instrukce pro generování JSON výstupu.
            system_prompt: Volitelný system prompt (přepíše výchozí).

        Returns:
            Parsovaný JSON slovník.

        Raises:
            json.JSONDecodeError: Pokud API nevrátí validní JSON.
            Exception: Při selhání API komunikace.
        """
        config = types.GenerateContentConfig(
            system_instruction=self._build_system_prompt(system_prompt),
            response_mime_type="application/json",
            temperature=AGENT_TEMPERATURE,
        )

        def _do_generate() -> dict[str, Any]:
            response = self._client.models.generate_content(
                model=self._model,
                contents=prompt,
                config=config,
            )
            return self._clean_and_parse_json(response.text)

        return self._retry_call(_do_generate)

    def reset(self) -> None:
        """Resetuje konverzaci a chat session."""
        self._chat = None
        self._history.clear()
        logger.debug("Agent reset.")

    @property
    def history(self) -> list[dict[str, str]]:
        """Vrátí kopii konverzační historie."""
        return self._history.copy()

    def _clean_and_parse_json(self, text: str) -> dict[str, Any]:
        """Vyčistí Markdown formátování a další texty okolo JSONu a parsuje jej."""
        text = text.strip()
        
        # Odstranění markdown bloků
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            text = "\n".join(lines).strip()
            
        # Nalezení prvního a posledního znaku slovníku/pole
        start_idx = -1
        for i, c in enumerate(text):
            if c in "{[":
                start_idx = i
                break
                
        end_idx = -1
        for i in range(len(text) - 1, -1, -1):
            if text[i] in "}]":
                end_idx = i
                break
                
        if start_idx != -1 and end_idx != -1 and end_idx >= start_idx:
            text = text[start_idx:end_idx+1]
            
        return json.loads(text)
