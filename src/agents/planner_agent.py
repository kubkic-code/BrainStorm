"""Plánovač agent — generuje strukturované učební roadmapy.

Workflow (v2.0):
    1. Questions: Generuje sadu interaktivních otázek pro upřesnění cíle
    2. Roadmap: Generuje hlavní roadmapu s kroky a úkoly
    3. Subtask Details: Generuje detailní obsah, kvízy a zdroje pro každý úkol
"""
from __future__ import annotations

import logging
from typing import Any

from src.agents.base_agent import BaseAgent
from src.config import (
    MAX_STEPS,
    MAX_TASKS_PER_STEP,
    QUIZ_QUICK_COUNT,
    QUIZ_OPEN_COUNT,
)

logger = logging.getLogger(__name__)

# ── System prompty (anglicky pro maximální výkon modelu) ──────────────

QUESTIONS_SYSTEM_PROMPT: str = """
You are the **Planner Agent** in BrainStorm, an AI-powered personal learning system.
You are an expert in curriculum design, pedagogy, and knowledge architecture.

Your task is to generate a set of clarification questions to understand a user's
learning goal before creating a roadmap.

## Output Format
You MUST output a JSON object with key "questions" containing an array of question objects.

Each question object MUST have:
- "id": unique string identifier (e.g. "knowledge_level", "topic_focus_1")
- "text": the question text (MUST be in Czech with proper diacritics)
- "type": one of "select", "multiselect", or "text"
- "choices": array of choice strings (required for select/multiselect, empty array for text)
- "is_required": boolean
- "depends_on": null, or an object {"question_id": "id", "answer_contains": "value"}

## Mandatory Fixed Questions (always include these FIRST, in this order):

1. id="knowledge_level", type="select"
   Question: "Jaká je tvoje aktuální úroveň znalostí v tomto tématu?"
   Choices: ["Úplný začátečník — nikdy jsem se tím nezabýval/a",
             "Mám základní přehled — znám pár pojmů",
             "Středně pokročilý — mám praktické zkušenosti",
             "Pokročilý — chci se jen doladit"]

2. id="time_per_week", type="select"
   Question: "Kolik času týdně chceš studiu věnovat?"
   Choices: ["1–2 hodiny týdně", "3–5 hodin týdně",
             "5–10 hodin týdně", "10+ hodin týdně"]

3. id="learning_style", type="multiselect"
   Question: "Jaký styl učení ti vyhovuje? (Vyber všechny, co ti sedí)"
   Choices: ["Čtení článků a knih", "Sledování videí",
             "Praktické cvičení a projekty", "Diskuze a debaty",
             "Psaní poznámek a shrnutí"]

4. id="depth", type="select"
   Question: "Jak hluboko chceš do tématu jít?"
   Choices: ["Rychlý přehled (povrchový — vědět, o čem to je)",
             "Solidní základ (70 % znalostí — umět o tom mluvit)",
             "Hluboké porozumění (expert — umět to učit druhé)"]

## Dynamic Questions (generate 2-4 based on the topic):
After the 4 fixed questions, generate 2-4 additional questions that are
SPECIFIC to the user's learning goal. These should ask about:
- Specific sub-areas of interest within the topic
- Prior experience with related topics
- Specific goals or use cases (why they want to learn this)
- Any topics to explicitly skip or focus on

Dynamic questions should use "select" or "multiselect" type with
topic-relevant choices.

## Rules:
- Total: 6-8 questions
- All text MUST be in Czech with proper diacritics
- Choices should be concise but informative
- Make dynamic questions genuinely useful for tailoring the roadmap
"""

QUESTIONS_PROMPT_TEMPLATE: str = """
The user wants to learn the following:

"{goal}"

Generate the clarification questions according to your instructions.
Output a JSON object: {{"questions": [...]}}
"""

# ── Roadmap generation ────────────────────────────────────────────────

ROADMAP_SYSTEM_PROMPT: str = f"""
You are the **Planner Agent** in BrainStorm, an AI-powered personal learning system.
You are an expert in curriculum design, pedagogy, and knowledge architecture.

Your task is to generate a structured learning roadmap based on the user's goal
and their answers to clarification questions.

## Output Format
Output a single JSON object with this EXACT structure:
{{
  "topic": "Topic name (concise, in Czech)",
  "goal": "The user's learning goal as refined by their answers (in Czech)",
  "estimated_weeks": <integer>,
  "steps": [
    {{
      "order": <integer starting from 1>,
      "title": "Step title (in Czech, concise)",
      "slug": "filesystem_safe_ascii_slug",
      "description": "Brief description (in Czech, 1-2 sentences)",
      "metabox": {{
        "prerequisites": ["List of prerequisites in Czech"],
        "step_goal": "What the user will learn (Czech, 1-2 sentences)",
        "why": "Why this step matters (Czech, 1-2 sentences)",
        "how": "Practical approach (Czech, 1-2 sentences)"
      }},
      "tasks": [
        {{
          "title": "Specific, actionable task title (Czech)",
          "slug": "filesystem_safe_ascii_slug_for_task",
          "type": "study|read|watch|practice|write",
          "description": "Brief task description with specifics (Czech)",
          "estimated_minutes": <integer>
        }}
      ]
    }}
  ]
}}

## Rules:
1. "slug" fields MUST use only ASCII lowercase letters, digits, and underscores.
   NO diacritics. Examples: "anticka_filozofie", "zaklady_logiky"
2. Generate **4-{MAX_STEPS} steps** with **3-{MAX_TASKS_PER_STEP} tasks** each.
3. ALL text fields MUST be in **Czech with proper diacritics**.
4. Tasks should be specific — include names, books, concepts, etc.
5. Order steps by logical progression (prerequisites first).
6. Include varied task types across the roadmap.
7. Consider the user's stated time constraints and depth preference.
8. Each task slug must be UNIQUE across the entire roadmap.
9. Task slugs should be SEMANTIC — reflecting the content (e.g. "toulminuv_model"),
   NOT generic (e.g. "task_1").
"""

ROADMAP_PROMPT_TEMPLATE: str = """
The user's learning goal: "{goal}"

The user answered these clarification questions:
{answers_text}

Based on these answers, generate a complete learning roadmap.
"""

# ── Subtask detail generation ─────────────────────────────────────────

SUBTASK_SYSTEM_PROMPT: str = f"""
You are the **Content Generator** in BrainStorm, an AI-powered personal learning system.
You are an expert educator who creates detailed, actionable learning content.

Your task is to generate detailed learning content for a single study task
within a larger learning roadmap.

## Output Format
Output a single JSON object with this EXACT structure:
{{
  "learning_content": "Detailed step-by-step learning guide (Czech, 200-400 words, using Markdown formatting with headers, lists, bold text)",
  "search_terms": [
    {{
      "type": "youtube|book|article|course",
      "query": "Specific search query or resource name (Czech or English as appropriate)"
    }}
  ],
  "key_concepts": [
    {{
      "term": "Key term or concept name (Czech)",
      "definition": "Brief, clear definition (Czech, 1-2 sentences)"
    }}
  ],
  "quiz": {{
    "quick_questions": [
      {{
        "question": "Question text (Czech)",
        "choices": ["Choice A", "Choice B", "Choice C", "Choice D"],
        "correct_index": <0-based index of correct answer>,
        "explanation": "Brief explanation why this is correct (Czech)"
      }}
    ],
    "open_question": {{
      "question": "A deep, thought-provoking question (Czech). Frame it as: 'Explain X as if I were 10 years old' or similar.",
      "model_answer": "A model answer written in simple, accessible language (Czech, 100-200 words)"
    }}
  }},
  "notebooklm_instructions": "Step-by-step instructions for the user to manually set up and use Google NotebookLM for this topic (Czech, Markdown formatted with numbered list)"
}}

## Quiz Rules:
1. Generate EXACTLY {QUIZ_QUICK_COUNT} quick questions (multiple choice with 4 options each).
2. Generate EXACTLY {QUIZ_OPEN_COUNT} open question in "Explain like I'm 10" style.
3. Quick questions should test factual recall and understanding.
4. The open question should test deep understanding and ability to explain.
5. All answers must be accurate and explanations clear.
6. Mix question types: some factual, some conceptual, some application-based.

## Content Rules:
1. learning_content should be a practical, actionable guide — not just theory.
2. search_terms should reference REAL, findable resources (actual book names, actual YouTube search terms).
3. key_concepts should cover 4-8 essential terms for this task.
4. notebooklm_instructions should tell the user exactly what to upload and what questions to ask.
5. ALL text MUST be in Czech with proper diacritics.
"""

SUBTASK_PROMPT_TEMPLATE: str = """
Topic: "{topic}"
Step {step_order}: "{step_title}"
Task {task_order}: "{task_title}"
Task description: "{task_description}"
Task type: {task_type}

User context:
- Knowledge level: {knowledge_level}
- Learning style: {learning_style}
- Depth: {depth}

Generate the detailed learning content for this specific task.
"""


class PlannerAgent(BaseAgent):
    """Agent zodpovědný za vytváření strukturovaných učebních roadmap.

    Používá tří-fázový přístup:
    1. Otázky: generování interaktivních klarifikačních otázek
    2. Roadmapa: generování strukturované roadmapy na základě odpovědí
    3. Detaily: generování detailního obsahu pro každý úkol
    """

    def __init__(self) -> None:
        """Inicializuje Plánovače s výchozím system promptem."""
        super().__init__(system_prompt=QUESTIONS_SYSTEM_PROMPT)

    def generate_questions(self, goal: str) -> list[dict[str, Any]]:
        """Vygeneruje sadu klarifikačních otázek pro učební cíl.

        Vrátí mix pevných otázek (úroveň, čas, styl, hloubka)
        a dynamických otázek specifických pro dané téma.

        Args:
            goal: Učební cíl od uživatele.

        Returns:
            Seznam otázek, každá se strukturou:
            {id, text, type, choices, is_required, depends_on}.
        """
        prompt = QUESTIONS_PROMPT_TEMPLATE.format(goal=goal)
        result = self.generate_json(
            prompt,
            system_prompt=QUESTIONS_SYSTEM_PROMPT,
        )
        questions: list[dict[str, Any]] = result.get("questions", [])
        logger.info("Vygenerováno %d otázek pro cíl: '%s'", len(questions), goal)
        return questions

    def generate_roadmap(
        self,
        goal: str,
        answers: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Vygeneruje strukturovanou roadmapu na základě cíle a odpovědí.

        Args:
            goal: Učební cíl od uživatele.
            answers: Seznam odpovědí ve formátu
                     [{question_id, question_text, answer}, ...].

        Returns:
            Slovník s kompletní roadmapou (topic, goal, steps, tasks).
        """
        # Formátování odpovědí do textu pro prompt
        answers_lines: list[str] = []
        for ans in answers:
            q_text: str = ans.get("question_text", "?")
            a_text: str = ans.get("answer", "—")
            answers_lines.append(f"- {q_text}\n  Odpověď: {a_text}")
        answers_text = "\n".join(answers_lines)

        prompt = ROADMAP_PROMPT_TEMPLATE.format(
            goal=goal,
            answers_text=answers_text,
        )
        roadmap: dict[str, Any] = self.generate_json(
            prompt,
            system_prompt=ROADMAP_SYSTEM_PROMPT,
        )
        topic = roadmap.get("topic", "Neznámé")
        steps_count = len(roadmap.get("steps", []))
        logger.info(
            "Roadmapa vygenerována: '%s' (%d kroků)",
            topic,
            steps_count,
        )
        return roadmap

    def generate_subtask_detail(
        self,
        topic: str,
        step: dict[str, Any],
        task: dict[str, Any],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        """Vygeneruje detailní obsah pro jeden sub-task.

        Args:
            topic: Název tématu.
            step: Slovník s daty kroku (order, title).
            task: Slovník s daty úkolu (title, slug, type, description).
            context: Kontext uživatele (knowledge_level, learning_style, depth).

        Returns:
            Slovník s detaily: learning_content, search_terms,
            key_concepts, quiz, notebooklm_instructions.
        """
        prompt = SUBTASK_PROMPT_TEMPLATE.format(
            topic=topic,
            step_order=step.get("order", 0),
            step_title=step.get("title", ""),
            task_order=task.get("order", 0) if "order" in task else 1,
            task_title=task.get("title", ""),
            task_description=task.get("description", ""),
            task_type=task.get("type", "study"),
            knowledge_level=context.get("knowledge_level", "neuvedeno"),
            learning_style=context.get("learning_style", "neuvedeno"),
            depth=context.get("depth", "neuvedeno"),
        )

        try:
            detail: dict[str, Any] = self.generate_json(
                prompt,
                system_prompt=SUBTASK_SYSTEM_PROMPT,
            )
            logger.debug(
                "Detail vygenerován pro '%s'",
                task.get("title", "?"),
            )
            return detail
        except Exception as e:
            logger.error(
                "Selhalo generování detailu pro '%s': %s",
                task.get("title", "?"),
                e,
            )
            # Fallback — úkol bude mít prázdný obsah, ale nespadne
            return {
                "learning_content": (
                    "⚠️ Automatické generování detailů selhalo. "
                    "Zkus spustit `py run.py learn` znovu, nebo si obsah doplň ručně."
                ),
                "search_terms": [],
                "key_concepts": [],
                "quiz": {
                    "quick_questions": [],
                    "open_question": {
                        "question": "",
                        "model_answer": "",
                    },
                },
                "notebooklm_instructions": "",
            }
