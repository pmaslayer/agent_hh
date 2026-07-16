from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from src.browser import BrowserRuntimeConfig, PlaywrightBrowserService


@pytest.fixture
def work_path() -> Path:
    path = Path("tmppytest-agent-hh") / "browser-service" / uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    return path


class FakePage:
    def __init__(self) -> None:
        self.url = "https://example.test/current"
        self.screenshot_calls: list[dict[str, Any]] = []
        self.bring_to_front_calls = 0

    async def bring_to_front(self) -> None:
        self.bring_to_front_calls += 1

    async def content(self) -> str:
        return "<html><body>debug</body></html>"

    async def screenshot(self, **kwargs: Any) -> None:
        self.screenshot_calls.append(kwargs)
        await asyncio.to_thread(Path(kwargs["path"]).write_bytes, b"png")


class FakeContext:
    def __init__(self, *, pages: list[FakePage] | None = None) -> None:
        self.pages = pages or []
        self.closed = False
        self.created_pages = 0

    async def new_page(self) -> FakePage:
        self.created_pages += 1
        page = FakePage()
        self.pages.append(page)
        return page

    async def close(self) -> None:
        self.closed = True


class FakeBrowser:
    def __init__(self, context: FakeContext) -> None:
        self.context = context
        self.closed = False

    async def new_context(self) -> FakeContext:
        return self.context

    async def close(self) -> None:
        self.closed = True


class FakeChromium:
    def __init__(self) -> None:
        self.launch_calls: list[dict[str, Any]] = []
        self.persistent_calls: list[dict[str, Any]] = []
        self.normal_context = FakeContext()
        self.normal_browser = FakeBrowser(self.normal_context)
        self.persistent_context = FakeContext(pages=[FakePage()])

    async def launch(self, **kwargs: Any) -> FakeBrowser:
        self.launch_calls.append(kwargs)
        return self.normal_browser

    async def launch_persistent_context(self, **kwargs: Any) -> FakeContext:
        self.persistent_calls.append(kwargs)
        return self.persistent_context


class FakePlaywright:
    def __init__(self, chromium: FakeChromium) -> None:
        self.chromium = chromium


class FakePlaywrightContextManager:
    def __init__(self, chromium: FakeChromium) -> None:
        self.chromium = chromium

    async def __aenter__(self) -> FakePlaywright:
        return FakePlaywright(self.chromium)

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        return None


def make_service(
    work_path: Path,
    *,
    chromium: FakeChromium,
    debug_enabled: bool = False,
) -> PlaywrightBrowserService:
    config = BrowserRuntimeConfig(
        headless=True,
        timeout_ms=12_345,
        debug_enabled=debug_enabled,
        debug_dir=work_path / "debug",
        hh_profile_dir=work_path / "profile",
        hh_timeout_ms=54_321,
    )
    return PlaywrightBrowserService(
        config,
        playwright_factory=lambda: FakePlaywrightContextManager(chromium),
    )


@pytest.mark.asyncio
async def test_browser_service_runs_regular_context_and_closes_it(work_path: Path) -> None:
    chromium = FakeChromium()
    service = make_service(work_path, chromium=chromium)

    async def callback(page: FakePage) -> str:
        assert page is chromium.normal_context.pages[0]
        return "ok"

    result = await service.run_with_page(callback)

    assert result == "ok"
    assert chromium.launch_calls == [{"headless": True}]
    assert chromium.normal_context.closed is True
    assert chromium.normal_browser.closed is True
    assert service.timeout_ms == 12_345


@pytest.mark.asyncio
async def test_browser_service_runs_hh_persistent_context(work_path: Path) -> None:
    chromium = FakeChromium()
    service = make_service(work_path, chromium=chromium)

    restored_page = chromium.persistent_context.pages[0]

    async def callback(page: FakePage) -> str:
        assert page is chromium.persistent_context.pages[1]
        assert page is not restored_page
        assert page.bring_to_front_calls == 1
        return "hh"

    result = await service.run_with_hh_page(callback)

    assert result == "hh"
    assert chromium.persistent_context.created_pages == 1
    assert chromium.persistent_calls == [
        {"user_data_dir": str(work_path / "profile"), "headless": True}
    ]
    assert chromium.persistent_context.closed is True
    assert (work_path / "profile").exists()
    assert service.hh_timeout_ms == 54_321


@pytest.mark.asyncio
async def test_browser_service_closes_resources_on_error(work_path: Path) -> None:
    chromium = FakeChromium()
    service = make_service(work_path, chromium=chromium)

    async def callback(page: FakePage) -> str:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        await service.run_with_page(callback)

    assert chromium.normal_context.closed is True
    assert chromium.normal_browser.closed is True


@pytest.mark.asyncio
async def test_browser_service_saves_debug_only_when_enabled(work_path: Path) -> None:
    chromium = FakeChromium()
    service = make_service(work_path, chromium=chromium, debug_enabled=True)

    async def callback(page: FakePage) -> str:
        raise RuntimeError("debug boom")

    with pytest.raises(RuntimeError, match="debug boom"):
        await service.run_with_page(callback)

    debug_dirs = list((work_path / "debug").iterdir())
    assert len(debug_dirs) == 1
    debug_dir = debug_dirs[0]
    assert (debug_dir / "current_url.txt").read_text(encoding="utf-8") == (
        "https://example.test/current"
    )
    assert "debug boom" in (debug_dir / "error.txt").read_text(encoding="utf-8")
    assert "<body>debug</body>" in (debug_dir / "page.html").read_text(encoding="utf-8")
    assert (debug_dir / "screenshot.png").read_bytes() == b"png"

    chromium_without_debug = FakeChromium()
    service_without_debug = make_service(work_path, chromium=chromium_without_debug)
    with pytest.raises(RuntimeError):
        await service_without_debug.run_with_page(callback)

    assert len(list((work_path / "debug").iterdir())) == 1
