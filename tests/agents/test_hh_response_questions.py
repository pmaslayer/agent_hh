# ruff: noqa: E501
from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError
from src.agents.hh.response.interaction.helpers import uncovered_questions
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow
from src.agents.hh.response_questions import (
    QUESTION_ANSWER_INSTRUCTIONS,
    HhQuestionAnswer,
    HhQuestionAnswers,
    build_question_answer_prompt,
)
from src.agents.hh.shared.models import HhCollectionPolicy

from tests.agents.hh_cover_letter_helpers import FakeCoverLetterGenerator
from tests.agents.test_hh_response import FakeResponsePage, FakeResponseRunner

QUESTION_FORM_TEXT = (
    "\u041e\u0442\u0432\u0435\u0442\u044c\u0442\u0435 \u043d\u0430 "
    "\u0432\u043e\u043f\u0440\u043e\u0441\u044b "
    "\u041e\u0442\u043f\u0440\u0430\u0432\u0438\u0442\u044c "
    "\u043e\u0442\u043a\u043b\u0438\u043a"
)
RESPONSE_SENT_TEXT = (
    "\u041e\u0442\u043a\u043b\u0438\u043a \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d"
)
QUESTION_SELECTOR = '[data-qa="task-question"]'
QUESTION_FIELD_SELECTOR = 'textarea[data-qa*="task"]'
TASK_NAME_FIELD_SELECTOR = 'textarea[name^="task_"][name$="_text"]'
CONFIRM_SELECTOR = 'button[data-qa="vacancy-response-submit-popup"]'


class FakeQuestionAnswerGenerator:
    def __init__(
        self,
        answers: list[str] | HhQuestionAnswers | Exception,
    ) -> None:
        self.answers = answers
        self.calls: list[tuple[str, str, list[str | dict[str, object]]]] = []

    async def generate(
        self,
        *,
        resume_text: str,
        vacancy_text: str,
        questions: list[str | dict[str, object]],
    ) -> HhQuestionAnswers:
        self.calls.append((resume_text, vacancy_text, questions))
        if isinstance(self.answers, Exception):
            raise self.answers
        if isinstance(self.answers, HhQuestionAnswers):
            return self.answers
        return HhQuestionAnswers(
            answers=[
                HhQuestionAnswer(
                    question_id=(
                        str(question.get("question_id", f"q{index}"))
                        if isinstance(question, dict)
                        else f"q{index}"
                    ),
                    question=(
                        str(question.get("question", ""))
                        if isinstance(question, dict)
                        else question
                    ),
                    answer=answer,
                    can_answer=True,
                )
                for index, (question, answer) in enumerate(
                    zip(questions, self.answers, strict=True), start=1
                )
            ]
        )


def test_build_question_answer_prompt_keeps_resume_vacancy_and_questions() -> None:
    prompt = build_question_answer_prompt(
        resume_text=" Python developer ",
        vacancy_text=" AI vacancy ",
        questions=[" Why Python? ", "Why us?"],
    )

    assert (
        "\u0420\u0435\u0437\u044e\u043c\u0435 \u043a\u0430\u043d\u0434\u0438\u0434\u0430\u0442\u0430:\n\nPython developer"
        in prompt
    )
    assert (
        "\u0422\u0435\u043a\u0441\u0442 \u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0438:\n\nAI vacancy"
        in prompt
    )
    assert "1. Why Python?\n2. Why us?" in prompt


def test_question_answer_instructions_forbid_inventing_facts() -> None:
    assert (
        "\u041d\u0435 \u0432\u044b\u0434\u0443\u043c\u044b\u0432\u0430\u0439 \u043e\u043f\u044b\u0442"
        in QUESTION_ANSWER_INSTRUCTIONS
    )
    assert "can_answer=false" in QUESTION_ANSWER_INSTRUCTIONS

    assert "answers" in QUESTION_ANSWER_INSTRUCTIONS
    assert "question" in QUESTION_ANSWER_INSTRUCTIONS
    assert "answer" in QUESTION_ANSWER_INSTRUCTIONS
    assert "reason" in QUESTION_ANSWER_INSTRUCTIONS


def test_question_answer_instructions_allow_salary_range_from_vacancy() -> None:
    assert (
        "\u0444\u0438\u043d\u0430\u043d\u0441\u043e\u0432\u044b\u0435"
        in QUESTION_ANSWER_INSTRUCTIONS
    )
    assert (
        "\u0434\u0438\u0430\u043f\u0430\u0437\u043e\u043d \u0437\u0430\u0440\u043f\u043b\u0430\u0442\u044b"
        in QUESTION_ANSWER_INSTRUCTIONS
    )
    assert (
        "\u0442\u0435\u043a\u0441\u0442\u0430 \u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0438"
        in QUESTION_ANSWER_INSTRUCTIONS
    )


def test_question_answer_schema_rejects_unjustified_empty_answer() -> None:
    with pytest.raises(ValidationError):
        HhQuestionAnswer(question_id="q1", question="Why?", answer="")


def test_question_answer_schema_requires_answer_and_can_answer_fields() -> None:
    required = HhQuestionAnswer.model_json_schema()["required"]

    assert "answer" in required
    assert "can_answer" in required


def test_question_answer_schema_allows_explicit_unanswered_result() -> None:
    answer = HhQuestionAnswer(
        question_id="q1",
        question="Do you have a military ID?",
        answer="",
        can_answer=False,
        reason="The resume does not say.",
    )

    assert answer.can_answer is False


def test_uncovered_question_uses_id_when_model_omits_question_text() -> None:
    answers = HhQuestionAnswers(
        answers=[
            HhQuestionAnswer(
                question_id="q1",
                answer="",
                can_answer=False,
                reason="Нет подтверждённых данных.",
            )
        ]
    )

    assert uncovered_questions(answers) == ["q1"]


@pytest.mark.asyncio
async def test_hh_response_workflow_fills_one_text_question(tmp_path: Path) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page("Why Python?", question_count=1)
    generator = FakeQuestionAnswerGenerator(["I use Python in backend and AI automation."])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert (
        "fill",
        QUESTION_FIELD_SELECTOR,
        "I use Python in backend and AI automation.",
    ) in page.actions
    assert ("click", CONFIRM_SELECTOR, {"timeout": 12_000}) in page.actions
    assert generator.calls == [("Python developer", "Python backend developer", ["Why Python?"])]
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_does_not_treat_selected_resume_as_manual_step(
    tmp_path: Path,
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page("Salary expectations?", question_count=1)
    page.after_click_text = f"{QUESTION_FORM_TEXT} \u0420\u0435\u0437\u044e\u043c\u0435 \u0434\u043b\u044f \u043e\u0442\u043a\u043b\u0438\u043a\u0430 \u041c\u0435\u043d\u0435\u0434\u0436\u0435\u0440"
    generator = FakeQuestionAnswerGenerator(["Salary is negotiable."])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert ("fill", QUESTION_FIELD_SELECTOR, "Salary is negotiable.") in page.actions
    assert generator.calls == [
        ("Python developer", "Python backend developer", ["Salary expectations?"])
    ]
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_fills_task_named_text_fields(tmp_path: Path) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page(
        "Questions", question_count=2, field_count=2, field_selector=TASK_NAME_FIELD_SELECTOR
    )
    page.locator_texts[QUESTION_SELECTOR] = ["GitHub?", "Telegram?"]
    generator = FakeQuestionAnswerGenerator(["https://github.com/example", "@example"])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert ("fill", TASK_NAME_FIELD_SELECTOR, "https://github.com/example") in page.actions
    assert ("fill", f"{TASK_NAME_FIELD_SELECTOR} >> nth=1", "@example") in page.actions
    assert generator.calls[0][2] == ["GitHub?", "Telegram?"]
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_fills_task_named_fields_even_when_textarea_is_not_visible(
    tmp_path: Path,
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page(
        "Questions", question_count=2, field_count=2, field_selector=TASK_NAME_FIELD_SELECTOR
    )
    page.visible_selectors.discard(TASK_NAME_FIELD_SELECTOR)
    page.locator_texts[QUESTION_SELECTOR] = ["GitHub?", "Telegram?"]
    generator = FakeQuestionAnswerGenerator(["https://github.com/example", "@example"])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert ("fill", TASK_NAME_FIELD_SELECTOR, "https://github.com/example") in page.actions
    assert ("fill", f"{TASK_NAME_FIELD_SELECTOR} >> nth=1", "@example") in page.actions
    assert generator.calls[0][2] == ["GitHub?", "Telegram?"]
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_does_not_duplicate_task_named_fields(
    tmp_path: Path,
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page(
        "Salary expectations?", question_count=1, field_selector=TASK_NAME_FIELD_SELECTOR
    )
    page.visible_selectors.add(QUESTION_FIELD_SELECTOR)
    page.selector_counts[QUESTION_FIELD_SELECTOR] = 1
    salary_answer = "\u041e\u0440\u0438\u0435\u043d\u0442\u0438\u0440\u0443\u044e\u0441\u044c \u043d\u0430 250 000 \u0440\u0443\u0431\u043b\u0435\u0439."
    generator = FakeQuestionAnswerGenerator([salary_answer])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert (
        "fill",
        TASK_NAME_FIELD_SELECTOR,
        salary_answer,
    ) in page.actions
    assert not any(
        action == ("fill", QUESTION_FIELD_SELECTOR, salary_answer) for action in page.actions
    )
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_fills_multiple_text_questions_in_order(
    tmp_path: Path,
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page("Questions", question_count=2, field_count=2)
    page.locator_texts[QUESTION_SELECTOR] = ["Why Python?", "Why this role?"]
    generator = FakeQuestionAnswerGenerator(["Python answer", "Role answer"])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert ("fill", QUESTION_FIELD_SELECTOR, "Python answer") in page.actions
    assert ("fill", f"{QUESTION_FIELD_SELECTOR} >> nth=1", "Role answer") in page.actions
    assert generator.calls[0][2] == ["Why Python?", "Why this role?"]
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_fills_questions_and_cover_letter(tmp_path: Path) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page("Why Python?", question_count=1)
    page.after_click_text = (
        f"{QUESTION_FORM_TEXT} "
        "\u0421\u043e\u043f\u0440\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u044c\u043d\u043e\u0435 "
        "\u043f\u0438\u0441\u044c\u043c\u043e"
    )
    page.visible_selectors.add('textarea[data-qa*="letter"]')
    question_generator = FakeQuestionAnswerGenerator(["Question answer"])
    cover_generator = FakeCoverLetterGenerator("Cover letter")
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=question_generator,
        cover_letter_generator=cover_generator,
        resume_path=resume,
        collection_policy=HhCollectionPolicy(delay_min_ms=10, delay_max_ms=10),
    )

    result = await workflow.run(str(report))

    assert ("fill", QUESTION_FIELD_SELECTOR, "Question answer") in page.actions
    assert ("fill", 'textarea[data-qa*="letter"]', "Cover letter") in page.actions
    assert page.actions.count(("wait_for_timeout", 10)) == 10
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_does_not_send_when_question_llm_fails(tmp_path: Path) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page("Why Python?", question_count=1)
    generator = FakeQuestionAnswerGenerator(RuntimeError("bad llm"))
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert "- \u041f\u0440\u043e\u043f\u0443\u0449\u0435\u043d\u043e: 1" in result
    assert not any(
        action == ("click", CONFIRM_SELECTOR, {"timeout": 12_000}) for action in page.actions
    )


def _write_report_and_resume(tmp_path: Path) -> tuple[Path, Path]:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    return report, resume


def _question_page(
    question: str,
    *,
    question_count: int,
    field_count: int | None = None,
    field_selector: str = QUESTION_FIELD_SELECTOR,
) -> FakeResponsePage:
    page = FakeResponsePage(
        after_click_text=QUESTION_FORM_TEXT,
        after_confirm_text=RESPONSE_SENT_TEXT,
        clean_vacancy_text="Python backend developer",
    )
    page.visible_selectors.update({QUESTION_SELECTOR, field_selector, CONFIRM_SELECTOR})
    page.selector_counts[QUESTION_SELECTOR] = question_count
    page.selector_counts[field_selector] = field_count or question_count
    page.locator_texts[QUESTION_SELECTOR] = [question]
    return page
