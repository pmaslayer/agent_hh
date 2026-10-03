from __future__ import annotations

import asyncio
from typing import Any

from src.browser import BrowserRuntimeConfig, PlaywrightBrowserService, PlaywrightUnavailableError
from src.config import load_settings


async def run_login() -> None:
    settings = load_settings()
    profile_dir = settings.hh_browser_profile_path

    print("Откроется Chromium с hh.ru.")
    print("Войдите в аккаунт вручную. Логин и пароль не сохраняются в .env и не передаются модели.")
    print("Когда вход завершен, закройте окно Chromium. Время входа не ограничено.")

    browser_service = PlaywrightBrowserService(
        BrowserRuntimeConfig.from_settings(settings).with_headless(False)
    )
    try:
        await browser_service.run_with_hh_page(_open_login_page_and_wait)
    except PlaywrightUnavailableError as exc:
        raise RuntimeError(str(exc)) from exc

    print(f"Сессия HH сохранена в {profile_dir}.")


async def _open_login_page_and_wait(page: Any) -> None:
    await page.goto("https://hh.ru/account/login", wait_until="commit")
    await _wait_for_browser_close(page.context)


async def _wait_for_browser_close(context: Any) -> None:
    wait_for_event = getattr(context, "wait_for_event", None)
    if wait_for_event is not None:
        await wait_for_event("close", timeout=0)
        return

    while True:
        is_closed = getattr(context, "is_closed", None)
        if callable(is_closed) and is_closed():
            return
        await asyncio.sleep(1)


def main() -> int:
    asyncio.run(run_login())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
