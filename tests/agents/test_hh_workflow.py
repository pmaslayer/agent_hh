from __future__ import annotations

from typing import Any

import pytest
from src.agents.hh import HhSearchRequest, HhSearchWorkflow
from src.agents.hh.search.page import (
    MANUAL_CHECK_HEADLESS_HINT,
    MANUAL_CHECK_HINT,
    requires_manual_check,
    requires_manual_login,
)
from src.agents.hh.shared.models import HhCollectionPolicy
from src.browser import PlaywrightUnavailableError
from src.browser.human_behavior import HumanBehavior

from tests.agents.hh_helpers import FakeHhBrowserRunner, FakePage


def test_hh_manual_check_ignores_captcha_translation_on_regular_page() -> None:
    captcha_translation = (
        "\u041f\u043e\u0436\u0430\u043b\u0443\u0439\u0441\u0442\u0430, "
        "\u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0434\u0438\u0442\u0435, "
        "\u0447\u0442\u043e \u0432\u044b \u043d\u0435 "
        "\u0440\u043e\u0431\u043e\u0442"
    )
    html = (
        "<html><body><script>"
        f'window.translations={{"error.signup.captcha.invalid":"{captcha_translation}"}}'
        "</script></body></html>"
    )

    regular_page_text = (
        "\u041e\u0442\u043a\u043b\u0438\u043a\u0438 "
        "\u0420\u0435\u0437\u044e\u043c\u0435 \u0438 "
        "\u043f\u0440\u043e\u0444\u0438\u043b\u044c"
    )

    assert requires_manual_check("https://hh.ru/", regular_page_text, html) is False


def test_hh_manual_check_detects_real_ddg_captcha() -> None:
    html = '<html><body><div id="ddg-captcha"></div></body></html>'

    assert requires_manual_check("https://hh.ru/", "Checking captcha", html) is True


def test_hh_login_detects_real_russian_login_message() -> None:
    login_text = (
        "\u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 "
        "\u0430\u043a\u043a\u0430\u0443\u043d\u0442, "
        "\u0447\u0442\u043e\u0431\u044b "
        "\u043f\u0440\u043e\u0434\u043e\u043b\u0436\u0438\u0442\u044c"
    )

    assert requires_manual_login("https://hh.ru/account/login", login_text) is True


@pytest.mark.asyncio
async def test_hh_workflow_runs_through_browser_layer() -> None:
    page = FakePage()
    browser_runner = FakeHhBrowserRunner(page)
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=browser_runner)

    report = await workflow.run(HhSearchRequest(query="python"))

    assert browser_runner.calls == 1
    assert "Python Developer" in report


@pytest.mark.asyncio
async def test_hh_workflow_waits_after_results_before_first_scroll() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(
            use_ui_search=False,
            click_next_page=False,
            delay_min_ms=0,
            delay_max_ms=0,
            results_first_scroll_delay_min_ms=1_234,
            results_first_scroll_delay_max_ms=1_234,
            page_dwell_chance=0,
        ),
    )

    await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    first_wait_index = page.actions.index(("wait_for_timeout", 1_234))
    first_evaluate_index = next(
        index for index, action in enumerate(page.actions) if action[0] == "evaluate"
    )
    assert first_wait_index < first_evaluate_index


@pytest.mark.asyncio
async def test_hh_workflow_skips_human_waits_when_human_scroll_is_disabled() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(
            human_scroll_enabled=False,
            use_ui_search=False,
            click_next_page=False,
            page_dwell_chance=1,
        ),
    )

    await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert page.wait_calls == [700, 20, 500]


@pytest.mark.asyncio
async def test_hh_workflow_parses_vacancies_from_page() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page, timeout_ms=23_000),
        collection_policy=HhCollectionPolicy(use_ui_search=False, click_next_page=False),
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
async def test_hh_workflow_uses_separate_results_bottom_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = FakePage()
    timeouts: list[int] = []

    async def scroll_to_bottom(self: HumanBehavior, page: Any, timeout_ms: int) -> bool:
        timeouts.append(timeout_ms)
        return True

    monkeypatch.setattr(HumanBehavior, "scroll_to_bottom", scroll_to_bottom)
    workflow = HhSearchWorkflow(
        vacancy_limit=1,
        browser_runner=FakeHhBrowserRunner(page, timeout_ms=150_000),
        collection_policy=HhCollectionPolicy(
            use_ui_search=False,
            click_next_page=False,
            results_bottom_timeout_ms=30_000,
        ),
    )

    await workflow.run_on_page_detailed(page, HhSearchRequest(query="python", limit=1))

    assert timeouts == [30_000]


@pytest.mark.asyncio
async def test_hh_workflow_deduplicates_vacancies_by_url() -> None:
    class DuplicatePage(FakePage):
        async def evaluate(self, script: str) -> Any:
            scroll_result = self.evaluate_scroll(script)
            if scroll_result is not None:
                return scroll_result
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


class ManualCheckPage(FakePage):
    def __init__(self, *, resolve_after_waits: int | None = 1) -> None:
        super().__init__(text="Checking captcha")
        self.html = (
            "<html><head><title>DDOS-GUARD</title></head>"
            '<body><div id="ddg-captcha"></div></body></html>'
        )
        self.url = "https://hh.ru/.well-known/ddos-guard/ddg-captcha-page/"
        self.resolve_after_waits = resolve_after_waits
        self.manual_waits = 0

    async def wait_for_timeout(self, timeout_ms: int) -> None:
        await super().wait_for_timeout(timeout_ms)
        self.manual_waits += 1
        if self.resolve_after_waits is not None and self.manual_waits >= self.resolve_after_waits:
            self.text = "Найдено 2 вакансии"
            self.html = (
                '<html><body><div data-qa="vacancy-serp__vacancy">'
                "Python Developer</div></body></html>"
            )
            self.url = "https://hh.ru/search/vacancy?text=python"


@pytest.mark.asyncio
async def test_hh_workflow_returns_message_when_manual_check_is_visible() -> None:
    page = ManualCheckPage(resolve_after_waits=1)
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(
            use_ui_search=False,
            click_next_page=False,
            manual_check_timeout_ms=1_000,
            manual_check_poll_ms=1,
        ),
    )

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report == MANUAL_CHECK_HINT
    assert page.manual_waits == 0
    assert page.evaluate_calls == 0


@pytest.mark.asyncio
async def test_hh_workflow_returns_message_when_manual_check_is_headless() -> None:
    page = ManualCheckPage(resolve_after_waits=1)
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(
            use_ui_search=False,
            click_next_page=False,
            manual_check_visible_browser=False,
            manual_check_timeout_ms=1_000,
            manual_check_poll_ms=1,
        ),
    )

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=10))

    assert report == MANUAL_CHECK_HEADLESS_HINT
    assert page.manual_waits == 0
    assert page.evaluate_calls == 0
