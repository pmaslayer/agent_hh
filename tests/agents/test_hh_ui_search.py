from __future__ import annotations

import pytest
from src.agents.hh import HhSearchRequest, HhSearchWorkflow
from src.agents.hh.models import HhCollectionPolicy
from src.agents.hh.page import MANUAL_CHECK_HINT

from tests.agents.hh_helpers import FakeHhBrowserRunner, FakeLocator, FakePage


@pytest.mark.asyncio
async def test_hh_workflow_starts_ui_search_from_hh_homepage() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    await workflow.run_on_page(page, HhSearchRequest(query="python"))

    assert page.goto_calls[0] == "https://hh.ru:commit:23000"
    assert ("fill", 'input[data-qa="search-input"]', "") in page.actions
    assert ("press", 'input[data-qa="search-input"]', "Enter") in page.actions
    assert page.url == "https://hh.ru/search/vacancy?text=python&order_by=publication_time"


class ProfileFilteredLocator(FakeLocator):
    async def press(self, key: str) -> None:
        await super().press(key)
        if key == "Enter":
            self.page.url = f"{self.page.url}&area=41&schedule=fullDay"


class ProfileFilteredPage(FakePage):
    def locator(self, selector: str) -> ProfileFilteredLocator:
        self.actions.append(("locator", selector))
        return ProfileFilteredLocator(self, selector)


@pytest.mark.asyncio
async def test_hh_workflow_cleans_profile_filters_after_ui_search() -> None:
    page = ProfileFilteredPage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    await workflow.run_on_page(page, HhSearchRequest(query="python"))

    assert page.goto_calls[0] == "https://hh.ru:commit:23000"
    assert (
        page.goto_calls[1]
        == "https://hh.ru/search/vacancy?text=python&order_by=publication_time:domcontentloaded:23000"
    )
    assert page.url == "https://hh.ru/search/vacancy?text=python&order_by=publication_time"


@pytest.mark.asyncio
async def test_hh_workflow_keeps_explicit_area_after_ui_search_cleanup() -> None:
    page = ProfileFilteredPage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    await workflow.run_on_page(
        page, HhSearchRequest(query="python", area="\u041c\u043e\u0441\u043a\u0432\u0430")
    )

    assert (
        page.goto_calls[1]
        == "https://hh.ru/search/vacancy?text=python&order_by=publication_time&area=1:domcontentloaded:23000"
    )
    assert page.url == "https://hh.ru/search/vacancy?text=python&order_by=publication_time&area=1"


class StuckEnterLocator(FakeLocator):
    async def press(self, key: str) -> None:
        self.page.actions.append(("press", self.selector, key))


class StuckEnterPage(FakePage):
    def __init__(self) -> None:
        super().__init__(text="HH home")
        self.html = "<html><body><form>Search</form></body></html>"

    def locator(self, selector: str) -> StuckEnterLocator:
        self.actions.append(("locator", selector))
        return StuckEnterLocator(self, selector)

    async def wait_for_load_state(self, state: str, **kwargs: object) -> None:
        self.load_state_calls.append(state)
        self.actions.append(("wait_for_load_state", state, kwargs))
        raise RuntimeError("no navigation")


@pytest.mark.asyncio
async def test_hh_ui_search_falls_back_to_direct_url_after_stuck_enter() -> None:
    page = StuckEnterPage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python"))

    assert "Python Developer" in report
    assert ("press", 'input[data-qa="search-input"]', "Enter") in page.actions
    assert ("click", 'button[data-qa="search-button"]') in page.actions
    assert (
        "https://hh.ru/search/vacancy?text=python&order_by=publication_time:commit:23000"
        in page.goto_calls
    )


class SpaSearchLocator(FakeLocator):
    async def press(self, key: str) -> None:
        self.page.actions.append(("press", self.selector, key))
        if key == "Enter":
            self.page.url = "https://hh.ru/search/vacancy?text=python&order_by=publication_time"
            self.page.html = (
                '<html><body><div data-qa="vacancy-serp__vacancy">'
                "Python Developer</div></body></html>"
            )


class SpaSearchPage(FakePage):
    def __init__(self) -> None:
        super().__init__(text="HH home")
        self.html = "<html><body><form>Search</form></body></html>"

    def locator(self, selector: str) -> SpaSearchLocator:
        self.actions.append(("locator", selector))
        return SpaSearchLocator(self, selector)

    async def wait_for_load_state(self, state: str, **kwargs: object) -> None:
        self.load_state_calls.append(state)
        self.actions.append(("wait_for_load_state", state, kwargs))
        raise RuntimeError("spa navigation")


@pytest.mark.asyncio
async def test_hh_ui_search_continues_after_spa_transition_without_domcontentloaded() -> None:
    page = SpaSearchPage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python"))

    assert "Python Developer" in report
    assert page.url == "https://hh.ru/search/vacancy?text=python&order_by=publication_time"
    assert ("click", 'button[data-qa="search-button"]') not in page.actions


class HomeManualCheckPage(FakePage):
    def __init__(self) -> None:
        super().__init__(text="Checking captcha")
        self.html = '<html><body><div id="ddg-captcha"></div></body></html>'
        self.manual_waits = 0

    async def wait_for_timeout(self, timeout_ms: int) -> None:
        was_manual_check = "ddg-captcha" in self.html
        await super().wait_for_timeout(timeout_ms)
        if was_manual_check:
            self.manual_waits += 1
            self.text = "HH home"
            self.html = "<html><body><form>Search</form></body></html>"


@pytest.mark.asyncio
async def test_hh_ui_search_returns_message_for_manual_check_on_homepage() -> None:
    page = HomeManualCheckPage()
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(
            manual_check_timeout_ms=1_000,
            manual_check_poll_ms=1,
        ),
    )

    report = await workflow.run_on_page(page, HhSearchRequest(query="python"))

    assert report == MANUAL_CHECK_HINT
    assert page.manual_waits == 0
    assert ("fill", 'input[data-qa="search-input"]', "") not in page.actions


@pytest.mark.asyncio
async def test_hh_ui_search_uses_direct_url_when_home_search_input_is_missing() -> None:
    page = FakePage(text="HH home")
    page.html = "<html><body><main>HH</main></body></html>"
    page.missing_selectors = {
        'input[data-qa="search-input"]',
        'input[data-qa="vacancysearch__keywords-input"]',
        'input[name="text"]',
        'input[type="search"]',
    }
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python"))

    assert "Python Developer" in report
    assert ("press", 'input[data-qa="search-input"]', "Enter") not in page.actions
    assert (
        "https://hh.ru/search/vacancy?text=python&order_by=publication_time:commit:23000"
        in page.goto_calls
    )
