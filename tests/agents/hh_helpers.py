from __future__ import annotations

from typing import Any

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
