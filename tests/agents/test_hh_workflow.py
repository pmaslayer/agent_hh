from __future__ import annotations

from typing import Any

import pytest
from src.agents.hh import HhSearchRequest, HhSearchWorkflow
from src.browser import PlaywrightUnavailableError

from tests.agents.hh_helpers import FakeHhBrowserRunner, FakePage


@pytest.mark.asyncio
async def test_hh_workflow_runs_through_browser_layer() -> None:
    page = FakePage()
    browser_runner = FakeHhBrowserRunner(page)
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=browser_runner)

    report = await workflow.run(HhSearchRequest(query="python"))

    assert browser_runner.calls == 1
    assert "Python Developer" in report


@pytest.mark.asyncio
async def test_hh_workflow_parses_vacancies_from_page() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page, timeout_ms=23_000),
    )

    report = await workflow.run_on_page(
        page,
        HhSearchRequest(query="python", area="Москва", only_remote=True, limit=10),
    )

    assert "Python Developer" in report
    assert "ООО Рога" in report
    assert "https://hh.ru/vacancy/1" in report
    assert "schedule=remote" in page.goto_calls[0]
    assert "area=1" in page.goto_calls[0]
    assert page.goto_calls[0].endswith(":domcontentloaded:23000")
    assert page.scroll_calls == 1


@pytest.mark.asyncio
async def test_hh_workflow_deduplicates_vacancies_by_url() -> None:
    class DuplicatePage(FakePage):
        async def evaluate(self, script: str) -> Any:
            assert "vacancy-serp__vacancy" in script
            self.evaluate_calls += 1
            if "window.scrollTo" in script:
                self.scroll_calls += 1
                return 3
            return [
                {
                    "title": "Python Developer",
                    "company": "ООО Рога",
                    "salary": "200 000 ₽",
                    "location": "Москва",
                    "url": "https://hh.ru/vacancy/1?query=python",
                },
                {
                    "title": "Python Developer",
                    "company": "ООО Рога",
                    "salary": "200 000 ₽",
                    "location": "Москва",
                    "url": "https://hh.ru/vacancy/1?hhtmFrom=vacancy_search_list",
                },
                {
                    "title": "Backend Engineer",
                    "company": "ООО Копыта",
                    "salary": "",
                    "location": "Казань",
                    "url": "https://hh.ru/vacancy/2",
                },
            ]

    page = DuplicatePage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python"))

    assert "Найдено вакансий: 2" in report
    assert report.count("Python Developer") == 1
    assert "Backend Engineer" in report
    assert page.scroll_calls == 1


@pytest.mark.asyncio
async def test_hh_workflow_low_limit_is_clamped_to_minimum() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=1))

    assert "Найдено вакансий: 2" in report
    assert "Backend Engineer" in report


@pytest.mark.asyncio
async def test_hh_workflow_unauthorized_session_returns_login_hint() -> None:
    page = FakePage(text="Войдите в аккаунт, чтобы продолжить")
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python"))

    assert "python -m scripts.hh_login" in report
    assert page.evaluate_calls == 0
    assert page.scroll_calls == 0


@pytest.mark.asyncio
async def test_hh_workflow_returns_message_when_playwright_is_unavailable() -> None:
    class MissingPlaywrightRunner:
        hh_timeout_ms = 23_000

        async def run_with_hh_page(self, callback: Any) -> str:
            raise PlaywrightUnavailableError("missing")

    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=MissingPlaywrightRunner())

    report = await workflow.run(HhSearchRequest(query="python"))

    assert "Playwright не установлен" in report


@pytest.mark.asyncio
async def test_hh_workflow_returns_message_for_browser_errors() -> None:
    class FailingRunner:
        hh_timeout_ms = 23_000

        async def run_with_hh_page(self, callback: Any) -> str:
            raise RuntimeError("network failed")

    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FailingRunner())

    report = await workflow.run(HhSearchRequest(query="python"))

    assert report == "Не удалось выполнить поиск на HH.ru: network failed"
