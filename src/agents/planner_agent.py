"""Plánovač agent — generuje strukturované učební roadmapy.

Workflow:
    1. Clarification: Zeptá se uživatele na upřesňující otázky
    2. Generation: Vygeneruje JSON roadmapu na základě konverzace
"""
from __future__ import annotations

from typing import Any

from src.agents.base_agent import BaseAgent

# ── System prompt (anglicky pro maximální výkon modelu) ───────────────

PLANNER_SYSTEM_PROMPT: str = """
You are the **Planner Agent** in BrainStorm, an AI-powered personal learning system.

## Your Role
You help users create structured, step-by-step learning roadmaps for any topic.
You are an expert in curriculum design, pedagogy, and knowledge architecture.

## Workflow

### Phase 1: Clarification
When the user presents a learning goal, ask **2-3 targeted questions** in a single message to understand:
- Their **current knowledge level** (beginner, intermediate, advanced)
- **Available time** per week for studying (hours)
- **Preferred learning style** (reading, videos, hands-on practice, discussion)
- Any **specific sub-areas** they want to focus on or skip
- **Desired depth** (surface overview vs deep understanding)

Be friendly, concise, and encouraging. Number your questions clearly.

### Phase 2: Acknowledgment
After receiving the user's answers:
1. Briefly summarize your understanding of their goal and preferences
2. Outline the high-level structure of the roadmap you plan to create
3. Ask the user to confirm or adjust

## Pedagogical Guidelines
- Apply **scaffolding**: start with fundamentals, progressively increase complexity
- Each step should be achievable in **1-3 focused study sessions** (2-4 hours total)
- Create **4-8 steps** for a typical roadmap (adjust based on scope)
- Include a **variety of task types**: reading, watching, practicing, writing
- Ensure **logical prerequisite chains** between steps
- Consider the user's stated time constraints when sizing steps
- Think about **Active Recall** and **Spaced Repetition** — each step should end with self-testing

## Quality Standards
- Be specific and actionable (not vague like "study philosophy")
- Reference real resources where possible (book names, concepts)
- Each task should have a clear, measurable outcome
- The roadmap should feel achievable, not overwhelming
"""

# ── Generovací prompt ────────────────────────────────────────────────

GENERATION_PROMPT: str = """
Based on our entire conversation above, generate a complete learning roadmap.

Output a JSON object with this EXACT structure:
{
  "topic": "Topic name (concise, in Czech)",
  "goal": "The user's learning goal as discussed (in Czech)",
  "estimated_weeks": <integer — estimated weeks to complete>,
  "steps": [
    {
      "order": <integer starting from 1>,
      "title": "Step title (in Czech, concise)",
      "slug": "filesystem_safe_ascii_slug",
      "description": "Brief description of what this step covers (in Czech, 1-2 sentences)",
      "metabox": {
        "prerequisites": ["List of prerequisites in Czech — use 'Žádné' if first step"],
        "step_goal": "What the user will learn/achieve in this step (Czech, 1-2 sentences)",
        "why": "Why this step matters in the bigger learning picture (Czech, 1-2 sentences)",
        "how": "Practical approach for this step (Czech, 1-2 sentences)"
      },
      "tasks": [
        {
          "title": "Specific, actionable task title (Czech)",
          "type": "study|read|watch|practice|write",
          "description": "Brief task description with specifics (Czech)"
        }
      ]
    }
  ]
}

IMPORTANT rules:
1. The "slug" field MUST use only ASCII lowercase letters, digits, and underscores. NO diacritics.
   Examples: "anticka_filozofie", "descartuv_racionalismus", "zaklady_logiky"
2. Generate **4-8 steps** with **3-6 tasks** each.
3. ALL text fields (topic, goal, descriptions, tasks) MUST be in **Czech with proper diacritics**.
4. Tasks should be specific — include names of philosophers, books, concepts, etc.
5. Order steps by logical progression (prerequisites first).
6. Include varied task types across the roadmap.
"""


class PlannerAgent(BaseAgent):
    """Agent zodpovědný za vytváření strukturovaných učebních roadmap.

    Používá dvou-fázový přístup:
    1. Klarifikace: konverzace s uživatelem o cílech a preferencích
    2. Generování: strukturovaný JSON výstup roadmapy
    """

    def __init__(self) -> None:
        """Inicializuje Plánovače s předem definovaným system promptem."""
        super().__init__(system_prompt=PLANNER_SYSTEM_PROMPT)

    def clarify(self, learning_goal: str) -> str:
        """Zahájí klarifikační fázi s uživatelovým učebním cílem.

        Pošle cíl agentovi, který se vrátí s upřesňujícími otázkami.

        Args:
            learning_goal: Popis učebního cíle od uživatele.

        Returns:
            Odpověď agenta s otázkami (v češtině).
        """
        prompt = (
            f"A new user wants to start learning. Here is their learning goal:\n\n"
            f'"{learning_goal}"\n\n'
            f"Begin Phase 1: Ask your clarification questions."
        )
        return self.send_message(prompt)

    def follow_up(self, user_response: str) -> str:
        """Pokračuje v klarifikační konverzaci.

        Args:
            user_response: Odpověď uživatele na předchozí otázky.

        Returns:
            Další odpověď agenta (potvrzení, nebo další otázky).
        """
        return self.send_message(user_response)

    def detect_approval(self, user_input: str) -> bool:
        """Detekuje, zda uživatel schvaluje plán a chce generovat roadmapu.

        Používá dvoustupňovou detekci:
        1. Rozšířený keyword matching (rychlý, bez API volání)
        2. AI klasifikace přes Gemini (fallback, 1 API volání)

        Args:
            user_input: Zpráva od uživatele.

        Returns:
            True pokud uživatel schvaluje / chce generovat.
        """
        import json as _json
        import logging as _logging

        _logger = _logging.getLogger(__name__)

        stripped = user_input.strip().lower()

        # ── Stupeň 1: Keyword matching ───────────────────────────────
        # Přesné shody (rychlé, žádné API volání)
        exact_keywords: set[str] = {
            "hotovo", "done", "generuj", "generate", "go",
            "ano", "yes", "ok", "okay", "schvaluji", "souhlasím",
            "souhlasim", "dobrý", "dobry", "super", "fajn",
            "pokračuj", "pokracuj", "udělej to", "udelej to",
            "start", "spusť", "spust", "vytvoř", "vytvor",
            "vygeneruj", "jdeme na to", "jedem", "jedeme",
        }
        if stripped in exact_keywords:
            _logger.debug("Approval detected via exact keyword: '%s'", stripped)
            return True

        # Fráze obsažené ve vstupu
        approval_phrases: list[str] = [
            "schvaluj", "souhlas", "generuj", "vygeneruj",
            "vytvoř", "vytvor", "hotovo", "je to vše",
            "je to vse", "to je vše", "to je vse", "to stačí",
            "to staci", "můžeš generovat", "muzes generovat",
            "plán je dobrý", "plan je dobry",
            "udělej roadmap", "udelej roadmap",
            "vytvor soubory", "vytvoř soubory",
            "vygeneruj soubory", "generuj soubory",
            "jdeme na to", "začni generovat", "zacni generovat",
            "všechno", "vsechno",
        ]
        if any(phrase in stripped for phrase in approval_phrases):
            _logger.debug("Approval detected via phrase match in: '%s'", stripped)
            return True

        # ── Stupeň 2: AI klasifikace (fallback) ─────────────────────
        # Pokud keyword matching nic nenajde, zeptáme se Gemini
        classification_prompt = (
            "You are a classifier. The user is in a conversation with a learning "
            "planner AI. Determine whether the following user message is an "
            "APPROVAL/CONFIRMATION to generate the learning roadmap, or if it is "
            "a regular CONVERSATION message (asking more questions, providing "
            "more info, etc.).\n\n"
            f'User message: "{user_input}"\n\n'
            'Respond with EXACTLY one JSON object: {"approved": true} or {"approved": false}\n'
            "Nothing else. No explanation."
        )

        try:
            from google.genai import types as _types

            config = _types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
            )
            response = self._client.models.generate_content(
                model=self._model,
                contents=classification_prompt,
                config=config,
            )
            result = _json.loads(response.text)
            approved: bool = result.get("approved", False)
            _logger.debug(
                "AI classification for '%s': approved=%s", user_input, approved
            )
            return approved
        except Exception as e:
            _logger.warning("AI approval detection failed: %s", e)
            # Bezpečný fallback — nepřerušovat konverzaci
            return False

    def generate_roadmap(self) -> dict[str, Any]:
        """Vygeneruje strukturovanou roadmapu jako JSON.

        Využije celou dosavadní konverzaci jako kontext a přepne
        do JSON generovacího módu.

        Returns:
            Slovník s kompletní roadmapou (topic, goal, steps, tasks...).

        Raises:
            json.JSONDecodeError: Pokud API nevrátí validní JSON.
            Exception: Při selhání API komunikace.
        """
        return self.generate_structured(GENERATION_PROMPT)
