from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from src.agents.hh.response.interaction import log as response_question_log
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow
from src.agents.hh.response_questions import fill_question_answer_form

from tests.agents.test_hh_response import FakeResponsePage, FakeResponseRunner
from tests.agents.test_hh_response_questions import (
    CONFIRM_SELECTOR,
    QUESTION_FORM_TEXT,
    QUESTION_SELECTOR,
    FakeQuestionAnswerGenerator,
    _question_page,
    _write_report_and_resume,
)


@pytest.fixture
def question_log_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "logs" / "hh-response-questions.md"
    monkeypatch.setattr(response_question_log, "QUESTION_LOG_PATH", path)
    return path


@pytest.mark.asyncio
async def test_text_question_is_logged_without_answer_or_resume(
    tmp_path: Path, question_log_path: Path
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page("Why Python?", question_count=1)
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=FakeQuestionAnswerGenerator(["Private answer"]),
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    log = await asyncio.to_thread(question_log_path.read_text, encoding="utf-8")
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result
    assert "# Вопросы работодателей при отклике на HH" in log
    assert "## Форма от " in log
    assert "**Вакансия:** [Открыть на HH](https://hh.ru/vacancy/1)" in log
    assert "### Вопрос 1 · свободный ответ\n\nWhy Python?" in log
    assert "Private answer" not in log
    assert "Python developer" not in log


@pytest.mark.asyncio
async def test_radio_questions_are_logged_as_one_form(question_log_path: Path) -> None:
    page = FakeResponsePage(after_click_text=QUESTION_FORM_TEXT)
    page.visible_selectors.update(
        {
            QUESTION_SELECTOR,
            '[data-qa="task-body"]',
            '[data-qa="task-body"] >> nth=0 >> [data-qa="task-question"]',
            '[data-qa="task-body"] >> nth=0 >> [data-qa="cell-text-content"]',
            '[data-qa="task-body"] >> nth=1 >> [data-qa="task-question"]',
            '[data-qa="task-body"] >> nth=1 >> [data-qa="cell-text-content"]',
        }
    )
    page.selector_counts[QUESTION_SELECTOR] = 2
    page.selector_counts['[data-qa="task-body"]'] = 2
    page.locator_texts[QUESTION_SELECTOR] = ["First?", "Second?"]
    for index, question in enumerate(("First?", "Second?")):
        prefix = f'[data-qa="task-body"] >> nth={index}'
        page.selector_counts[f'{prefix} >> input[type="radio"]'] = 2
        page.selector_counts[f'{prefix} >> [data-qa="cell-text-content"]'] = 2
        page.locator_texts[f'{prefix} >> [data-qa="task-question"]'] = [question]
        page.locator_texts[f'{prefix} >> [data-qa="cell-text-content"]'] = ["Yes", "No"]

    result = await fill_question_answer_form(
        page=page,
        url="https://hh.ru/vacancy/2",
        resume_text=None,
        vacancy_text=None,
        question_answer_generator=None,
        debug_dir=None,
    )

    log = await asyncio.to_thread(question_log_path.read_text, encoding="utf-8")
    assert result is not None and result.status == "skipped"
    assert log.count("[Открыть на HH](https://hh.ru/vacancy/2)") == 1
    assert "### Вопрос 1 · выбор варианта\n\nFirst?" in log
    assert "### Вопрос 2 · выбор варианта\n\nSecond?" in log


@pytest.mark.asyncio
async def test_questions_remain_logged_after_skipped_response(question_log_path: Path) -> None:
    page = _question_page("Why Python?", question_count=1)

    result = await fill_question_answer_form(
        page=page,
        url="https://hh.ru/vacancy/3",
        resume_text=None,
        vacancy_text=None,
        question_answer_generator=None,
        debug_dir=None,
    )

    assert result is not None and result.status == "skipped"
    assert "### Вопрос 1 · свободный ответ\n\nWhy Python?" in await asyncio.to_thread(
        question_log_path.read_text, encoding="utf-8"
    )


@pytest.mark.asyncio
async def test_mismatched_fields_have_unknown_type(question_log_path: Path) -> None:
    page = _question_page("Questions", question_count=2, field_count=1)
    page.locator_texts[QUESTION_SELECTOR] = ["First?", "Second?"]

    await fill_question_answer_form(
        page=page,
        url="https://hh.ru/vacancy/4",
        resume_text=None,
        vacancy_text=None,
        question_answer_generator=None,
        debug_dir=None,
    )

    log = await asyncio.to_thread(question_log_path.read_text, encoding="utf-8")
    assert "### Вопрос 1 · неопределённый тип\n\nFirst?" in log
    assert "### Вопрос 2 · неопределённый тип\n\nSecond?" in log


@pytest.mark.asyncio
async def test_empty_form_does_not_create_log(question_log_path: Path) -> None:
    page = FakeResponsePage(after_click_text=QUESTION_FORM_TEXT)

    result = await fill_question_answer_form(
        page=page,
        url="https://hh.ru/vacancy/5",
        resume_text=None,
        vacancy_text=None,
        question_answer_generator=None,
        debug_dir=None,
    )

    assert result is None
    assert not await asyncio.to_thread(question_log_path.exists)


@pytest.mark.asyncio
async def test_unwritable_log_does_not_interrupt_response(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page("Why Python?", question_count=1)
    monkeypatch.setattr(response_question_log, "QUESTION_LOG_PATH", tmp_path)
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=FakeQuestionAnswerGenerator(["Answer"]),
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result
    assert ("click", CONFIRM_SELECTOR, {"timeout": 12_000}) in page.actions
    assert "Не удалось записать вопросы формы отклика HH" in caplog.text


@pytest.mark.asyncio
async def test_repeat_form_creates_a_new_entry(question_log_path: Path) -> None:
    page = _question_page("Why Python?", question_count=1)
    for _ in range(2):
        await fill_question_answer_form(
            page=page,
            url="https://hh.ru/vacancy/6",
            resume_text=None,
            vacancy_text=None,
            question_answer_generator=None,
            debug_dir=None,
        )

    log = await asyncio.to_thread(question_log_path.read_text, encoding="utf-8")
    assert log.count("[Открыть на HH](https://hh.ru/vacancy/6)") == 2
    assert log.count("## Форма от ") == 2
    assert log.count("---") == 1
