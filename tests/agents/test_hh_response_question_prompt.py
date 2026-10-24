# ruff: noqa: E501
from src.agents.hh.response_questions import QUESTION_ANSWER_INSTRUCTIONS


def test_instructions_allow_solving_professional_tasks() -> None:
    assert (
        "\u043f\u0440\u043e\u0444\u0435\u0441\u0441\u0438\u043e\u043d\u0430\u043b\u044c\u043d\u044b\u0435, \u0442\u0435\u0445\u043d\u0438\u0447\u0435\u0441\u043a\u0438\u0435 \u0438 \u0441\u0438\u0442\u0443\u0430\u0446\u0438\u043e\u043d\u043d\u044b\u0435 \u0437\u0430\u0434\u0430\u043d\u0438\u044f \u0440\u0435\u0448\u0430\u0439 \u0441\u0430\u043c\u043e\u0441\u0442\u043e\u044f\u0442\u0435\u043b\u044c\u043d\u043e"
        in QUESTION_ANSWER_INSTRUCTIONS.lower()
    )
    assert "can_answer=false" in QUESTION_ANSWER_INSTRUCTIONS


def test_instructions_allow_contextual_motivation_drafts() -> None:
    assert (
        "\u043a\u0440\u0430\u0442\u043a\u0438\u0439 \u0447\u0435\u0440\u043d\u043e\u0432\u0438\u043a"
        in (QUESTION_ANSWER_INSTRUCTIONS)
    )
    assert (
        "\u043d\u0435 \u0432\u044b\u0442\u0435\u043a\u0430\u044e\u0442 \u0438\u0437 \u044d\u0442\u0438\u0445 \u043c\u0430\u0442\u0435\u0440\u0438\u0430\u043b\u043e\u0432"
        in QUESTION_ANSWER_INSTRUCTIONS
    )


def test_instructions_keep_personal_facts_grounded() -> None:
    assert "\u041d\u0435 \u0443\u0433\u0430\u0434\u044b\u0432\u0430\u0439" in (
        QUESTION_ANSWER_INSTRUCTIONS
    )
    assert (
        "\u043b\u0438\u0447\u043d\u044b\u0439 \u0444\u0430\u043a\u0442 \u043d\u0435\u043b\u044c\u0437\u044f \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0434\u0438\u0442\u044c"
        in QUESTION_ANSWER_INSTRUCTIONS
    )
    assert "\u0432\u0435\u0440\u043d\u0438 can_answer=false" in QUESTION_ANSWER_INSTRUCTIONS
