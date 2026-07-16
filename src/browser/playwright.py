from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, TypeVar

from src.config import Settings

T = TypeVar("T")
BrowserPageCallback = Callable[[Any], Awaitable[T]]


class PlaywrightUnavailableError(RuntimeError):
    pass


@dataclass(frozen=True)
class BrowserRuntimeConfig:
    headless: bool
    timeout_ms: int
    debug_enabled: bool
    debug_dir: Path
    hh_profile_dir: Path
    hh_timeout_ms: int

    @classmethod
    def from_settings(cls, settings: Settings) -> BrowserRuntimeConfig:
        return cls(
            headless=settings.browser_headless,
            timeout_ms=settings.browser_timeout_ms,
            debug_enabled=settings.browser_debug_enabled,
            debug_dir=settings.browser_debug_path,
            hh_profile_dir=settings.hh_browser_profile_path,
            hh_timeout_ms=settings.effective_hh_search_timeout_ms,
        )

    def with_headless(self, headless: bool) -> BrowserRuntimeConfig:
        return BrowserRuntimeConfig(
            headless=headless,
            timeout_ms=self.timeout_ms,
            debug_enabled=self.debug_enabled,
            debug_dir=self.debug_dir,
            hh_profile_dir=self.hh_profile_dir,
            hh_timeout_ms=self.hh_timeout_ms,
        )


class PlaywrightBrowserService:
    def __init__(
        self,
        config: BrowserRuntimeConfig,
        *,
        playwright_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._config = config
        self._playwright_factory = playwright_factory

    @property
    def timeout_ms(self) -> int:
        return self._config.timeout_ms

    @property
    def hh_timeout_ms(self) -> int:
        return self._config.hh_timeout_ms

    async def run_with_page(self, callback: BrowserPageCallback[T]) -> T:
        factory = self._load_playwright_factory()
        page: Any | None = None
        async with factory() as playwright:
            browser = await playwright.chromium.launch(headless=self._config.headless)
            context = await browser.new_context()
            try:
                page = await context.new_page()
                return await callback(page)
            except Exception as exc:
                await self._save_debug_artifacts(page, exc, label="browser")
                raise
            finally:
                await self._close_quietly(context)
                await self._close_quietly(browser)

    async def run_with_hh_page(self, callback: BrowserPageCallback[T]) -> T:
        factory = self._load_playwright_factory()
        await asyncio.to_thread(self._config.hh_profile_dir.mkdir, parents=True, exist_ok=True)
        page: Any | None = None
        async with factory() as playwright:
            context = await playwright.chromium.launch_persistent_context(
                user_data_dir=str(self._config.hh_profile_dir),
                headless=self._config.headless,
            )
            try:
                page = await context.new_page()
                bring_to_front = getattr(page, "bring_to_front", None)
                if bring_to_front is not None:
                    await bring_to_front()
                return await callback(page)
            except Exception as exc:
                await self._save_debug_artifacts(page, exc, label="hh")
                raise
            finally:
                await self._close_quietly(context)

    def _load_playwright_factory(self) -> Callable[[], Any]:
        if self._playwright_factory is not None:
            return self._playwright_factory
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise PlaywrightUnavailableError(
                "Playwright не установлен. Установите зависимости и выполните "
                "`python -m playwright install chromium`."
            ) from exc
        return async_playwright

    async def _save_debug_artifacts(
        self, page: Any | None, error: Exception, *, label: str
    ) -> None:
        if not self._config.debug_enabled or page is None:
            return

        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target_dir = self._config.debug_dir / f"{timestamp}-{label}"
        await asyncio.to_thread(target_dir.mkdir, parents=True, exist_ok=True)

        url = str(getattr(page, "url", ""))
        await asyncio.to_thread((target_dir / "current_url.txt").write_text, url, encoding="utf-8")
        await asyncio.to_thread(
            (target_dir / "error.txt").write_text,
            f"{type(error).__name__}: {error}",
            encoding="utf-8",
        )

        try:
            html = await page.content()
        except Exception as exc:  # noqa: BLE001
            html = f"Не удалось получить HTML страницы: {type(exc).__name__}: {exc}"
        await asyncio.to_thread((target_dir / "page.html").write_text, html, encoding="utf-8")

        try:
            await page.screenshot(path=str(target_dir / "screenshot.png"), full_page=True)
        except Exception as exc:  # noqa: BLE001
            await asyncio.to_thread(
                (target_dir / "screenshot_error.txt").write_text,
                f"Не удалось сохранить скриншот: {type(exc).__name__}: {exc}",
                encoding="utf-8",
            )

    async def _close_quietly(self, resource: Any) -> None:
        try:
            await resource.close()
        except Exception:  # noqa: BLE001
            pass
