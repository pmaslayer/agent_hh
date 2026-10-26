# ruff: noqa: E501
from __future__ import annotations

from pathlib import Path

import pytest
from src.agents.hh.response.answer_bank import HhAnswerBankEntry
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow
from src.agents.hh.response_questions import (
    HhQuestionAnswer,
    HhQuestionAnswers,
    build_question_answer_prompt,
)

from tests.agents.test_hh_response import FakeResponseRunner
from tests.agents.test_hh_response_questions import (
    CONFIRM_SELECTOR,
    FakeQuestionAnswerGenerator,
    _question_page,
    _write_report_and_resume,
)

GITHUB_QUESTION = "\u041f\u0440\u0438\u0448\u043b\u0438\u0442\u0435 GitHub"
GITHUB_TITLE = "GitHub \u0437\u0430\u043a\u0440\u044b\u0442\u044b\u0439"
GITHUB_ANSWER = "GitHub \u0437\u0430\u043a\u0440\u044b\u0442\u044b\u0439, \u043f\u0443\u0431\u043b\u0438\u0447\u043d\u043e\u0439 \u0441\u0441\u044b\u043b\u043a\u0438 \u043d\u0435\u0442."
GITHUB_REASON = "\u043d\u0435\u0442 \u043e\u0442\u0432\u0435\u0442\u0430 \u0432 hh-answers.md \u0434\u043b\u044f \u0432\u043e\u043f\u0440\u043e\u0441\u0430: \u041f\u0440\u0438\u0448\u043b\u0438\u0442\u0435 GitHub"


def test_build_question_answer_prompt_includes_answer_bank_rules() -> None:
    prompt = build_question_answer_prompt(
        resume_text="Python developer",
        vacancy_text="Python vacancy",
        questions=[GITHUB_QUESTION],
        answer_bank=[
            HhAnswerBankEntry(
                title=GITHUB_TITLE,
                phrases=("github", "\u0433\u0438\u0442\u0445\u0430\u0431"),
                answer=GITHUB_ANSWER,
            )
        ],
        answer_bank_path=Path("custom-hh-answers.md"),
    )

    assert (
        "\u0411\u0430\u043d\u043a \u0443\u0442\u0432\u0435\u0440\u0436\u0434\u0451\u043d\u043d\u044b\u0445 \u043e\u0442\u0432\u0435\u0442\u043e\u0432 HH:"
        in prompt
    )
    assert f"title: {GITHUB_TITLE}" in prompt
    assert "phrases: github, \u0433\u0438\u0442\u0445\u0430\u0431" in prompt
    assert GITHUB_ANSWER in prompt
    assert "answer_bank_title" in prompt
    assert "custom-hh-answers.md" in prompt


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_uncovered_answer_bank_question(
    tmp_path: Path,
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page(GITHUB_QUESTION, question_count=1)
    generated = HhQuestionAnswers(
        answers=[
            HhQuestionAnswer(
                question_id="q1",
                question=GITHUB_QUESTION,
                answer="",
                can_answer=False,
                reason=GITHUB_REASON,
            )
        ]
    )
    generator = FakeQuestionAnswerGenerator(generated)
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        response_debug_enabled=True,
        response_debug_dir=tmp_path / "hh-debug",
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert GITHUB_REASON in result
    assert "Debug:" in result
    assert (
        "\u041d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d \u043e\u0442\u0432\u0435\u0442 \u043d\u0438 \u0432 \u0440\u0435\u0437\u044e\u043c\u0435, \u043d\u0438 \u0432 hh-answers.md "
        f"\u0434\u043b\u044f \u0432\u043e\u043f\u0440\u043e\u0441\u043e\u0432: {GITHUB_QUESTION}"
    ) in result
    assert not any(
        action == ("click", CONFIRM_SELECTOR, {"timeout": 12_000}) for action in page.actions
    )
    debug_files = list((tmp_path / "hh-debug" / "responses").glob("*/hh-questions-input.txt"))
    assert len(debug_files) == 1
    debug_text = debug_files[0].read_text(encoding="utf-8")
    assert "answer_bank_path: hh-answers.md" in debug_text
    assert "answer_bank_uncovered_questions:" in debug_text
    assert f"- {GITHUB_QUESTION}" in debug_text


@pytest.mark.asyncio
async def test_hh_response_workflow_saves_selected_answer_bank_card_to_debug(
    tmp_path: Path,
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page(GITHUB_QUESTION, question_count=1)
    generated = HhQuestionAnswers(
        answers=[
            HhQuestionAnswer(
                question_id="q1",
                question=GITHUB_QUESTION,
                answer=GITHUB_ANSWER,
                can_answer=True,
                answer_bank_title=GITHUB_TITLE,
            )
        ]
    )
    generator = FakeQuestionAnswerGenerator(generated)
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        response_debug_enabled=True,
        response_debug_dir=tmp_path / "hh-debug",
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result
    debug_files = list((tmp_path / "hh-debug" / "responses").glob("*/hh-questions-input.txt"))
    debug_text = debug_files[0].read_text(encoding="utf-8")
    assert "answer_bank_selected:" in debug_text
    assert f"- {GITHUB_QUESTION}: {GITHUB_TITLE}" in debug_text
