from __future__ import annotations

from pathlib import Path

import pytest
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow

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


@pytest.mark.asyncio
async def test_hh_response_retries_once_when_href_redirects_to_same_vacancy(
    tmp_path: Path,
) -> None:
    report = tmp_path / "report.md"
    vacancy_url = "https://hh.ru/vacancy/126836794"
    response_href = (
        "/applicant/vacancy_response?vacancyId=126836794&employerId=856498&hhtmFrom=vacancy"
    )
    response_url = f"https://hh.ru{response_href}"
    report.write_text(f"- URL: {vacancy_url}\n", encoding="utf-8")
    page = FakeResponsePage()
    selector = 'a[data-qa="vacancy-response-link-top"]'
    page.locator_attributes[(selector, "href")] = response_href
    page.redirect_urls[response_url] = vacancy_url
    page.response_click_texts = [
        "Python developer Откликнуться",
        "Подтвердите отклик Отправить отклик",
    ]
    page.response_click_urls = [vacancy_url, response_url]
    page.visible_selectors_after_clicks['button[data-qa="vacancy-response-submit-popup"]'] = 2
    page.after_confirm_text = "Отклик отправлен"
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert page.response_click_counts[selector] == 2
    assert (
        "click",
        'button[data-qa="vacancy-response-submit-popup"]',
        {"timeout": 12_000},
    ) in page.actions
    assert "- Успешно: 1" in result


@pytest.mark.asyncio
async def test_hh_response_stops_after_one_retry_and_saves_attempt_diagnostics(
    tmp_path: Path,
) -> None:
    report = tmp_path / "report.md"
    vacancy_url = "https://hh.ru/vacancy/126836794"
    response_href = (
        "/applicant/vacancy_response?vacancyId=126836794&employerId=856498&hhtmFrom=vacancy"
    )
    response_url = f"https://hh.ru{response_href}"
    debug_dir = tmp_path / "hh-debug"
    report.write_text(f"- URL: {vacancy_url}\n", encoding="utf-8")
    page = FakeResponsePage(after_click_text="Python developer Откликнуться")
    selector = 'a[data-qa="vacancy-response-link-top"]'
    page.locator_attributes[(selector, "href")] = response_href
    page.redirect_urls[response_url] = vacancy_url
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        response_debug_enabled=True,
        response_debug_dir=debug_dir,
    )

    result = await workflow.run(str(report))

    assert page.response_click_counts[selector] == 2
    assert "после одного повтора" in result
    debug_report = next((debug_dir / "responses").glob("*/response-report.txt"))
    debug_text = debug_report.read_text(encoding="utf-8")
    assert "До первого клика:" in debug_text
    assert "После первого перехода:" in debug_text
    assert "После единственного повтора:" in debug_text
    assert "response_button_visible=True" in debug_text
