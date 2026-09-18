from unittest.mock import AsyncMock, Mock

import pytest
from src.agents.hh import HhSearchRequest, HhSearchWorkflow
from src.agents.hh.models import HhCollectionPolicy
from src.browser.human_behavior import PAGE_SCROLL_POSITION, HumanBehavior, HumanBehaviorPolicy

from tests.agents.hh_helpers import FakeHhBrowserRunner, FakeLocator
from tests.agents.test_hh_pagination import PaginatedPage, _vacancy


@pytest.mark.parametrize("enabled", [True, False])
async def test_bottom_rechecks_growing_height(enabled: bool) -> None:
    states = iter(
        [
            [0, 100, 100],
            [0, 100, 300],
            [0, 100, 300],
            [0, 300, 300],
            [0, 300, 300],
            [0, 300, 300],
        ]
    )
    page = Mock(
        evaluate=AsyncMock(side_effect=lambda script: next(states)), wait_for_timeout=AsyncMock()
    )
    behavior = HumanBehavior(HumanBehaviorPolicy(human_scroll_enabled=enabled))
    behavior.scroll_by = AsyncMock()
    assert await behavior.scroll_to_bottom(page, 1_000)
    behavior.scroll_by.assert_awaited_once()
    assert [call.args[0] for call in page.wait_for_timeout.await_args_list].count(500) == 2


async def test_bottom_stops_after_three_blocked_attempts() -> None:
    page = Mock(evaluate=AsyncMock(return_value=[0, 0, 100]), wait_for_timeout=AsyncMock())
    behavior = HumanBehavior(HumanBehaviorPolicy(human_scroll_enabled=False))
    behavior.scroll_by = AsyncMock()
    assert not await behavior.scroll_to_bottom(page, 1_000)
    assert behavior.scroll_by.await_count == 3


async def test_bottom_timeout() -> None:
    import asyncio

    async def slow_evaluate(script: str) -> None:
        await asyncio.sleep(1)

    page = Mock(evaluate=slow_evaluate)
    assert not await HumanBehavior(HumanBehaviorPolicy()).scroll_to_bottom(page, 10)


@pytest.mark.parametrize("click_next", [True, False])
async def test_blocked_scroll_preserves_vacancies_and_prevents_transition(click_next: bool) -> None:
    class BlockedPage(PaginatedPage):
        async def wheel(self, x: float, y: float) -> None:
            pass

    page = BlockedPage(
        [[_vacancy(1)], [_vacancy(2)]], ["https://hh.ru/search/vacancy?page=1", None]
    )
    page.click_next_urls = ["https://hh.ru/search/vacancy?page=1"]
    workflow = HhSearchWorkflow(
        vacancy_limit=100,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(use_ui_search=False, click_next_page=click_next),
    )
    result = await workflow.run_on_page_detailed(page, HhSearchRequest(query="Python", limit=100))
    assert len(result.vacancies) == 1
    assert "Конец страницы не подтверждён" in result.stop_reason
    assert len(page.goto_calls) == 1
    assert page.next_click_calls == page.next_url_calls == 0


@pytest.mark.parametrize("enabled", [True, False])
async def test_bottom_on_real_page_with_lazy_cards(enabled: bool) -> None:
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 800, "height": 600})
            await page.set_content('<div style="height:900px"></div>')
            await page.evaluate("""() => {
                window.grew = false;
                document.addEventListener('scroll', () => {
                    const bottom = document.scrollingElement.scrollHeight - 2;
                    if (!grew && scrollY + innerHeight >= bottom) {
                        grew = true;
                        setTimeout(() => {
                            const card = document.createElement('div');
                            card.style.height = '400px'; document.body.append(card);
                        }, 100);
                    }
                });
            }""")
            behavior = HumanBehavior(HumanBehaviorPolicy(human_scroll_enabled=enabled))
            assert await behavior.scroll_to_bottom(page, 10_000)
            state = await page.evaluate(PAGE_SCROLL_POSITION)
            assert state[1] >= state[2] - 2
            assert await page.evaluate("grew")
            assert state[2] > 700
        finally:
            await browser.close()


@pytest.mark.parametrize("click_next", [True, False])
async def test_transitions_happen_only_at_bottom(click_next: bool) -> None:
    class GuardedLocator(FakeLocator):
        async def click(self) -> None:
            assert self.page.scroll_position >= 1498
            await super().click()
            self.page.scroll_position = 0

    class GuardedPage(PaginatedPage):
        async def goto(self, url: str, *, wait_until: str, **kwargs: int) -> None:
            if self.goto_calls:
                assert self.scroll_position >= 1498
            await super().goto(url, wait_until=wait_until, **kwargs)
            self.scroll_position = 0

        def locator(self, selector: str):
            if selector in ('a[data-qa="pager-next"]', 'a[rel="next"]'):
                return GuardedLocator(self, selector)
            return super().locator(selector)

    page = GuardedPage(
        [[_vacancy(1)], [_vacancy(index) for index in range(2, 11)]],
        ["https://hh.ru/search/vacancy?page=1", None],
    )
    page.click_next_urls = ["https://hh.ru/search/vacancy?page=1"]
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(use_ui_search=False, click_next_page=click_next),
    )
    result = await workflow.run_on_page_detailed(page, HhSearchRequest(query="Python", limit=10))
    assert len(result.vacancies) == 10
    assert page.next_click_calls == int(click_next)


async def test_preserved_scroll_does_not_move_up_to_button() -> None:
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content('<button>Дальше</button><div style="height:1200px"></div>')
            behavior = HumanBehavior(HumanBehaviorPolicy(human_scroll_enabled=False))
            assert await behavior.scroll_to_bottom(page, 2_000)
            before = await page.evaluate(PAGE_SCROLL_POSITION)
            with pytest.raises(ValueError, match="Кнопка вне экрана"):
                await behavior.click(page, page.locator("button"), 1_000, preserve_scroll=True)
            assert await page.evaluate(PAGE_SCROLL_POSITION) == before
        finally:
            await browser.close()
