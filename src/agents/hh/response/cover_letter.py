from __future__ import annotations

import asyncio
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_ai import Agent, ModelSettings

from src.agents.llm import build_openrouter_model
from src.config import Settings

COVER_LETTER_INSTRUCTIONS = (
    """
Ты помогаешь написать сопроводительное письмо для отклика на вакансию HH.
Верни только структурированный ответ с полем text.
Не выводи reasoning, thinking, markdown или пояснения вне финального структурированного ответа.

Правила письма:
- Пиши по-русски, если вакансия на русском.
- Пиши коротко: примерно 3-6 предложений.
- Используй только резюме кандидата и текст вакансии.
- Не выдумывай опыт, проекты, компании, цифры и технологии, которых нет в резюме.
- Если в вакансии есть явная просьба вроде "при отклике напишите ...", ответь на неё внутри письма.
- Не добавляй тему письма, markdown, подпись с телефоном/email, если их нет в резюме.
""".strip()
    + """

Дополнительные требования к отклику:
- Найди явные требования к отклику: обязательные слова и фразы, а также вопросы работодателя.
  Запрошенные слова включай в письмо точно, без изменения формы.
- На вопросы из описания отвечай в письме, если для них нет отдельных полей формы HH.
  Вопросы из переданных полей оставь отдельному обработчику и не дублируй в письме.
- Если обязательный вопрос требует личного факта, которого нет в резюме или вакансии,
  добавь точную формулировку вопроса в unanswered_questions. Не угадывай ответ.
  Необязательные пожелания и просьбы о ключевых словах не включай.
"""
)


class HhCoverLetter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    unanswered_questions: list[str] = Field(default_factory=list)

    @field_validator("text")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        normalized = "\n".join(line.strip() for line in value.strip().splitlines())
        normalized = "\n".join(line for line in normalized.splitlines() if line)
        if not normalized:
            raise ValueError("cover letter text is empty")
        return normalized


class HhCoverLetterGenerator(Protocol):
    async def generate(
        self, *, resume_text: str, vacancy_text: str, form_questions: list[str] | None = None
    ) -> HhCoverLetter: ...


class LlmHhCoverLetterGenerator:
    def __init__(self, settings: Settings) -> None:
        self._agent = Agent[None, HhCoverLetter](
            build_openrouter_model(settings),
            output_type=HhCoverLetter,
            instructions=COVER_LETTER_INSTRUCTIONS,
            model_settings=ModelSettings(
                temperature=0,
                max_tokens=settings.agent_max_output_tokens,
            ),
        )
        self._timeout_seconds = settings.agent_request_timeout_seconds

    async def generate(
        self, *, resume_text: str, vacancy_text: str, form_questions: list[str] | None = None
    ) -> HhCoverLetter:
        prompt = build_cover_letter_prompt(
            resume_text=resume_text, vacancy_text=vacancy_text, form_questions=form_questions or []
        )
        result = await asyncio.wait_for(
            self._agent.run(prompt),
            timeout=self._timeout_seconds,
        )
        output = result.output
        if isinstance(output, HhCoverLetter):
            return output
        return HhCoverLetter.model_validate(output)


def build_hh_cover_letter_generator(settings: Settings) -> HhCoverLetterGenerator:
    return LlmHhCoverLetterGenerator(settings)


def build_cover_letter_prompt(
    *, resume_text: str, vacancy_text: str, form_questions: list[str] | None = None
) -> str:
    parts = [
        (
            "\u0420\u0435\u0437\u044e\u043c\u0435 "
            "\u043a\u0430\u043d\u0434\u0438\u0434\u0430\u0442\u0430:"
        ),
        resume_text.strip(),
        "\u0422\u0435\u043a\u0441\u0442 \u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0438:",
        vacancy_text.strip(),
    ]
    if form_questions:
        parts.extend(
            [
                (
                    "\u0412\u043e\u043f\u0440\u043e\u0441\u044b \u0444\u043e\u0440\u043c\u044b HH "
                    "(\u043e\u0442\u0432\u0435\u0442\u044b "
                    "\u0432\u043d\u043e\u0441\u0438\u0442\u044c "
                    "\u0432 \u043e\u0442\u0434\u0435\u043b\u044c\u043d\u044b\u0435 "
                    "\u043f\u043e\u043b\u044f):"
                ),
                "\n".join(f"- {question}" for question in form_questions),
            ]
        )
    return "\n\n".join(parts)
