from __future__ import annotations

from pathlib import Path
from typing import Any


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


def uncovered_questions(answers: Any) -> list[str]:
    return [
        answer.question or answer.question_id for answer in answers.answers if not answer.can_answer
    ]


def generator_answer_bank_path(generator: Any) -> Path | str | None:
    return getattr(generator, "_answer_bank_path", None)


def first_unanswered_reason(answers: Any) -> str | None:
    reasons = [a.reason for a in answers.answers if not a.can_answer and a.reason]
    return "; ".join(reasons) if reasons else None
