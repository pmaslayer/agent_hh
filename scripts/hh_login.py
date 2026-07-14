from __future__ import annotations

import asyncio

from src.config import load_settings


async def run_login() -> None:
    settings = load_settings()
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright не установлен. Установите зависимости и выполните "
            "`python -m playwright install chromium`."
        ) from exc

    profile_dir = settings.hh_browser_profile_path
    await asyncio.to_thread(profile_dir.mkdir, parents=True, exist_ok=True)

    print("Откроется Chromium с hh.ru.")
    print("Войдите в аккаунт вручную. Логин и пароль не сохраняются в .env и не передаются модели.")
    print("Когда вход завершен, вернитесь в консоль и нажмите Enter.")

    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
        )
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto("https://hh.ru/account/login", wait_until="domcontentloaded")
            await asyncio.to_thread(input)
        finally:
            await context.close()

    print(f"Сессия HH сохранена в {profile_dir}.")


def main() -> int:
    asyncio.run(run_login())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
