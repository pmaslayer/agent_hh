from __future__ import annotations

import asyncio
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_ai import Agent, ModelSettings

from src.agents.llm import build_openrouter_model
from src.config import Settings

COVER_LETTER_INSTRUCTIONS = """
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


class HhCoverLetter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)

    @field_validator("text")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        normalized = "\n".join(line.strip() for line in value.strip().splitlines())
        normalized = "\n".join(line for line in normalized.splitlines() if line)
        if not normalized:
            raise ValueError("cover letter text is empty")
        return normalized


class HhCoverLetterGenerator(Protocol):
    async def generate(self, *, resume_text: str, vacancy_text: str) -> HhCoverLetter: ...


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

    async def generate(self, *, resume_text: str, vacancy_text: str) -> HhCoverLetter:
        prompt = build_cover_letter_prompt(resume_text=resume_text, vacancy_text=vacancy_text)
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


def build_cover_letter_prompt(*, resume_text: str, vacancy_text: str) -> str:
    return "\n\n".join(
        [
            "Резюме кандидата:",
            resume_text.strip(),
            "Текст вакансии:",
            vacancy_text.strip(),
        ]
    )
