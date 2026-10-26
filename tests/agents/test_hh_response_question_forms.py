from __future__ import annotations

from pathlib import Path

import pytest
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow
from src.agents.hh.shared.models import HhCollectionPolicy

from tests.agents.test_hh_response import FakeResponsePage, FakeResponseRunner
from tests.agents.test_hh_response_questions import (
    CONFIRM_SELECTOR,
    QUESTION_FIELD_SELECTOR,
    QUESTION_FORM_TEXT,
    QUESTION_SELECTOR,
    RESPONSE_SENT_TEXT,
    FakeQuestionAnswerGenerator,
    _question_page,
    _write_report_and_resume,
)


@pytest.mark.asyncio
async def test_hh_response_workflow_fills_mixed_text_and_radio_questions(
    tmp_path: Path,
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = FakeResponsePage(
        after_click_text=QUESTION_FORM_TEXT,
        after_confirm_text=RESPONSE_SENT_TEXT,
        clean_vacancy_text="Python backend developer",
    )
    bodies = '[data-qa="task-body"]'
    question_0 = f'{bodies} >> nth=0 >> [data-qa="task-question"]'
    question_1 = f'{bodies} >> nth=1 >> [data-qa="task-question"]'
    options = f'{bodies} >> nth=0 >> [data-qa="cell-text-content"]'
    nested_text_fields = f'{bodies} >> nth=1 >> [data-qa*="task"] textarea'
    fields = 'textarea[data-qa*="task"]'
    page.visible_selectors.update(
        {
            QUESTION_SELECTOR,
            bodies,
            question_0,
            question_1,
            options,
            nested_text_fields,
            fields,
            CONFIRM_SELECTOR,
        }
    )
    page.selector_counts.update(
        {
            QUESTION_SELECTOR: 2,
            bodies: 2,
            f'{bodies} >> nth=0 >> input[type="radio"]': 2,
            f'{bodies} >> nth=1 >> input[type="radio"]': 0,
            f'{bodies} >> nth=0 >> input[type="checkbox"]': 0,
            f'{bodies} >> nth=1 >> input[type="checkbox"]': 0,
            options: 2,
            f'{bodies} >> nth=1 >> [data-qa="cell-text-content"]': 0,
            nested_text_fields: 1,
            fields: 1,
        }
    )
    # HH may keep an invisible "other" follow-up field inside an option question.
    hidden_followup = f'{bodies} >> nth=0 >> textarea[name^="task_"][name$="_text"]'
    page.selector_counts[hidden_followup] = 1
    page.hidden_locator_indexes[hidden_followup] = {0}
    for body_index in range(2):
        body_prefix = f"{bodies} >> nth={body_index} >> "
        for selector in (
            'textarea[name^="task_"][name$="_text"]',
            'input[name^="task_"][name$="_text"][type="text"]',
            'input[name^="task_"][name$="_text"]:not([type])',
            '[data-qa*="task"] textarea',
            '[data-qa*="task"] input[type="text"]',
            'textarea[data-qa*="task"]',
            'input[data-qa*="task"][type="text"]',
        ):
            page.selector_counts.setdefault(body_prefix + selector, 0)
    page.selector_counts[nested_text_fields] = 1
    page.locator_texts.update(
        {
            QUESTION_SELECTOR: ["Preferred format?", "Describe your Python experience"],
            question_0: ["Preferred format?"],
            question_1: ["Describe your Python experience"],
            options: ["Office", "Remote"],
        }
    )
    generator = FakeQuestionAnswerGenerator(["Remote", "I build Python backend services."])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert (
        "fill",
        nested_text_fields,
        "I build Python backend services.",
    ) in page.actions, result
    assert ("click", f"{options} >> nth=1", {"timeout": 12_000}) in page.actions
    assert generator.calls[0][2][1]["question"] == "Describe your Python experience"
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_selects_radio_questions(tmp_path: Path) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = FakeResponsePage(
        after_click_text=QUESTION_FORM_TEXT,
        after_confirm_text=RESPONSE_SENT_TEXT,
        clean_vacancy_text="Python backend developer",
    )
    page.visible_selectors.update(
        {
            QUESTION_SELECTOR,
            '[data-qa="task-body"]',
            '[data-qa="task-body"] >> nth=0 >> [data-qa="task-question"]',
            '[data-qa="task-body"] >> nth=0 >> [data-qa="cell-text-content"]',
            '[data-qa="task-body"] >> nth=1 >> [data-qa="task-question"]',
            '[data-qa="task-body"] >> nth=1 >> [data-qa="cell-text-content"]',
            CONFIRM_SELECTOR,
        }
    )
    page.selector_counts[QUESTION_SELECTOR] = 2
    page.selector_counts['[data-qa="task-body"]'] = 2
    page.selector_counts['[data-qa="task-body"] >> nth=0 >> input[type="radio"]'] = 3
    page.selector_counts['[data-qa="task-body"] >> nth=0 >> [data-qa="cell-text-content"]'] = 3
    page.selector_counts['[data-qa="task-body"] >> nth=1 >> input[type="radio"]'] = 3
    page.selector_counts['[data-qa="task-body"] >> nth=1 >> [data-qa="cell-text-content"]'] = 3
    page.locator_texts[QUESTION_SELECTOR] = ["?????? ???????? ? ???", "???? ?? ????????????"]
    page.locator_texts['[data-qa="task-body"] >> nth=0 >> [data-qa="task-question"]'] = [
        "?????? ???????? ? ???"
    ]
    page.locator_texts['[data-qa="task-body"] >> nth=1 >> [data-qa="task-question"]'] = [
        "???? ?? ????????????"
    ]
    page.locator_texts['[data-qa="task-body"] >> nth=0 >> [data-qa="cell-text-content"]'] = [
        "??",
        "???",
        "?? ????",
    ]
    page.locator_texts['[data-qa="task-body"] >> nth=1 >> [data-qa="cell-text-content"]'] = [
        "??, ???????????",
        "???, ?????? ???? ????? ??????????????",
        "?? ????",
    ]
    generator = FakeQuestionAnswerGenerator(["??", "??, ???????????"])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
        collection_policy=HhCollectionPolicy(delay_min_ms=10, delay_max_ms=10),
    )

    result = await workflow.run(str(report))

    assert (
        "click",
        '[data-qa="task-body"] >> nth=0 >> [data-qa="cell-text-content"]',
        {"timeout": 12_000},
    ) in page.actions
    assert (
        "click",
        '[data-qa="task-body"] >> nth=1 >> [data-qa="cell-text-content"]',
        {"timeout": 12_000},
    ) in page.actions
    assert generator.calls[0][2][0]["field_type"] == "radio"
    assert generator.calls[0][2][0]["options"]
    assert page.actions.count(("wait_for_timeout", 10)) == 10
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_non_text_required_question_form(
    tmp_path: Path,
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page("Choose one", question_count=1)
    page.visible_selectors.add('input[type="checkbox"][required]')
    generator = FakeQuestionAnswerGenerator(["Should not fill"])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert "- \u041f\u0440\u043e\u043f\u0443\u0449\u0435\u043d\u043e: 1" in result
    assert generator.calls == []
    assert not any(action[0] == "fill" for action in page.actions)


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_question_text_field_mismatch(tmp_path: Path) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page("Questions", question_count=2, field_count=1)
    page.locator_texts[QUESTION_SELECTOR] = ["First?", "Second?"]
    generator = FakeQuestionAnswerGenerator(["Should not fill"])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert "- \u041f\u0440\u043e\u043f\u0443\u0449\u0435\u043d\u043e: 1" in result
    assert generator.calls == []
    assert not any(action[0] == "fill" for action in page.actions)


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_radio_question_when_answer_is_not_option(
    tmp_path: Path,
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = FakeResponsePage(after_click_text=QUESTION_FORM_TEXT)
    page.visible_selectors.update(
        {
            QUESTION_SELECTOR,
            '[data-qa="task-body"]',
            '[data-qa="task-body"] >> nth=0 >> [data-qa="task-question"]',
            '[data-qa="task-body"] >> nth=0 >> [data-qa="cell-text-content"]',
            CONFIRM_SELECTOR,
        }
    )
    page.selector_counts[QUESTION_SELECTOR] = 1
    page.selector_counts['[data-qa="task-body"]'] = 1
    page.selector_counts['[data-qa="task-body"] >> nth=0 >> input[type="radio"]'] = 2
    page.selector_counts['[data-qa="task-body"] >> nth=0 >> input[type="checkbox"]'] = 0
    page.selector_counts['[data-qa="task-body"] >> nth=0 >> [data-qa="cell-text-content"]'] = 2
    for selector in (
        'textarea[name^="task_"][name$="_text"]',
        'input[name^="task_"][name$="_text"][type="text"]',
        'input[name^="task_"][name$="_text"]:not([type])',
        '[data-qa*="task"] textarea',
        '[data-qa*="task"] input[type="text"]',
        'textarea[data-qa*="task"]',
        'input[data-qa*="task"][type="text"]',
    ):
        page.selector_counts[selector] = 0
    page.locator_texts[QUESTION_SELECTOR] = ["???????"]
    page.locator_texts['[data-qa="task-body"] >> nth=0 >> [data-qa="task-question"]'] = ["???????"]
    page.locator_texts['[data-qa="task-body"] >> nth=0 >> [data-qa="cell-text-content"]'] = [
        "??",
        "???",
    ]
    generator = FakeQuestionAnswerGenerator(["????????"])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert "- \u041f\u0440\u043e\u043f\u0443\u0449\u0435\u043d\u043e: 1" in result
    assert "\u0432\u0430\u0440\u0438\u0430\u043d\u0442\u044b:" in result.casefold()
    assert not any(
        action == ("click", CONFIRM_SELECTOR, {"timeout": 12_000}) for action in page.actions
    )


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_task_radio_question_form(
    tmp_path: Path,
) -> None:
    report, resume = _write_report_and_resume(tmp_path)
    page = _question_page("Choose one", question_count=1, field_count=0)
    page.visible_selectors.discard(QUESTION_FIELD_SELECTOR)
    page.visible_selectors.add('[data-qa*="task"] input[type="radio"]')
    generator = FakeQuestionAnswerGenerator(["Should not fill"])
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        question_answer_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert "- \u041f\u0440\u043e\u043f\u0443\u0449\u0435\u043d\u043e: 1" in result
    assert generator.calls == []
    assert not any(action[0] == "fill" for action in page.actions)
