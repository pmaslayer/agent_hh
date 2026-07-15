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


def _vacancy(index: int, title: str | None = None) -> dict[str, str]:
    return {
        "title": title or f"Vacancy {index}",
        "company": f"Company {index}",
        "salary": "",
        "location": "Remote",
        "url": f"https://hh.ru/vacancy/{index}",
    }


class PaginatedPage(FakePage):
    def __init__(
        self,
        pages: list[list[dict[str, str]]],
        next_urls: list[str | None],
    ) -> None:
        super().__init__()
        self.pages = pages
        self.next_urls = next_urls
        self.next_url_calls = 0

    async def evaluate(self, script: str) -> Any:
        self.evaluate_calls += 1
        page_index = max(len(self.goto_calls) - 1, 0)
        if "pager-next" in script:
            self.next_url_calls += 1
            if page_index >= len(self.next_urls):
                return None
            return self.next_urls[page_index]
        assert "vacancy-serp__vacancy" in script
        if "window.scrollTo" in script:
            self.scroll_calls += 1
            if page_index >= len(self.pages):
                return 0
            return len(self.pages[page_index])
        if page_index >= len(self.pages):
            return []
        return self.pages[page_index]


@pytest.mark.asyncio
async def test_hh_workflow_collects_vacancies_from_next_pages_until_limit() -> None:
    page = PaginatedPage(
        pages=[
            [_vacancy(1, "First page vacancy"), _vacancy(2)],
            [_vacancy(index) for index in range(3, 11)],
        ],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report.count("https://hh.ru/vacancy/") == 10
    assert "First page vacancy" in report
    assert "Vacancy 10" in report
    assert len(page.goto_calls) == 2
    assert page.scroll_calls == 2


@pytest.mark.asyncio
async def test_hh_workflow_collects_100_vacancies_from_two_pages() -> None:
    page = PaginatedPage(
        pages=[
            [_vacancy(index) for index in range(1, 51)],
            [_vacancy(index) for index in range(51, 101)],
        ],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    workflow = HhSearchWorkflow(vacancy_limit=100, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=100))

    assert report.count("https://hh.ru/vacancy/") == 100
    assert "Vacancy 1" in report
    assert "Vacancy 100" in report
    assert len(page.goto_calls) == 2
    assert page.scroll_calls == 2


@pytest.mark.asyncio
async def test_hh_workflow_waits_between_pages_when_page_supports_it() -> None:
    class WaitingPage(PaginatedPage):
        def __init__(self) -> None:
            super().__init__(
                pages=[[_vacancy(1)], [_vacancy(2)]],
                next_urls=["https://hh.ru/search/vacancy?page=1", None],
            )
            self.wait_calls: list[int] = []

        async def wait_for_timeout(self, timeout_ms: int) -> None:
            self.wait_calls.append(timeout_ms)

    page = WaitingPage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert len(page.wait_calls) == 1
    assert 2_000 <= page.wait_calls[0] <= 5_000


@pytest.mark.asyncio
async def test_hh_workflow_does_not_open_next_page_when_limit_is_reached() -> None:
    page = PaginatedPage(
        pages=[[_vacancy(index) for index in range(1, 11)], [_vacancy(11)]],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report.count("https://hh.ru/vacancy/") == 10
    assert "Vacancy 10" in report
    assert "Vacancy 11" not in report
    assert len(page.goto_calls) == 1
    assert page.next_url_calls == 0
    assert "Причина остановки: Достигнут запрошенный лимит вакансий." in report


@pytest.mark.asyncio
async def test_hh_workflow_stops_when_next_page_is_missing() -> None:
    page = PaginatedPage(
        pages=[[_vacancy(1), _vacancy(2)]],
        next_urls=[None],
    )
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report.count("https://hh.ru/vacancy/") == 2
    assert len(page.goto_calls) == 1
    assert page.next_url_calls == 1
    assert "Причина остановки: Следующая страница не найдена." in report


@pytest.mark.asyncio
async def test_hh_workflow_deduplicates_vacancies_between_pages() -> None:
    page = PaginatedPage(
        pages=[
            [_vacancy(1, "Shared vacancy"), _vacancy(2)],
            [_vacancy(1, "Shared vacancy"), _vacancy(3, "Unique second page vacancy")],
        ],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report.count("https://hh.ru/vacancy/") == 3
    assert report.count("Shared vacancy") == 1
    assert "Unique second page vacancy" in report
    assert len(page.goto_calls) == 2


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
