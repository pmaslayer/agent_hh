# ruff: noqa: E501
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_ai import Agent, ModelSettings

from src.agents.hh.answer_bank import HhAnswerBankEntry
from src.agents.hh.models import HhCollectionPolicy
from src.agents.hh.response_debug import save_hh_question_answer_debug_artifact
from src.agents.hh.response_question_controls import (
    HhRadioQuestionGroup,
    _format_radio_question,
    _matching_option_locator,
    build_question_field_diagnostics,
    find_exact_question_text_fields_without_visibility,
    find_question_text_fields,
    find_radio_question_groups,
    find_visible_questions,
    has_unsupported_required_question_controls,
    has_visible_radio_question_controls,
)
from src.agents.hh.response_question_log import record_hh_response_questions
from src.agents.hh.response_question_prompt import (
    QUESTION_ANSWER_INSTRUCTIONS,
    build_question_answer_prompt,
)
from src.agents.hh.response_report import HhResponseItem
from src.agents.llm import build_openrouter_model
from src.browser.human_behavior import HumanBehavior
from src.config import Settings

QUESTION_ANSWER_FAILURE_REASON = (
    "\u043d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c "
    "\u0441\u0433\u0435\u043d\u0435\u0440\u0438\u0440\u043e\u0432\u0430\u0442\u044c "
    "\u0447\u0435\u0441\u0442\u043d\u044b\u0435 \u043e\u0442\u0432\u0435\u0442\u044b "
    "\u043d\u0430 \u0432\u043e\u043f\u0440\u043e\u0441\u044b \u0440\u0430\u0431\u043e\u0442\u043e\u0434\u0430\u0442\u0435\u043b\u044f"
)
QUESTION_TEXT_FIELD_MISMATCH_REASON = (
    "\u0447\u0438\u0441\u043b\u043e \u0432\u043e\u043f\u0440\u043e\u0441\u043e\u0432 "
    "\u0438 \u0442\u0435\u043a\u0441\u0442\u043e\u0432\u044b\u0445 \u043f\u043e\u043b\u0435\u0439 "
    "\u0444\u043e\u0440\u043c\u044b HH \u043d\u0435 \u0441\u043e\u0432\u043f\u0430\u043b\u043e"
)
QUESTION_OPTION_MISMATCH_REASON = (
    "\u0432\u044b\u0431\u0440\u0430\u043d\u043d\u044b\u0439 LLM \u0432\u0430\u0440\u0438\u0430\u043d\u0442 "
    "\u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d \u0432 \u0444\u043e\u0440\u043c\u0435 HH"
)
UNSUPPORTED_QUESTION_FORM_REASON = (
    "\u0444\u043e\u0440\u043c\u0430 HH \u0441\u043e\u0434\u0435\u0440\u0436\u0438\u0442 "
    "\u043d\u0435\u0442\u0435\u043a\u0441\u0442\u043e\u0432\u044b\u0435 "
    "\u043e\u0431\u044f\u0437\u0430\u0442\u0435\u043b\u044c\u043d\u044b\u0435 "
    "\u044d\u043b\u0435\u043c\u0435\u043d\u0442\u044b"
)


class HhQuestionAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1)
    answer: str = ""
    can_answer: bool = True
    reason: str | None = None
    answer_bank_title: str | None = None

    @field_validator("question", "answer", "reason", "answer_bank_title")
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
        questions: list[str],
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
        questions: list[str],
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


async def fill_question_answer_form(
    *,
    page: Any,
    url: str,
    resume_text: str | None,
    vacancy_text: str | None,
    question_answer_generator: HhQuestionAnswerGenerator | None,
    debug_dir: Path | None,
    collection_policy: HhCollectionPolicy | None = None,
    timeout_ms: int = 30_000,
) -> HhResponseItem | None:
    questions = await find_visible_questions(page)
    if not questions:
        return None

    fields = await find_question_text_fields(page)
    if len(fields) != len(questions):
        exact_fields = await find_exact_question_text_fields_without_visibility(page)
        if len(exact_fields) == len(questions):
            fields = exact_fields
    radio_groups = await find_radio_question_groups(page)
    await record_hh_response_questions(
        url=url,
        questions=questions,
        text_field_count=len(fields),
        radio_groups=radio_groups,
    )
    has_radio_questions = bool(radio_groups)
    has_text_questions = bool(fields)
    if not has_radio_questions and await has_visible_radio_question_controls(page):
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=UNSUPPORTED_QUESTION_FORM_REASON,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", UNSUPPORTED_QUESTION_FORM_REASON)
    if await has_unsupported_required_question_controls(page):
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=UNSUPPORTED_QUESTION_FORM_REASON,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", UNSUPPORTED_QUESTION_FORM_REASON)
    if has_radio_questions and has_text_questions:
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=UNSUPPORTED_QUESTION_FORM_REASON,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", UNSUPPORTED_QUESTION_FORM_REASON)
    if has_radio_questions:
        if len(radio_groups) != len(questions):
            await _save_question_debug(
                url=url,
                resume_text=resume_text,
                vacancy_text=vacancy_text,
                questions=questions,
                answers=None,
                reason=QUESTION_TEXT_FIELD_MISMATCH_REASON,
                debug_dir=debug_dir,
                details=await build_question_field_diagnostics(page),
            )
            return HhResponseItem(url, "skipped", QUESTION_TEXT_FIELD_MISMATCH_REASON)
        return await _fill_radio_question_form(
            page=page,
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            question_answer_generator=question_answer_generator,
            debug_dir=debug_dir,
            radio_groups=radio_groups,
            collection_policy=collection_policy or HhCollectionPolicy(),
            timeout_ms=timeout_ms,
        )
    if len(questions) != len(fields):
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=QUESTION_TEXT_FIELD_MISMATCH_REASON,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", QUESTION_TEXT_FIELD_MISMATCH_REASON)
    if question_answer_generator is None or resume_text is None or vacancy_text is None:
        return HhResponseItem(url, "skipped", QUESTION_ANSWER_FAILURE_REASON)

    try:
        generated = await question_answer_generator.generate(
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
        )
    except Exception:  # noqa: BLE001
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=QUESTION_ANSWER_FAILURE_REASON,
            debug_dir=debug_dir,
        )
        return HhResponseItem(url, "skipped", QUESTION_ANSWER_FAILURE_REASON)

    if len(generated.answers) != len(questions) or any(
        not answer.can_answer for answer in generated.answers
    ):
        reason = _first_unanswered_reason(generated) or QUESTION_ANSWER_FAILURE_REASON
        uncovered_questions = _uncovered_questions(generated)
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
            answer_bank_path=_generator_answer_bank_path(question_answer_generator),
        )
        return HhResponseItem(
            url,
            "skipped",
            reason,
            uncovered_questions=tuple(uncovered_questions),
        )

    try:
        for field, answer in zip(fields, generated.answers, strict=True):
            await HumanBehavior(collection_policy or HhCollectionPolicy()).fill_text(
                page, field, answer.answer, timeout_ms
            )
    except Exception:  # noqa: BLE001
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=generated,
            reason=QUESTION_TEXT_FIELD_MISMATCH_REASON,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", QUESTION_TEXT_FIELD_MISMATCH_REASON)
    await _save_question_debug(
        url=url,
        resume_text=resume_text,
        vacancy_text=vacancy_text,
        questions=questions,
        answers=generated,
        reason="\u043e\u0442\u0432\u0435\u0442\u044b \u043d\u0430 \u0432\u043e\u043f\u0440\u043e\u0441\u044b HH \u0441\u0433\u0435\u043d\u0435\u0440\u0438\u0440\u043e\u0432\u0430\u043d\u044b",
        debug_dir=debug_dir,
    )
    return None


async def _fill_radio_question_form(
    *,
    page: Any,
    url: str,
    resume_text: str | None,
    vacancy_text: str | None,
    question_answer_generator: HhQuestionAnswerGenerator | None,
    debug_dir: Path | None,
    radio_groups: list[HhRadioQuestionGroup],
    collection_policy: HhCollectionPolicy,
    timeout_ms: int,
) -> HhResponseItem | None:
    if question_answer_generator is None or resume_text is None or vacancy_text is None:
        return HhResponseItem(url, "skipped", QUESTION_ANSWER_FAILURE_REASON)

    prompt_questions = [_format_radio_question(group) for group in radio_groups]
    try:
        generated = await question_answer_generator.generate(
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
        )
    except Exception:  # noqa: BLE001
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=None,
            reason=QUESTION_ANSWER_FAILURE_REASON,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", QUESTION_ANSWER_FAILURE_REASON)

    if len(generated.answers) != len(radio_groups) or any(
        not answer.can_answer for answer in generated.answers
    ):
        reason = _first_unanswered_reason(generated) or QUESTION_ANSWER_FAILURE_REASON
        uncovered_questions = _uncovered_questions(generated)
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
            answer_bank_path=_generator_answer_bank_path(question_answer_generator),
        )
        return HhResponseItem(
            url,
            "skipped",
            reason,
            uncovered_questions=tuple(uncovered_questions),
        )

    selected_locators: list[Any] = []
    for group, answer in zip(radio_groups, generated.answers, strict=True):
        locator = _matching_option_locator(group, answer.answer)
        if locator is None:
            await _save_question_debug(
                url=url,
                resume_text=resume_text,
                vacancy_text=vacancy_text,
                questions=prompt_questions,
                answers=generated,
                reason=QUESTION_OPTION_MISMATCH_REASON,
                debug_dir=debug_dir,
                details=await build_question_field_diagnostics(page),
            )
            return HhResponseItem(url, "skipped", QUESTION_OPTION_MISMATCH_REASON)
        selected_locators.append(locator)

    try:
        for locator in selected_locators:
            await HumanBehavior(collection_policy).click(page, locator, timeout_ms)
    except Exception:  # noqa: BLE001
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=generated,
            reason=QUESTION_OPTION_MISMATCH_REASON,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", QUESTION_OPTION_MISMATCH_REASON)

    await _save_question_debug(
        url=url,
        resume_text=resume_text,
        vacancy_text=vacancy_text,
        questions=prompt_questions,
        answers=generated,
        reason="\u043e\u0442\u0432\u0435\u0442\u044b \u043d\u0430 radio-\u0432\u043e\u043f\u0440\u043e\u0441\u044b HH \u0432\u044b\u0431\u0440\u0430\u043d\u044b",
        debug_dir=debug_dir,
        details=await build_question_field_diagnostics(page),
    )
    return None


async def _save_question_debug(
    *,
    url: str,
    resume_text: str | None,
    vacancy_text: str | None,
    questions: list[str],
    answers: HhQuestionAnswers | None,
    reason: str,
    debug_dir: Path | None,
    details: list[str] | None = None,
    answer_bank_path: Path | str | None = None,
) -> None:
    if debug_dir is None:
        return
    await save_hh_question_answer_debug_artifact(
        url=url,
        resume_text=resume_text or "",
        vacancy_text=vacancy_text or "",
        questions=questions,
        answers=[answer.answer for answer in answers.answers] if answers is not None else [],
        reason=reason,
        root_dir=debug_dir,
        details=_question_debug_details(answers, details, answer_bank_path),
    )


def _question_debug_details(
    answers: HhQuestionAnswers | None,
    details: list[str] | None,
    answer_bank_path: Path | str | None = None,
) -> list[str]:
    lines = list(details or [])
    lines.extend(["", f"answer_bank_path: {answer_bank_path or 'hh-answers.md'}"])
    if answers is None:
        return lines

    selected = [
        f"{answer.question}: {answer.answer_bank_title}"
        for answer in answers.answers
        if answer.can_answer and answer.answer_bank_title
    ]
    uncovered = [answer.question for answer in answers.answers if not answer.can_answer]
    if selected:
        lines.extend(["", "answer_bank_selected:", *[f"- {line}" for line in selected]])
    if uncovered:
        lines.extend(["", "answer_bank_uncovered_questions:", *[f"- {line}" for line in uncovered]])
    return lines


def _uncovered_questions(answers: HhQuestionAnswers) -> list[str]:
    return [answer.question for answer in answers.answers if not answer.can_answer]


def _generator_answer_bank_path(
    question_answer_generator: HhQuestionAnswerGenerator,
) -> Path | str | None:
    return getattr(question_answer_generator, "_answer_bank_path", None)


def _first_unanswered_reason(answers: HhQuestionAnswers) -> str | None:
    reasons = [
        answer.reason for answer in answers.answers if not answer.can_answer and answer.reason
    ]
    if not reasons:
        return None
    return "; ".join(reasons)
