from __future__ import annotations

from typing import Any

import pytest
from src.agents.hh import HhSearchRequest, HhSearchWorkflow
from src.agents.hh.shared.models import HhCollectionPolicy
from src.browser.human_behavior import HumanBehavior

from tests.agents.hh_helpers import FakeHhBrowserRunner, FakeLocator, FakePage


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
        self.current_page_index = 0

    async def goto(self, url: str, *, wait_until: str, **kwargs: int) -> None:
        await super().goto(url, wait_until=wait_until, **kwargs)
        if "page=" in url:
            self.current_page_index = int(url.split("page=", 1)[1].split("&", 1)[0])

    def consume_click_next_url(self) -> str | None:
        next_url = super().consume_click_next_url()
        if next_url is not None:
            self.current_page_index += 1
        return next_url

    async def evaluate(self, script: str) -> Any:
        scroll_result = self.evaluate_scroll(script)
        if scroll_result is not None:
            return scroll_result
        self.actions.append(("evaluate", script))
        self.evaluate_calls += 1
        page_index = self.current_page_index
        if "pager-next" in script:
            self.next_url_calls += 1
            if page_index >= len(self.next_urls):
                return None
            return self.next_urls[page_index]
        scroll_result = self.evaluate_scroll(script)
        if scroll_result is not None:
            return scroll_result
        assert "vacancy-serp__vacancy" in script
        if "window.scrollTo" in script:
            self.scroll_calls += 1
            if page_index >= len(self.pages):
                return 0
            return len(self.pages[page_index])
        if page_index >= len(self.pages):
            return []
        return self.pages[page_index]


def _paginated_workflow(page: FakePage, *, vacancy_limit: int = 10) -> HhSearchWorkflow:
    return HhSearchWorkflow(
        vacancy_limit=vacancy_limit,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(use_ui_search=False),
    )


@pytest.mark.asyncio
async def test_hh_workflow_collects_vacancies_from_next_pages_until_limit() -> None:
    page = PaginatedPage(
        pages=[
            [_vacancy(1, "First page vacancy"), _vacancy(2)],
            [_vacancy(index) for index in range(3, 11)],
        ],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    workflow = _paginated_workflow(page)

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report.count("https://hh.ru/vacancy/") == 10
    assert "First page vacancy" in report
    assert "Vacancy 10" in report
    assert len(page.goto_calls) == 2
    assert page.scroll_calls == 2


@pytest.mark.asyncio
async def test_hh_workflow_clicks_next_page_when_enabled() -> None:
    page = PaginatedPage(
        pages=[[_vacancy(1)], [_vacancy(2)]],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    page.click_next_urls = ["https://hh.ru/search/vacancy?page=1"]
    workflow = _paginated_workflow(page)

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report.count("https://hh.ru/vacancy/") == 2
    assert page.next_click_calls >= 1
    assert len(page.goto_calls) == 1
    assert page.next_url_calls == 1


@pytest.mark.asyncio
async def test_hh_workflow_does_not_click_hidden_next_page_and_uses_fallback_url() -> None:
    page = PaginatedPage(
        pages=[[_vacancy(1)], [_vacancy(2)]],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    page.click_next_urls = ["https://hh.ru/search/vacancy?page=1"]
    page.hidden_selectors = {'a[data-qa="pager-next"]', 'a[rel="next"]'}
    workflow = _paginated_workflow(page)

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report.count("https://hh.ru/vacancy/") == 2
    assert page.next_click_calls == 0
    assert len(page.goto_calls) == 2
    assert page.next_url_calls == 2


@pytest.mark.asyncio
async def test_hh_workflow_uses_fallback_url_when_next_click_does_not_change_url() -> None:
    class NoNavigationLocator(FakeLocator):
        async def click(self) -> None:
            self.page.actions.append(("click", self.selector))
            if self.selector in ('a[data-qa="pager-next"]', 'a[rel="next"]'):
                self.page.next_click_calls += 1

    class NoNavigationPage(PaginatedPage):
        def locator(self, selector: str) -> NoNavigationLocator:
            self.actions.append(("locator", selector))
            return NoNavigationLocator(self, selector)

    page = NoNavigationPage(
        pages=[[_vacancy(1)], [_vacancy(2)]],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    workflow = _paginated_workflow(page)

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report.count("https://hh.ru/vacancy/") == 2
    assert page.next_click_calls >= 2
    assert len(page.goto_calls) == 2
    assert page.next_url_calls == 2


@pytest.mark.asyncio
async def test_hh_workflow_uses_fallback_url_when_next_visibility_check_fails() -> None:
    page = PaginatedPage(
        pages=[[_vacancy(1)], [_vacancy(2)]],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    page.click_next_urls = ["https://hh.ru/search/vacancy?page=1"]
    page.visibility_error_selectors = {'a[data-qa="pager-next"]', 'a[rel="next"]'}
    workflow = _paginated_workflow(page)

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report.count("https://hh.ru/vacancy/") == 2
    assert page.next_click_calls == 0
    assert len(page.goto_calls) == 2
    assert page.next_url_calls == 2


@pytest.mark.asyncio
async def test_hh_workflow_click_next_page_stays_compatible_without_is_visible() -> None:
    class LegacyLocator:
        def __init__(self, page: PaginatedPage, selector: str) -> None:
            self._locator = FakeLocator(page, selector)

        def first(self) -> LegacyLocator:
            return self

        async def scroll_into_view_if_needed(self, **kwargs: int) -> None:
            await self._locator.scroll_into_view_if_needed(**kwargs)

        async def click(self) -> None:
            await self._locator.click()

    class LegacyPage(PaginatedPage):
        def locator(self, selector: str) -> LegacyLocator:
            self.actions.append(("locator", selector))
            return LegacyLocator(self, selector)

    page = LegacyPage(
        pages=[[_vacancy(1)], [_vacancy(2)]],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    page.click_next_urls = ["https://hh.ru/search/vacancy?page=1"]
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(use_ui_search=False),
    )

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report.count("https://hh.ru/vacancy/") == 2
    assert page.next_click_calls >= 1
    assert len(page.goto_calls) == 1


@pytest.mark.asyncio
async def test_hh_workflow_collects_100_vacancies_from_two_pages() -> None:
    page = PaginatedPage(
        pages=[
            [_vacancy(index) for index in range(1, 51)],
            [_vacancy(index) for index in range(51, 101)],
        ],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    workflow = _paginated_workflow(page, vacancy_limit=100)

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=100))

    assert report.count("https://hh.ru/vacancy/") == 100
    assert "Vacancy 1" in report
    assert "Vacancy 100" in report
    assert len(page.goto_calls) == 2
    assert page.scroll_calls == 2


async def test_hh_workflow_collects_150_vacancies_when_second_page_bottom_is_unconfirmed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = PaginatedPage(
        pages=[
            [_vacancy(index) for index in range(1, 51)],
            [_vacancy(index) for index in range(51, 101)],
            [_vacancy(index) for index in range(101, 151)],
        ],
        next_urls=[
            "https://hh.ru/search/vacancy?page=1",
            "https://hh.ru/search/vacancy?page=2",
            None,
        ],
    )
    scroll_results = iter([True, False, True])

    async def scroll_to_bottom(self: HumanBehavior, page: Any, timeout_ms: int) -> bool:
        return next(scroll_results)

    monkeypatch.setattr(HumanBehavior, "scroll_to_bottom", scroll_to_bottom)
    workflow = HhSearchWorkflow(
        vacancy_limit=150,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(
            use_ui_search=False,
            click_next_page=False,
            delay_min_ms=0,
            delay_max_ms=0,
            results_first_scroll_delay_min_ms=0,
            results_first_scroll_delay_max_ms=0,
        ),
    )

    result = await workflow.run_on_page_detailed(page, HhSearchRequest(query="python", limit=150))

    assert len(result.vacancies) == 150
    assert "Vacancy 150" in result.text
    assert len(page.goto_calls) == 3
    assert any("без подтверждения конца прокрутки" in warning for warning in result.warnings)


async def test_hh_workflow_stops_with_reason_when_bottom_is_unconfirmed_and_next_page_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = PaginatedPage(
        pages=[[_vacancy(index) for index in range(1, 51)]],
        next_urls=[None],
    )

    async def scroll_to_bottom(self: HumanBehavior, page: Any, timeout_ms: int) -> bool:
        return False

    monkeypatch.setattr(HumanBehavior, "scroll_to_bottom", scroll_to_bottom)
    workflow = HhSearchWorkflow(
        vacancy_limit=100,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(use_ui_search=False, click_next_page=False),
    )

    result = await workflow.run_on_page_detailed(page, HhSearchRequest(query="python", limit=100))

    assert len(result.vacancies) == 50
    assert result.stop_reason is not None
    assert "Конец страницы не подтверждён" in result.stop_reason
    assert "Причина остановки: Конец страницы не подтверждён" in result.text
    assert len(page.goto_calls) == 1


async def test_hh_workflow_does_not_repeat_scroll_check_before_found_next_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = PaginatedPage(
        pages=[[_vacancy(1)], [_vacancy(2)]],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    scroll_results = iter([False, True])
    scroll_call_count = 0

    async def scroll_to_bottom(self: HumanBehavior, page: Any, timeout_ms: int) -> bool:
        nonlocal scroll_call_count
        scroll_call_count += 1
        return next(scroll_results)

    monkeypatch.setattr(HumanBehavior, "scroll_to_bottom", scroll_to_bottom)
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(
            use_ui_search=False,
            click_next_page=False,
            delay_min_ms=0,
            delay_max_ms=0,
            results_first_scroll_delay_min_ms=0,
            results_first_scroll_delay_max_ms=0,
        ),
    )

    result = await workflow.run_on_page_detailed(page, HhSearchRequest(query="python", limit=10))

    assert len(result.vacancies) == 2
    assert len(page.goto_calls) == 2
    assert scroll_call_count == 2
    assert any("без подтверждения конца прокрутки" in warning for warning in result.warnings)


@pytest.mark.asyncio
async def test_hh_workflow_waits_before_opening_next_page_when_page_supports_it() -> None:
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
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(
            use_ui_search=False,
            click_next_page=False,
            delay_min_ms=2_000,
            delay_max_ms=2_000,
            results_first_scroll_delay_min_ms=0,
            results_first_scroll_delay_max_ms=0,
            page_dwell_chance=0,
            page_dwell_delay_min_ms=2_000,
            page_dwell_delay_max_ms=2_000,
        ),
    )

    await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert 2_000 in page.wait_calls


@pytest.mark.asyncio
async def test_hh_workflow_may_wait_page_dwell_after_collecting_page() -> None:
    page = PaginatedPage(
        pages=[[_vacancy(1)], [_vacancy(2)]],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(
            use_ui_search=False,
            click_next_page=False,
            delay_min_ms=0,
            delay_max_ms=0,
            results_first_scroll_delay_min_ms=0,
            results_first_scroll_delay_max_ms=0,
            page_dwell_chance=1,
            page_dwell_delay_min_ms=9_000,
            page_dwell_delay_max_ms=9_000,
        ),
    )

    await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert 9_000 in page.wait_calls


@pytest.mark.asyncio
async def test_hh_workflow_does_not_open_next_page_when_limit_is_reached() -> None:
    page = PaginatedPage(
        pages=[[_vacancy(index) for index in range(1, 11)], [_vacancy(11)]],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    workflow = _paginated_workflow(page)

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
    workflow = _paginated_workflow(page)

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
    workflow = _paginated_workflow(page)

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report.count("https://hh.ru/vacancy/") == 3
    assert report.count("Shared vacancy") == 1
    assert "Unique second page vacancy" in report
    assert len(page.goto_calls) == 2


@pytest.mark.asyncio
async def test_hh_workflow_collects_all_pages_without_numeric_limit() -> None:
    page = PaginatedPage(
        pages=[
            [_vacancy(index) for index in range(1, 11)],
            [_vacancy(index) for index in range(11, 21)],
            [_vacancy(index) for index in range(21, 26)],
        ],
        next_urls=[
            "https://hh.ru/search/vacancy?page=1",
            "https://hh.ru/search/vacancy?page=2",
            None,
        ],
    )
    workflow = _paginated_workflow(page)

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit="all"))

    assert report.count("https://hh.ru/vacancy/") == 25
    assert "Vacancy 25" in report
    assert len(page.goto_calls) == 3
    assert page.scroll_calls == 3
    assert "Причина остановки: Следующая страница не найдена." in report


@pytest.mark.asyncio
async def test_hh_workflow_all_pages_stops_when_no_new_unique_vacancies() -> None:
    page = PaginatedPage(
        pages=[
            [_vacancy(1), _vacancy(2)],
            [_vacancy(1), _vacancy(2)],
        ],
        next_urls=["https://hh.ru/search/vacancy?page=1", None],
    )
    workflow = _paginated_workflow(page)

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit="all"))

    assert report.count("https://hh.ru/vacancy/") == 2
    assert len(page.goto_calls) == 2
    assert "Причина остановки: Новые уникальные вакансии не появились." in report
