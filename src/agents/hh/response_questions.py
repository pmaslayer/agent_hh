# ruff: noqa: E501
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_ai import Agent, ModelSettings

from src.agents.hh.answer_bank import HhAnswerBankEntry
from src.agents.hh.models import HhCollectionPolicy
from src.agents.hh.response_checkbox import fill_checkbox_question_form
from src.agents.hh.response_question_controls import (
    HhRadioQuestionGroup,
    build_question_field_diagnostics,
    find_checkbox_question_groups,
    find_exact_question_text_fields_without_visibility,
    find_question_text_fields,
    find_radio_question_groups,
    find_unsupported_required_question_controls,
    find_visible_questions,
    has_visible_checkbox_question_controls,
    has_visible_radio_question_controls,
)
from src.agents.hh.response_question_helpers import (
    first_unanswered_reason as _first_unanswered_reason,
)
from src.agents.hh.response_question_helpers import (
    generator_answer_bank_path as _generator_answer_bank_path,
)
from src.agents.hh.response_question_helpers import (
    uncovered_questions as _uncovered_questions,
)
from src.agents.hh.response_question_log import record_hh_response_questions
from src.agents.hh.response_question_option_forms import (
    fill_mixed_question_form as _fill_mixed_question_form,
)
from src.agents.hh.response_question_option_forms import (
    fill_radio_question_form as _fill_radio_question_form,
)
from src.agents.hh.response_question_option_forms import (
    save_question_debug as _save_question_debug,
)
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
    checkbox_groups = await find_checkbox_question_groups(page)
    await record_hh_response_questions(
        url=url,
        questions=questions,
        text_field_count=len(fields),
        radio_groups=radio_groups,
        checkbox_groups=checkbox_groups,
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
    if not checkbox_groups and await has_visible_checkbox_question_controls(page):
        reason = f"{UNSUPPORTED_QUESTION_FORM_REASON}: не удалось связать флажок с вопросом"
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)
    unsupported_controls = await find_unsupported_required_question_controls(page)
    if unsupported_controls:
        reason = f"{UNSUPPORTED_QUESTION_FORM_REASON}: {', '.join(unsupported_controls)}"
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)
    if (has_radio_questions or checkbox_groups) and has_text_questions:
        return await _fill_mixed_question_form(
            page=page,
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            question_answer_generator=question_answer_generator,
            debug_dir=debug_dir,
            questions=questions,
            fields=fields,
            radio_groups=radio_groups,
            checkbox_groups=checkbox_groups,
            collection_policy=collection_policy or HhCollectionPolicy(),
            timeout_ms=timeout_ms,
        )
    if checkbox_groups and not radio_groups and not has_text_questions:
        if len(checkbox_groups) != len(questions):
            reason = _field_mismatch_reason(
                len(questions), len(fields), len(radio_groups), len(checkbox_groups)
            )
            return HhResponseItem(url, "skipped", reason)
        return await fill_checkbox_question_form(
            page=page,
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            question_answer_generator=question_answer_generator,
            debug_dir=debug_dir,
            groups=checkbox_groups,
            collection_policy=collection_policy or HhCollectionPolicy(),
            timeout_ms=timeout_ms,
        )
    if has_radio_questions:
        if len(radio_groups) != len(questions):
            reason = _field_mismatch_reason(
                len(questions), len(fields), len(radio_groups), len(checkbox_groups)
            )
            await _save_question_debug(
                url=url,
                resume_text=resume_text,
                vacancy_text=vacancy_text,
                questions=questions,
                answers=None,
                reason=reason,
                debug_dir=debug_dir,
                details=await build_question_field_diagnostics(page),
            )
            return HhResponseItem(url, "skipped", reason)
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
        reason = _field_mismatch_reason(
            len(questions), len(fields), len(radio_groups), len(checkbox_groups)
        )
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)
    if question_answer_generator is None or resume_text is None or vacancy_text is None:
        return HhResponseItem(url, "skipped", QUESTION_ANSWER_FAILURE_REASON)

    try:
        generated = await question_answer_generator.generate(
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
        )
    except Exception as exc:  # noqa: BLE001
        reason = _question_generation_failure_reason(exc)
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=reason,
            debug_dir=debug_dir,
        )
        return HhResponseItem(url, "skipped", reason)

    if not _answers_match_questions(generated, questions):
        reason = _answer_id_mismatch_reason(generated, len(questions))
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
        )
        return HhResponseItem(url, "skipped", reason)

    if any(not answer.can_answer for answer in generated.answers):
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
    if not _answers_match_questions(generated, questions):
        reason = "ответы модели не совпали с порядком вопросов формы HH"
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
        )
        return HhResponseItem(url, "skipped", reason)

    try:
        answers_by_id = _answers_by_id(generated)
        for index, field in enumerate(fields, start=1):
            answer = answers_by_id[f"q{index}"]
            await HumanBehavior(collection_policy or HhCollectionPolicy()).fill_text(
                page, field, answer.answer, timeout_ms
            )
    except Exception:  # noqa: BLE001
        reason = "не удалось заполнить одно из текстовых полей формы HH"
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)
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


def _normalize_question(value: str) -> str:
    return " ".join(value.casefold().split())


def _answers_match_questions(answers: HhQuestionAnswers, questions: list[str]) -> bool:
    """????????? ID ??????? ? ????????? ?? ? ??????? ???????? ?????."""
    expected = {f"q{index}" for index in range(1, len(questions) + 1)}
    received = [answer.question_id for answer in answers.answers]
    if len(received) != len(expected) or set(received) != expected:
        return False
    answers.answers.sort(key=lambda answer: int(answer.question_id[1:]))
    return True


def _answers_by_id(answers: HhQuestionAnswers) -> dict[str, HhQuestionAnswer]:
    return {answer.question_id: answer for answer in answers.answers}


def _answer_id_mismatch_reason(answers: HhQuestionAnswers, question_count: int) -> str:
    expected = {f"q{index}" for index in range(1, question_count + 1)}
    received = [answer.question_id for answer in answers.answers]
    duplicates = sorted({item for item in received if received.count(item) > 1})
    unknown = sorted(set(received) - expected)
    missing = sorted(expected - set(received))
    if duplicates:
        return f"\u043f\u043e\u0432\u0442\u043e\u0440\u044f\u044e\u0442\u0441\u044f ID \u0432\u043e\u043f\u0440\u043e\u0441\u043e\u0432: {', '.join(duplicates)}"
    if unknown:
        return f"\u043d\u0435\u0438\u0437\u0432\u0435\u0441\u0442\u043d\u044b\u0435 ID \u0432\u043e\u043f\u0440\u043e\u0441\u043e\u0432: {', '.join(unknown)}"
    if missing:
        return f"\u0432 \u043e\u0442\u0432\u0435\u0442\u0435 \u043c\u043e\u0434\u0435\u043b\u0438 \u043e\u0442\u0441\u0443\u0442\u0441\u0442\u0432\u0443\u044e\u0442 ID \u0432\u043e\u043f\u0440\u043e\u0441\u043e\u0432: {', '.join(missing)}"
    return "\u0447\u0438\u0441\u043b\u043e \u043e\u0442\u0432\u0435\u0442\u043e\u0432 \u043c\u043e\u0434\u0435\u043b\u0438 \u043d\u0435 \u0441\u043e\u0432\u043f\u0430\u043b\u043e \u0441 \u0447\u0438\u0441\u043b\u043e\u043c \u0432\u043e\u043f\u0440\u043e\u0441\u043e\u0432 \u0444\u043e\u0440\u043c\u044b HH"


def _field_mismatch_reason(
    question_count: int,
    text_field_count: int,
    radio_group_count: int,
    checkbox_group_count: int,
) -> str:
    return (
        f"{QUESTION_TEXT_FIELD_MISMATCH_REASON}: вопросов — {question_count}, "
        f"текстовых полей — {text_field_count}, "
        f"групп переключателей — {radio_group_count}, "
        f"групп флажков — {checkbox_group_count}"
    )


def _option_mismatch_item(url: str, group: HhRadioQuestionGroup) -> HhResponseItem:
    options = "; ".join(group.options)
    reason = (
        f"{QUESTION_OPTION_MISMATCH_REASON}: "
        f"\u0432\u043e\u043f\u0440\u043e\u0441 \u00ab{group.question}\u00bb. "
        f"\u0412\u0430\u0440\u0438\u0430\u043d\u0442\u044b: {options}"
    )
    return HhResponseItem(url, "skipped", reason)


def _question_generation_failure_reason(exc: Exception) -> str:
    if isinstance(exc, TimeoutError):
        return f"{QUESTION_ANSWER_FAILURE_REASON}: превышено время ожидания"
    return f"{QUESTION_ANSWER_FAILURE_REASON} ({type(exc).__name__})"
