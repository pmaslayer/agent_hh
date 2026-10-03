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


class FakeLocator:
    def __init__(self, page: FakePage, selector: str) -> None:
        self.page = page
        self.selector = selector

    @property
    def first(self) -> FakeLocator:
        return self

    async def wait_for(self, **kwargs: Any) -> None:
        self.page.actions.append(("wait_for", self.selector, kwargs))
        if self.selector in self.page.missing_selectors:
            raise RuntimeError(f"selector not found: {self.selector}")

    async def inner_text(self, **kwargs: int) -> str:
        assert kwargs["timeout"] == 5_000
        return self.page.text

    async def click(self) -> None:
        self.page.actions.append(("click", self.selector))
        if self.selector in self.page.failing_click_selectors:
            raise RuntimeError(f"click failed: {self.selector}")
        if self.selector in ('a[data-qa="pager-next"]', 'a[rel="next"]'):
            self.page.next_click_calls += 1
            next_url = self.page.consume_click_next_url()
            if next_url is None:
                raise RuntimeError("next page is missing")
            self.page.url = next_url

    async def fill(self, value: str, **kwargs: int) -> None:
        assert kwargs["timeout"] > 0
        self.page.actions.append(("fill", self.selector, value))
        self.page.search_value = value

    async def type(self, value: str, **kwargs: Any) -> None:
        self.page.actions.append(("type", self.selector, value, kwargs))
        self.page.search_value += value

    async def press(self, key: str) -> None:
        self.page.actions.append(("press", self.selector, key))
        if key == "Enter":
            area_param = ""
            if "area=" in self.page.url:
                area_code = self.page.url.split("area=", 1)[1].split("&", 1)[0].split("#", 1)[0]
                area_param = f"&area={area_code}"
            self.page.url = (
                f"https://hh.ru/search/vacancy?text={self.page.search_value}{area_param}"
            )

    async def scroll_into_view_if_needed(self, **kwargs: int) -> None:
        self.page.actions.append(("scroll_into_view_if_needed", self.selector))

    async def is_visible(self) -> bool:
        self.page.actions.append(("is_visible", self.selector))
        if self.selector in self.page.visibility_error_selectors:
            raise RuntimeError(f"visibility check failed: {self.selector}")
        return self.selector not in self.page.hidden_selectors


class FakePage:
    def __init__(self, *, text: str = "Найдено 2 вакансии") -> None:
        self.url = "about:blank"
        self.goto_calls: list[str] = []
        self.actions: list[tuple[Any, ...]] = []
        self.text = text
        self.evaluate_calls = 0
        self.scroll_calls = 0
        self.scroll_count_reads = 0
        self.scroll_position = 1000
        self.mouse = self
        self.wait_calls: list[int] = []
        self.load_state_calls: list[str] = []
        self.search_value = ""
        self.next_click_calls = 0
        self.click_next_urls: list[str | None] = []
        self.failing_click_selectors: set[str] = set()
        self.hidden_selectors: set[str] = set()
        self.visibility_error_selectors: set[str] = set()
        self.missing_selectors: set[str] = set()
        self.html = (
            '<html><body><div data-qa="vacancy-serp__vacancy">Python Developer</div></body></html>'
        )

    async def move(self, x: float, y: float) -> None:
        pass

    async def wheel(self, x: float, y: float) -> None:
        self.scroll_position = max(0, min(1500, self.scroll_position + y))

    def evaluate_scroll(self, script: str) -> Any:
        if "document.querySelectorAll" in script and script.endswith(".length"):
            if self.scroll_count_reads % 3 == 0:
                self.scroll_calls += 1
            self.scroll_count_reads += 1
            return 50
        if script == "() => [innerWidth, innerHeight]":
            return [1280, 720]
        if script.startswith("() => [scrollX, scrollY,"):
            return [0, self.scroll_position, 1500]
        if "window.scrollTo" in script:
            return 0
        return None

    async def goto(self, url: str, *, wait_until: str, **kwargs: int) -> None:
        self.goto_calls.append(f"{url}:{wait_until}:{kwargs['timeout']}")
        self.actions.append(("goto", url, wait_until, kwargs["timeout"]))
        self.url = url

    def locator(self, selector: str) -> FakeLocator:
        self.actions.append(("locator", selector))
        return FakeLocator(self, selector)

    async def wait_for_timeout(self, timeout_ms: int) -> None:
        self.wait_calls.append(timeout_ms)
        self.actions.append(("wait_for_timeout", timeout_ms))

    async def wait_for_load_state(self, state: str, **kwargs: Any) -> None:
        self.load_state_calls.append(state)
        self.actions.append(("wait_for_load_state", state, kwargs))

    def consume_click_next_url(self) -> str | None:
        if not self.click_next_urls:
            return None
        return self.click_next_urls.pop(0)

    async def content(self) -> str:
        return self.html

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        if "window.scrollBy" in script:
            self.scroll_position = max(0, min(1500, self.scroll_position + arg))
            return None
        scroll_result = self.evaluate_scroll(script)
        if scroll_result is not None:
            return scroll_result
        assert "vacancy-serp__vacancy" in script
        self.actions.append(("evaluate", script))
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
