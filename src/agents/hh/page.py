from __future__ import annotations

from typing import Any

from src.agents.hh.scripts import HH_SCROLL_RESULTS_SCRIPT

LOGIN_HINT = (
    "HH.ru просит войти в аккаунт или пройти проверку. "
    "Откройте ручную авторизацию командой `python -m scripts.hh_login`, "
    "завершите вход в видимом браузере и повторите поиск."
)


async def get_body_text(page: Any) -> str:
    try:
        return await page.locator("body").inner_text(timeout=5_000)
    except Exception:  # noqa: BLE001
        return ""


async def get_page_content(page: Any) -> str:
    try:
        return await page.content()
    except Exception:  # noqa: BLE001
        return ""


def requires_manual_login(url: str, page_text: str) -> bool:
    normalized_url = url.lower()
    normalized_text = " ".join(page_text.lower().split())
    login_markers = (
        "account/login",
        "account/signup",
        "captcha",
        "проверка безопасности",
        "войдите в аккаунт, чтобы продолжить",
        "подтвердите, что вы не робот",
        "докажите, что вы не робот",
    )
    return any(marker in normalized_url or marker in normalized_text for marker in login_markers)


async def load_more_vacancy_cards(page: Any) -> None:
    try:
        await page.evaluate(HH_SCROLL_RESULTS_SCRIPT)
    except Exception:  # noqa: BLE001
        return
