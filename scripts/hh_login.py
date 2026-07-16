from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from src.browser import BrowserRuntimeConfig, PlaywrightBrowserService, PlaywrightUnavailableError
from src.config import load_settings


async def run_login() -> None:
    settings = load_settings()
    profile_dir = settings.hh_browser_profile_path

    print("Откроется Chromium с hh.ru.")
    print("Войдите в аккаунт вручную. Логин и пароль не сохраняются в .env и не передаются модели.")
    print("Когда вход завершен, вернитесь в консоль и нажмите Enter.")

    browser_service = PlaywrightBrowserService(
        BrowserRuntimeConfig.from_settings(settings).with_headless(False)
    )
    try:
        await browser_service.run_with_hh_page(_open_login_page_and_wait)
    except PlaywrightUnavailableError as exc:
        raise RuntimeError(str(exc)) from exc

    print(f"Сессия HH сохранена в {profile_dir}.")


async def _open_login_page_and_wait(page: Any) -> None:
    await page.goto("https://hh.ru/account/login", wait_until="domcontentloaded")
    await _wait_for_login_confirmation(page)


async def _wait_for_login_confirmation(
    page: Any,
    *,
    input_func: Callable[[], str] = input,
) -> None:
    try:
        await asyncio.to_thread(input_func)
    except EOFError:
        print(
            "Консольный ввод недоступен. Окно Chromium останется открытым: "
            "войдите в HH, затем закройте окно браузера вручную."
        )
        await _wait_for_page_close(page)


async def _wait_for_page_close(page: Any) -> None:
    wait_for_event = getattr(page, "wait_for_event", None)
    if wait_for_event is not None:
        await wait_for_event("close")
        return

    while True:
        is_closed = getattr(page, "is_closed", None)
        if callable(is_closed) and is_closed():
            return
        await asyncio.sleep(1)


def main() -> int:
    asyncio.run(run_login())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
