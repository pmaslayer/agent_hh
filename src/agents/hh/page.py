from __future__ import annotations

from typing import Any

from src.agents.hh.models import HhCollectionPolicy
from src.agents.hh.scripts import HH_NEXT_PAGE_URL_SCRIPT, build_hh_scroll_results_script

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


async def load_more_vacancy_cards(page: Any, policy: HhCollectionPolicy | None = None) -> None:
    policy = policy or HhCollectionPolicy()
    options = {
        "human_scroll_enabled": policy.human_scroll_enabled,
        "delay_min_ms": policy.delay_min_ms,
        "delay_max_ms": policy.delay_max_ms,
        "scroll_step_min_px": policy.scroll_step_min_px,
        "scroll_step_max_px": policy.scroll_step_max_px,
    }
    try:
        await page.evaluate(build_hh_scroll_results_script(options))
    except Exception:  # noqa: BLE001
        return


async def get_next_results_page_url(page: Any) -> str | None:
    try:
        next_url = await page.evaluate(HH_NEXT_PAGE_URL_SCRIPT)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(next_url, str):
        return None
    next_url = next_url.strip()
    return next_url or None
