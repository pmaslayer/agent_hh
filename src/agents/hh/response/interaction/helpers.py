# ruff: noqa: E501
from __future__ import annotations

from pathlib import Path
from typing import Any

from src.agents.hh.reports.public import HhResponseItem
from src.agents.hh.response.interaction.models import HhQuestionAnswer, HhQuestionAnswers
from src.agents.hh.response.interaction.question_controls import HhRadioQuestionGroup


def question_debug_details(
    answers: Any, details: list[str] | None, answer_bank_path: Path | str | None = None
) -> list[str]:
    lines = list(details or [])
    lines.extend(["", f"answer_bank_path: {answer_bank_path or 'hh-answers.md'}"])
    if answers is None:
        return lines
    lines.extend(
        [
            "",
            "answer_question_ids:",
            *[
                f"- {answer.question_id}: question={answer.question}; "
                f"can_answer={answer.can_answer}; reason={answer.reason or ''}"
                for answer in answers.answers
            ],
        ]
    )
    selected = [
        f"{a.question}: {a.answer_bank_title}"
        for a in answers.answers
        if a.can_answer and a.answer_bank_title
    ]
    uncovered = [a.question for a in answers.answers if not a.can_answer]
    if selected:
        lines.extend(["", "answer_bank_selected:", *[f"- {line}" for line in selected]])
    if uncovered:
        lines.extend(["", "answer_bank_uncovered_questions:", *[f"- {line}" for line in uncovered]])
    return lines


def _uncovered_questions(answers: Any) -> list[str]:
    return [
        answer.question or answer.question_id for answer in answers.answers if not answer.can_answer
    ]


def _generator_answer_bank_path(generator: Any) -> Path | str | None:
    return getattr(generator, "_answer_bank_path", None)


def _first_unanswered_reason(answers: Any) -> str | None:
    reasons = [a.reason for a in answers.answers if not a.can_answer and a.reason]
    return "; ".join(reasons) if reasons else None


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


first_unanswered_reason = _first_unanswered_reason
generator_answer_bank_path = _generator_answer_bank_path
uncovered_questions = _uncovered_questions
