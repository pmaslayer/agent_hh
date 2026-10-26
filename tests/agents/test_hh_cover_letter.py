# ruff: noqa: E501
from __future__ import annotations

import pytest
from pydantic import ValidationError
from src.agents.hh.response.cover_letter import (
    COVER_LETTER_INSTRUCTIONS,
    HhCoverLetter,
    build_cover_letter_prompt,
)

RESUME_HEADER = (
    "\u0420\u0435\u0437\u044e\u043c\u0435 \u043a\u0430\u043d\u0434\u0438\u0434\u0430\u0442\u0430:"
)
VACANCY_HEADER = "\u0422\u0435\u043a\u0441\u0442 \u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0438:"
VACANCY_REQUEST = (
    "\u041f\u0440\u0438 \u043e\u0442\u043a\u043b\u0438\u043a\u0435 "
    "\u043d\u0430\u043f\u0438\u0448\u0438\u0442\u0435 \u0441\u043b\u043e\u0432\u043e AI"
)
DO_NOT_INVENT = (
    "\u041d\u0435 \u0432\u044b\u0434\u0443\u043c\u044b\u0432\u0430\u0439 \u043e\u043f\u044b\u0442"
)
NOT_IN_RESUME = "\u043a\u043e\u0442\u043e\u0440\u044b\u0445 \u043d\u0435\u0442 \u0432 \u0440\u0435\u0437\u044e\u043c\u0435"
REQUEST_MARKER = "\u043f\u0440\u0438 \u043e\u0442\u043a\u043b\u0438\u043a\u0435 \u043d\u0430\u043f\u0438\u0448\u0438\u0442\u0435"
ANSWER_INSIDE = (
    "\u043e\u0442\u0432\u0435\u0442\u044c \u043d\u0430 \u043d\u0435\u0451 "
    "\u0432\u043d\u0443\u0442\u0440\u0438 \u043f\u0438\u0441\u044c\u043c\u0430"
)


def test_build_cover_letter_prompt_keeps_resume_and_clean_vacancy_text() -> None:
    prompt = build_cover_letter_prompt(
        resume_text=" Python developer ",
        vacancy_text=f" {VACANCY_REQUEST} ",
    )

    assert prompt == (
        f"{RESUME_HEADER}\n\nPython developer\n\n{VACANCY_HEADER}\n\n{VACANCY_REQUEST}"
    )


def test_cover_letter_instructions_forbid_inventing_experience() -> None:
    assert DO_NOT_INVENT in COVER_LETTER_INSTRUCTIONS
    assert NOT_IN_RESUME in COVER_LETTER_INSTRUCTIONS


def test_cover_letter_instructions_handle_explicit_response_request() -> None:
    assert REQUEST_MARKER in COVER_LETTER_INSTRUCTIONS
    assert ANSWER_INSIDE in COVER_LETTER_INSTRUCTIONS


def test_cover_letter_rejects_empty_text() -> None:
    with pytest.raises(ValidationError):
        HhCoverLetter(text="   ")


def test_cover_letter_instructions_forbid_thinking_output() -> None:
    assert "thinking" in COVER_LETTER_INSTRUCTIONS
    assert "text" in COVER_LETTER_INSTRUCTIONS
