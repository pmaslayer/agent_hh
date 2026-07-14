from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from src.agents.hh import (
    HhSearchRequest,
    HhSearchWorkflow,
    build_vacancies_from_rows,
    search_hh_vacancies,
)
from src.config import Settings


def make_settings(**extra: Any) -> Settings:
    values = {
        "TELEGRAM_BOT_TOKEN": "telegram-token",
        "DATABASE_URL": "postgresql://user:password@localhost/db",
        "LLM_API_KEY": "llm-key",
        "LLM_MODEL": "openai/gpt-4o-mini",
        "_env_file": None,
    }
    values.update(extra)
    return Settings(**values)


class FakeHhBrowserRunner:
    def __init__(self, page: FakePage | None = None, *, timeout_ms: int = 23_000) -> None:
        self.page = page or FakePage()
        self.hh_timeout_ms = timeout_ms
        self.calls = 0

    async def run_with_hh_page(self, callback: Any) -> str:
        self.calls += 1
        return await callback(self.page)


class FakePage:
    def __init__(self, *, text: str = "Найдено 2 вакансии") -> None:
        self.url = "about:blank"
        self.goto_calls: list[str] = []
        self.text = text
        self.evaluate_calls = 0
        self.scroll_calls = 0
        self.html = (
            '<html><body><div data-qa="vacancy-serp__vacancy">Python Developer</div></body></html>'
        )

    async def goto(self, url: str, *, wait_until: str, **kwargs: int) -> None:
        self.goto_calls.append(f"{url}:{wait_until}:{kwargs['timeout']}")
        self.url = url

    def locator(self, selector: str) -> FakePage:
        assert selector == "body"
        return self

    async def inner_text(self, **kwargs: int) -> str:
        assert kwargs["timeout"] == 5_000
        return self.text

    async def content(self) -> str:
        return self.html

    async def evaluate(self, script: str) -> Any:
        assert "vacancy-serp__vacancy" in script
        self.evaluate_calls += 1
        if "window.scrollTo" in script:
            self.scroll_calls += 1
            return 2
        if "rows_after_filter" in script:
            return {
                "cards_found": 3,
                "rows_before_filter": 3,
                "rows_after_filter": 2,
                "rows": [
                    {
                        "index": 1,
                        "card_selector": '[data-qa="vacancy-serp__vacancy"]',
                        "title": {
                            "value": "Python Developer",
                            "selector": '[data-qa="serp-item__title"]',
                        },
                        "company": {
                            "value": "??? ????",
                            "selector": '[data-qa="vacancy-serp__vacancy-employer"]',
                        },
                        "salary": {
                            "value": "200 000 ?",
                            "selector": '[data-qa="vacancy-serp__vacancy-compensation"]',
                        },
                        "location": {
                            "value": "??????",
                            "selector": '[data-qa="vacancy-serp__vacancy-address"]',
                        },
                        "url": {
                            "value": "https://hh.ru/vacancy/1",
                            "selector": 'a[data-qa="serp-item__title"]',
                        },
                        "included": True,
                        "drop_reason": None,
                        "raw_text": "Python Developer parsed card",
                    },
                    {
                        "index": 2,
                        "card_selector": ".vacancy-serp-item",
                        "title": {"value": "Backend Engineer", "selector": 'a[href*="/vacancy/"]'},
                        "company": {"value": "??? ??????", "selector": '[class*="company"]'},
                        "salary": {"value": "", "selector": None},
                        "location": {"value": "????????", "selector": '[class*="address"]'},
                        "url": {
                            "value": "https://hh.ru/vacancy/2",
                            "selector": 'a[href*="/vacancy/"]',
                        },
                        "included": True,
                        "drop_reason": None,
                        "raw_text": "Backend Engineer parsed card",
                    },
                    {
                        "index": 3,
                        "card_selector": '[class*="vacancy-card"]',
                        "title": {"value": "", "selector": None},
                        "company": {"value": "Broken Card", "selector": '[class*="company"]'},
                        "salary": {"value": "", "selector": None},
                        "location": {"value": "", "selector": None},
                        "url": {"value": "", "selector": None},
                        "included": False,
                        "drop_reason": "missing title, url",
                        "raw_text": "Broken Card",
                    },
                ],
            }
        return [
            {
                "title": "Python Developer",
                "company": "ООО Рога",
                "salary": "200 000 ?",
                "location": "Неизвестный регион",
                "url": "https://hh.ru/vacancy/1",
            },
            {
                "title": "Backend Engineer",
                "company": "??? ??????",
                "salary": "",
                "location": "????????",
                "url": "https://hh.ru/vacancy/2",
            },
        ]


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


def test_build_vacancies_from_rows_returns_unique_vacancy_fields_only() -> None:
    apply_text = "\u041e\u0442\u043a\u043b\u0438\u043a\u043d\u0443\u0442\u044c\u0441\u044f"
    rows = [
        {
            "title": "  Python   Developer  ",
            "company": "   ",
            "salary": "200 000",
            "location": "Moscow",
            "url": "https://hh.ru/vacancy/1?query=python",
            "raw_text": f"Python Developer {apply_text}",
            "response_button": apply_text,
        },
        {
            "title": "Python Developer duplicate",
            "company": "OOO Roga",
            "salary": "200 000",
            "location": "Moscow",
            "url": "https://hh.ru/vacancy/1?hhtmFrom=vacancy_search_list",
        },
        {
            "title": apply_text,
            "company": "",
            "salary": "",
            "location": "",
            "url": "",
        },
        {
            "title": "Backend Engineer",
            "company": "OOO Kopyta",
            "salary": "",
            "location": "Kazan",
            "url": "https://hh.ru/vacancy/2",
            "service_text": "Contact",
        },
    ]

    vacancies = build_vacancies_from_rows(rows, limit=10)

    assert [vacancy.url for vacancy in vacancies] == [
        "https://hh.ru/vacancy/1",
        "https://hh.ru/vacancy/2",
    ]
    assert vacancies[0].title == "Python Developer"
    assert vacancies[0].company is None
    assert vacancies[1].salary is None
    assert [set(vacancy.model_dump()) for vacancy in vacancies] == [
        {"title", "company", "salary", "location", "url"},
        {"title", "company", "salary", "location", "url"},
    ]


@pytest.mark.asyncio
async def test_hh_workflow_omits_filters_when_request_does_not_set_them() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    await workflow.run_on_page(page, HhSearchRequest(query="middle python"))

    url = page.goto_calls[0]
    assert "text=middle+python" in url
    assert "area=" not in url
    assert "experience=" not in url
    assert "schedule=" not in url


@pytest.mark.asyncio
async def test_hh_workflow_applies_explicit_filters() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    await workflow.run_on_page(
        page,
        HhSearchRequest(
            query="python",
            area="Москва",
            only_remote=True,
            experience="1-3",
        ),
    )

    url = page.goto_calls[0]
    assert "area=1" in url
    assert "schedule=remote" in url
    assert "experience=between1And3" in url


@pytest.mark.asyncio
async def test_hh_workflow_does_not_map_middle_to_experience() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    await workflow.run_on_page(page, HhSearchRequest(query="middle python", experience="middle"))

    url = page.goto_calls[0]
    assert "text=middle+python" in url
    assert "experience=" not in url


@pytest.mark.parametrize(
    ("raw_limit", "expected_limit"),
    [(None, 10), (1, 10), (9, 10), (10, 10), (50, 50), (100, 50)],
)
def test_hh_search_request_clamps_limit(raw_limit: int | None, expected_limit: int) -> None:
    assert HhSearchRequest(query="python", limit=raw_limit).limit == expected_limit


@pytest.mark.asyncio
async def test_hh_workflow_low_limit_is_clamped_to_minimum() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=1))

    assert "Найдено вакансий: 2" in report
    assert "Backend Engineer" in report


@pytest.mark.asyncio
async def test_hh_workflow_saves_debug_report_without_returning_it(tmp_path: Path) -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        parse_debug_enabled=True,
        parse_debug_dir=tmp_path,
    )

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=1))

    assert "Python Developer" in report
    assert "HH debug report" not in report
    assert "cards_found" not in report
    assert "raw_text" not in report

    debug_files = await asyncio.to_thread(lambda: list(tmp_path.glob("*-hh-parse.txt")))
    assert len(debug_files) == 1
    debug_report = await asyncio.to_thread(debug_files[0].read_text, encoding="utf-8")
    source_files = await asyncio.to_thread(lambda: list(tmp_path.glob("*-hh-source.html")))
    assert len(source_files) == 1
    source_html = await asyncio.to_thread(source_files[0].read_text, encoding="utf-8")
    assert 'data-qa="vacancy-serp__vacancy"' in source_html
    assert "HH debug report" in debug_report
    assert "cards_found: 3" in debug_report
    assert "rows_after_filter: 2" in debug_report
    assert "rows_returned_to_llm: 2" in debug_report
    assert 'title: Python Developer | selector: [data-qa="serp-item__title"]' in debug_report
    assert "included: false" in debug_report
    assert "drop_reason: missing title, url" in debug_report
    assert "raw_text: Broken Card" in debug_report


@pytest.mark.asyncio
async def test_hh_workflow_unauthorized_session_returns_login_hint() -> None:
    page = FakePage(text="Войдите в аккаунт, чтобы продолжить")
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(page, HhSearchRequest(query="python"))

    assert "python -m scripts.hh_login" in report
    assert page.evaluate_calls == 0
    assert page.scroll_calls == 0


@pytest.mark.asyncio
async def test_hh_workflow_unsupported_filter_does_not_break_search() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(vacancy_limit=10, browser_runner=FakeHhBrowserRunner(page))

    report = await workflow.run_on_page(
        page,
        HhSearchRequest(query="python", area="Неизвестный регион", experience="unknown"),
    )

    assert "Python Developer" in report
    assert "Регион не применен" in report
    assert "Опыт не применен" in report


@pytest.mark.asyncio
async def test_search_hh_vacancies_uses_workflow_defaults() -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.request: HhSearchRequest | None = None

        async def run(self, request: HhSearchRequest) -> str:
            self.request = request
            return "готово"

    workflow = FakeWorkflow()

    result = await search_hh_vacancies(
        "python",
        only_remote=True,
        workflow=workflow,  # type: ignore[arg-type]
    )

    assert result == "готово"
    assert workflow.request == HhSearchRequest(query="python", only_remote=True)


@pytest.mark.asyncio
async def test_search_hh_vacancies_creates_default_workflow_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: dict[str, Any] = {}

    class FakeBrowserService:
        hh_timeout_ms = 31_000

        def __init__(self, config: Any) -> None:
            created["config"] = config
            self.page = FakePage()

        async def run_with_hh_page(self, callback: Any) -> str:
            return await callback(self.page)

    monkeypatch.setattr("src.agents.hh.PlaywrightBrowserService", FakeBrowserService)

    result = await search_hh_vacancies(
        "python",
        settings=make_settings(
            BROWSER_HEADLESS="true",
            BROWSER_TIMEOUT_MS="31000",
            HH_BROWSER_PROFILE_DIR=".browser/custom-hh",
            HH_VACANCY_LIMIT="1",
        ),
    )

    assert "Найдено вакансий: 2" in result
    assert created["config"].headless is True
    assert created["config"].hh_timeout_ms == 31_000
    assert str(created["config"].hh_profile_dir).endswith(".browser\\custom-hh") or str(
        created["config"].hh_profile_dir
    ).endswith(".browser/custom-hh")
