from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_ai import Agent, ModelSettings

from src.agents.hh.response.answer_bank import HhAnswerBankEntry
from src.agents.hh.response.interaction.prompt import (
    QUESTION_ANSWER_INSTRUCTIONS,
    build_question_answer_prompt,
)
from src.agents.llm import build_openrouter_model
from src.config import Settings


class HhQuestionAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(pattern=r"^q[1-9][0-9]*$")
    question: str | None = None
    answer: str
    can_answer: bool
    reason: str | None = None
    answer_bank_title: str | None = None

    @field_validator("question_id", "question", "answer", "reason", "answer_bank_title")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = "\n".join(line.strip() for line in value.strip().splitlines())
        return "\n".join(line for line in normalized.splitlines() if line)

    @model_validator(mode="after")
    def validate_answer(self) -> HhQuestionAnswer:
        if self.can_answer and not self.answer:
            raise ValueError("answer is required when can_answer is true")
        if not self.can_answer and not self.reason:
            raise ValueError("reason is required when can_answer is false")
        return self


class HhQuestionAnswers(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[HhQuestionAnswer] = Field(min_length=1)


class HhQuestionAnswerGenerator(Protocol):
    async def generate(
        self,
        *,
        resume_text: str,
        vacancy_text: str,
        questions: list[str | dict[str, Any]],
    ) -> HhQuestionAnswers: ...


class LlmHhQuestionAnswerGenerator:
    def __init__(
        self,
        settings: Settings,
        *,
        answer_bank: list[HhAnswerBankEntry] | None = None,
        answer_bank_path: Path | None = None,
    ) -> None:
        self._agent = Agent[None, HhQuestionAnswers](
            build_openrouter_model(settings),
            output_type=HhQuestionAnswers,
            instructions=QUESTION_ANSWER_INSTRUCTIONS,
            model_settings=ModelSettings(
                temperature=0,
                max_tokens=settings.agent_max_output_tokens,
            ),
        )
        self._timeout_seconds = settings.agent_request_timeout_seconds
        self._answer_bank = answer_bank or []
        self._answer_bank_path = answer_bank_path

    async def generate(
        self,
        *,
        resume_text: str,
        vacancy_text: str,
        questions: list[str | dict[str, Any]],
    ) -> HhQuestionAnswers:
        prompt = build_question_answer_prompt(
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answer_bank=self._answer_bank,
            answer_bank_path=self._answer_bank_path,
        )
        result = await asyncio.wait_for(
            self._agent.run(prompt),
            timeout=self._timeout_seconds,
        )
        output = result.output
        if isinstance(output, HhQuestionAnswers):
            return output
        return HhQuestionAnswers.model_validate(output)


def build_hh_question_answer_generator(
    settings: Settings,
    *,
    answer_bank: list[HhAnswerBankEntry] | None = None,
) -> HhQuestionAnswerGenerator:
    return LlmHhQuestionAnswerGenerator(
        settings,
        answer_bank=answer_bank,
        answer_bank_path=settings.hh_answers_bank_path,
    )
