from __future__ import annotations

import re

import pytest
from src.agents.hh import HhSearchRequest, HhSearchWorkflow
from src.agents.hh.search.page import MANUAL_CHECK_HINT
from src.agents.hh.shared.models import HhCollectionPolicy
from src.browser.human_behavior import HumanBehavior

from tests.agents.hh_helpers import FakeHhBrowserRunner, FakeLocator, FakePage


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["search", "period", "button", "next"])
async def test_hh_clicks_pass_shared_policy_and_scenario_timeout(
    monkeypatch: pytest.MonkeyPatch, scenario: str
) -> None:
    from src.agents.hh.search.page import (
        click_next_results_page,
        search_via_hh_ui,
        select_published_period,
    )

    policy = HhCollectionPolicy(delay_min_ms=10, delay_max_ms=10)
    calls = []
    original = HumanBehavior.click

    async def click(self, page, locator, timeout_ms, **kwargs):
        calls.append((self.policy, locator.selector, timeout_ms))
        await original(self, page, locator, timeout_ms, **kwargs)

    monkeypatch.setattr(HumanBehavior, "click", click)
    if scenario == "period":
        page = PeriodMenuPage()
        assert await select_published_period(page, 3, 123, policy) is None
        expected = ['[data-qa="search-period-menu"]', "text=За 3 дня"]
    elif scenario == "next":
        page = FakePage()
        page.scroll_position = 1500
        await click_next_results_page(page, policy, 123)
        expected = ['a[data-qa="pager-next"]', 'a[rel="next"]']
    else:
        page = StuckEnterPage() if scenario == "button" else FakePage()
        await search_via_hh_ui(page, "Python", policy, 123, "https://hh.ru/search/vacancy")
        expected = ['input[data-qa="search-input"]']
        if scenario == "button":
            expected.append('button[data-qa="search-button"]')
    assert [selector for _, selector, _ in calls] == expected
    assert all(used_policy is policy and timeout == 123 for used_policy, _, timeout in calls)


class PeriodMenuLocator(FakeLocator):
    async def inner_text(self, **kwargs: int) -> str:
        assert kwargs["timeout"] == 1_000
        return self.page.period_menu_text


class PeriodOptionLocator(FakeLocator):
    async def all(self) -> list[FakeLocator]:
        hidden = FakeLocator(self.page, "hidden-period-option")
        self.page.hidden_selectors.add(hidden.selector)
        return [hidden, self]

    async def click(self) -> None:
        await super().click()
        self.page.period_menu_text = self.selector.removeprefix("text=")


class PeriodMenuPage(FakePage):
    def __init__(self) -> None:
        super().__init__()
        self.period_menu_text = "За всё время"
        self.option_labels = ["За сутки", "За 3 дня", "За неделю"]

    def locator(self, selector: str) -> FakeLocator:
        self.actions.append(("locator", selector))
        if selector == '[data-qa="search-period-menu"]':
            return PeriodMenuLocator(self, selector)
        return FakeLocator(self, selector)

    def get_by_text(self, text: re.Pattern[str], *, exact: bool) -> PeriodOptionLocator:
        assert exact is True
        self.actions.append(("get_by_text", text, exact))
        label = next(label for label in self.option_labels if text.fullmatch(label))
        return PeriodOptionLocator(self, f"text={label}")


@pytest.mark.asyncio
@pytest.mark.parametrize("label", ["За последние 3 дня", "Последние 3 дня", "За три дня"])
async def test_hh_workflow_selects_visible_period_with_alternative_label(label: str) -> None:
    page = PeriodMenuPage()
    page.option_labels = [label]
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(
        page, HhSearchRequest(query="python", published_period="three_days")
    )

    assert "Python Developer" in report
    assert page.period_menu_text == label
    assert ("click", "hidden-period-option") not in page.actions


@pytest.mark.asyncio
async def test_hh_period_failure_saves_open_page(tmp_path) -> None:
    page = PeriodMenuPage()
    page.hidden_selectors.add("text=За 3 дня")
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page, timeout_ms=100),
        parse_debug_enabled=True,
        parse_debug_dir=tmp_path,
    )

    report = await workflow.run_on_page(
        page, HhSearchRequest(query="python", published_period="three_days")
    )

    assert "Вакансии не собраны" in report
    source = next(tmp_path.glob("*/page-001-source.html"))
    assert source.read_text(encoding="utf-8") == page.html
    assert page.evaluate_calls == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("period", "label"),
    [("day", "За сутки"), ("three_days", "За 3 дня"), ("week", "За неделю")],
)
async def test_hh_workflow_selects_published_period_before_parsing(
    period: str,
    label: str,
) -> None:
    page = PeriodMenuPage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(
        page,
        HhSearchRequest(query="python", published_period=period),
    )

    assert "Python Developer" in report
    assert ("click", '[data-qa="search-period-menu"]') in page.actions
    assert ("click", f"text={label}") in page.actions
    assert page.period_menu_text == label
    assert all("period=" not in url for url in page.goto_calls)
    assert page.actions.index(("click", f"text={label}")) < next(
        index for index, action in enumerate(page.actions) if action[0] == "evaluate"
    )


@pytest.mark.asyncio
async def test_hh_workflow_does_not_parse_when_period_menu_is_unavailable() -> None:
    page = PeriodMenuPage()
    page.missing_selectors.add('[data-qa="search-period-menu"]')
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(
        page,
        HhSearchRequest(query="python", published_period="three_days"),
    )

    assert "Не удалось применить период публикации «За 3 дня»" in report
    assert "Python Developer" not in report
    assert page.evaluate_calls == 0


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
