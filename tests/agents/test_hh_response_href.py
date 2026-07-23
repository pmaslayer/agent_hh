from __future__ import annotations

from pathlib import Path

import pytest
from src.agents.hh.response import HhVacancyResponseWorkflow

from tests.agents.test_hh_response import FakeResponsePage, FakeResponseRunner


@pytest.mark.asyncio
async def test_hh_response_workflow_follows_response_href_when_click_keeps_vacancy_page(
    tmp_path: Path,
) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/126836794\n", encoding="utf-8")
    page = FakeResponsePage(
        after_click_text=(
            "Python developer "
            "\u041e\u0442\u043a\u043b\u0438\u043a\u043d\u0443\u0442\u044c\u0441\u044f"
        ),
        after_confirm_text=(
            "\u041e\u0442\u043a\u043b\u0438\u043a "
            "\u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d"
        ),
    )
    page.locator_attributes[('a[data-qa="vacancy-response-link-top"]', "href")] = (
        "/applicant/vacancy_response?vacancyId=126836794&employerId=856498&hhtmFrom=vacancy"
    )
    page.visible_selectors.add('button[data-qa="vacancy-response-submit-popup"]')
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert page.goto_urls == [
        "https://hh.ru/vacancy/126836794",
        "https://hh.ru/applicant/vacancy_response?vacancyId=126836794&employerId=856498&hhtmFrom=vacancy",
    ]
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_clicks_current_href_response_button(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage()
    page.visible_selectors = {'a[href*="/applicant/vacancy_response"]'}
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert ("click", 'a[href*="/applicant/vacancy_response"]', {"timeout": 12_000}) in page.actions
    assert "- Успешно: 1" in result
