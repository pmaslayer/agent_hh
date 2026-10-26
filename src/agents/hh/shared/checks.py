from __future__ import annotations

from typing import Any

LOGIN_HINT = (
    "HH.ru просит войти в аккаунт. "
    "Откройте ручную авторизацию командой `python -m scripts.hh_login`, "
    "завершите вход в видимом браузере и повторите поиск."
)

MANUAL_CHECK_HEADLESS_HINT = (
    "HH.ru просит пройти ручную проверку, но браузер запущен в невидимом режиме. "
    "Установите `BROWSER_HEADLESS=false`, запустите поиск снова и решите проверку "
    "в открывшемся Chromium."
)

MANUAL_CHECK_HINT = (
    "HH.ru просит пройти ручную проверку. "
    "Запустите `python -m scripts.hh_login`, решите проверку в открывшемся Chromium, "
    "затем закройте окно браузера и повторите поиск."
)

MANUAL_CHECK_TIMEOUT_HINT = (
    "HH.ru всё ещё показывает ручную проверку. Поиск остановлен, чтобы не сломать парсер. "
    "Решите проверку в открытом Chromium и повторите запрос."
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
        "\u0432\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 "
        "\u0430\u043a\u043a\u0430\u0443\u043d\u0442, \u0447\u0442\u043e\u0431\u044b "
        "\u043f\u0440\u043e\u0434\u043e\u043b\u0436\u0438\u0442\u044c",
    )
    return any(marker in normalized_url or marker in normalized_text for marker in login_markers)


def requires_manual_check(url: str, page_text: str, page_html: str = "") -> bool:
    normalized_url = url.lower()
    normalized_text = " ".join(page_text.lower().split())
    normalized_html = page_html.lower()
    url_markers = (
        "captcha",
        "ddos-guard",
        "/.well-known/ddos-guard/",
    )
    html_markers = (
        "ddg-captcha",
        "ddg-iframe",
        "ddos-guard",
        "/.well-known/ddos-guard/",
    )
    text_markers = (
        "\u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0430 "
        "\u0431\u0440\u0430\u0443\u0437\u0435\u0440\u0430 \u043f\u0435\u0440\u0435\u0434 "
        "\u043f\u0435\u0440\u0435\u0445\u043e\u0434\u043e\u043c",
        "\u043f\u0440\u043e\u0439\u0434\u0438\u0442\u0435 "
        "\u0440\u0443\u0447\u043d\u0443\u044e "
        "\u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0443",
        "\u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0430 "
        "\u0431\u0435\u0437\u043e\u043f\u0430\u0441\u043d\u043e\u0441\u0442\u0438",
        "\u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0434\u0438\u0442\u0435, "
        "\u0447\u0442\u043e \u0432\u044b \u043d\u0435 "
        "\u0440\u043e\u0431\u043e\u0442",
        "\u0434\u043e\u043a\u0430\u0436\u0438\u0442\u0435, \u0447\u0442\u043e "
        "\u0432\u044b \u043d\u0435 \u0440\u043e\u0431\u043e\u0442",
    )
    return (
        any(marker in normalized_url for marker in url_markers)
        or any(marker in normalized_html for marker in html_markers)
        or any(marker in normalized_text for marker in text_markers)
    )
