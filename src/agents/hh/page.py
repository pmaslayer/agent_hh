from __future__ import annotations

import asyncio
import random
import re
from typing import Any

from src.agents.hh.models import HhCollectionPolicy
from src.agents.hh.scripts import HH_NEXT_PAGE_URL_SCRIPT, build_hh_scroll_results_script

PUBLISHED_PERIOD_LABELS = {
    1: "За сутки",
    3: "За 3 дня",
    7: "За неделю",
}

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
    "закройте окно или нажмите Enter в консоли, затем повторите поиск."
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


async def wait_for_manual_check_resolution(page: Any, policy: HhCollectionPolicy) -> str | None:
    if not policy.manual_check_enabled:
        return None
    if not await _page_requires_manual_check(page):
        return None
    if not policy.manual_check_visible_browser:
        return MANUAL_CHECK_HEADLESS_HINT
    return MANUAL_CHECK_HINT


async def _page_requires_manual_check(page: Any) -> bool:
    page_text = await get_body_text(page)
    page_html = await get_page_content(page)
    return requires_manual_check(str(getattr(page, "url", "")), page_text, page_html)


async def _wait_fixed_interval(page: Any, timeout_ms: int) -> None:
    wait_for_timeout = getattr(page, "wait_for_timeout", None)
    if wait_for_timeout is not None:
        await wait_for_timeout(timeout_ms)
        return
    await asyncio.sleep(timeout_ms / 1000)


async def load_more_vacancy_cards(page: Any, policy: HhCollectionPolicy | None = None) -> None:
    policy = policy or HhCollectionPolicy()
    options = {
        "human_scroll_enabled": policy.human_scroll_enabled,
        "delay_min_ms": policy.delay_min_ms,
        "delay_max_ms": policy.delay_max_ms,
        "scroll_step_min_px": policy.scroll_step_min_px,
        "scroll_step_max_px": policy.scroll_step_max_px,
        "mid_page_pause_chance": policy.mid_page_pause_chance,
        "mid_page_delay_min_ms": policy.mid_page_delay_min_ms,
        "mid_page_delay_max_ms": policy.mid_page_delay_max_ms,
        "reverse_scroll_chance": policy.reverse_scroll_chance,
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


async def wait_like_user(page: Any, policy: HhCollectionPolicy) -> None:
    await _wait_random_range(page, policy, policy.delay_min_ms, policy.delay_max_ms)


async def wait_before_first_scroll(page: Any, policy: HhCollectionPolicy) -> None:
    await _wait_random_range(
        page,
        policy,
        policy.results_first_scroll_delay_min_ms,
        policy.results_first_scroll_delay_max_ms,
    )


async def select_published_period(
    page: Any,
    period_days: int,
    timeout_ms: int,
) -> str | None:
    """Выбирает период выдачи через интерфейс HH и подтверждает выбранное значение."""
    label = PUBLISHED_PERIOD_LABELS.get(period_days)
    if label is None:
        return f"Неизвестный период публикации: {period_days}."

    try:
        menu = page.locator('[data-qa="search-period-menu"]')
        first = getattr(menu, "first", None)
        if callable(first):
            menu = first()
        await _call_optional(menu, "wait_for", state="visible", timeout=timeout_ms)
        is_visible = getattr(menu, "is_visible", None)
        if callable(is_visible) and not await is_visible():
            raise RuntimeError("меню периода не видно")
        await _call_optional(menu, "click")

        pattern = _period_label_pattern(period_days)
        option = await _find_visible_period_option(page, pattern, timeout_ms)
        await _call_optional(option, "click")
        try:
            await _call_optional(
                page,
                "wait_for_load_state",
                "domcontentloaded",
                timeout=timeout_ms,
            )
        except Exception:  # noqa: BLE001
            pass

        if not await _period_is_selected(menu, pattern, timeout_ms):
            raise RuntimeError("выбранный период не отобразился в меню")
    except Exception as exc:  # noqa: BLE001
        return (
            f"Не удалось применить период публикации «{label}» через интерфейс HH.ru: {exc}. "
            "Вакансии не собраны."
        )
    return None


def _period_label_pattern(period_days: int) -> re.Pattern[str]:
    periods = {
        1: r"(?:сутки|(?:последни[ей]\s+)?(?:24\s+часа|день))",
        3: r"(?:последние\s+)?(?:3|три)\s+дня",
        7: r"(?:(?:последнюю\s+)?неделю|(?:последние\s+)?7\s+дней)",
    }
    return re.compile(r"^\s*(?:за\s+)?" + periods[period_days] + r"\s*$", re.IGNORECASE)


async def _find_visible_period_option(page: Any, pattern: re.Pattern[str], timeout_ms: int) -> Any:
    matches = page.get_by_text(pattern, exact=True)
    for _ in range(max(1, timeout_ms // 100)):
        all_matches = getattr(matches, "all", None)
        candidates = await all_matches() if callable(all_matches) else [matches]
        for candidate in candidates:
            if await candidate.is_visible():
                return candidate
        await _wait_fixed_interval(page, 100)
    raise RuntimeError("видимый пункт периода не найден в открытом меню")


async def _period_is_selected(menu: Any, pattern: re.Pattern[str], timeout_ms: int) -> bool:
    attempts = max(1, min(timeout_ms, 5_000) // 100)
    for _ in range(attempts):
        try:
            menu_text = await _call_optional(menu, "inner_text", timeout=1_000)
        except Exception:  # noqa: BLE001
            menu_text = ""
        if pattern.fullmatch(" ".join(str(menu_text).split())):
            return True
        await _wait_fixed_interval(getattr(menu, "page", menu), 100)
    return False


async def maybe_wait_page_dwell(page: Any, policy: HhCollectionPolicy) -> None:
    if not policy.human_scroll_enabled:
        return
    if random.random() >= policy.page_dwell_chance:
        return
    await _wait_random_range(
        page,
        policy,
        policy.page_dwell_delay_min_ms,
        policy.page_dwell_delay_max_ms,
    )


async def _wait_random_range(
    page: Any,
    policy: HhCollectionPolicy,
    delay_min_ms: int,
    delay_max_ms: int,
) -> None:
    if not policy.human_scroll_enabled:
        return
    wait_for_timeout = getattr(page, "wait_for_timeout", None)
    if wait_for_timeout is None:
        return
    delay_ms = random.randint(delay_min_ms, delay_max_ms)
    if delay_ms <= 0:
        return
    await wait_for_timeout(delay_ms)


async def search_via_hh_ui(
    page: Any,
    query: str,
    policy: HhCollectionPolicy,
    timeout_ms: int,
    fallback_url: str,
) -> str | None:
    await _goto_hh_home(page, timeout_ms)
    manual_check_message = await wait_for_manual_check_resolution(page, policy)
    if manual_check_message is not None:
        return manual_check_message

    await wait_like_user(page, policy)
    try:
        search_input = await _find_search_input(page)
    except Exception:  # noqa: BLE001
        return await _open_results_fallback(page, fallback_url, policy, timeout_ms)
    await wait_like_user(page, policy)
    await _call_optional(search_input, "click")
    await _call_optional(search_input, "fill", "")
    await _call_optional(
        search_input,
        "type",
        query,
        delay=random.randint(45, 140),
    )
    await _call_optional(search_input, "press", "Enter")
    if await _wait_for_results_signal(page, policy, timeout_ms):
        return await wait_for_manual_check_resolution(page, policy)

    if await _click_search_button(page):
        if await _wait_for_results_signal(page, policy, timeout_ms):
            return await wait_for_manual_check_resolution(page, policy)

    return await _open_results_fallback(page, fallback_url, policy, timeout_ms)


async def _goto_hh_home(page: Any, timeout_ms: int) -> None:
    await page.goto("https://hh.ru", wait_until="commit", timeout=timeout_ms)
    try:
        await _call_optional(page, "wait_for_load_state", "domcontentloaded", timeout=5_000)
    except Exception:  # noqa: BLE001
        pass


async def _open_results_fallback(
    page: Any,
    fallback_url: str,
    policy: HhCollectionPolicy,
    timeout_ms: int,
) -> str | None:
    await page.goto(fallback_url, wait_until="commit", timeout=timeout_ms)
    try:
        await _call_optional(page, "wait_for_load_state", "domcontentloaded", timeout=5_000)
    except Exception:  # noqa: BLE001
        pass
    manual_check_message = await wait_for_manual_check_resolution(page, policy)
    if manual_check_message is not None:
        return manual_check_message
    if not await _looks_like_results_page(page):
        raise RuntimeError("HH.ru не показал выдачу вакансий.")
    return None


async def click_next_results_page(page: Any, policy: HhCollectionPolicy) -> bool:
    for selector in ('a[data-qa="pager-next"]', 'a[rel="next"]'):
        try:
            locator = page.locator(selector)
            first = getattr(locator, "first", None)
            if callable(first):
                locator = first()
            is_visible = getattr(locator, "is_visible", None)
            if callable(is_visible) and not await is_visible():
                continue
            before_url = str(getattr(page, "url", ""))
            await _call_optional(locator, "scroll_into_view_if_needed")
            await _call_optional(locator, "click")
            await _call_optional(page, "wait_for_load_state", "domcontentloaded")
            after_url = str(getattr(page, "url", ""))
            if after_url and after_url != before_url:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


async def _find_search_input(page: Any) -> Any:
    selectors = (
        'input[data-qa="search-input"]',
        'input[data-qa="vacancysearch__keywords-input"]',
        'input[name="text"]',
        'input[type="search"]',
    )
    last_error: Exception | None = None
    for selector in selectors:
        try:
            locator = page.locator(selector)
            first = getattr(locator, "first", None)
            if callable(first):
                locator = first()
            await _call_optional(locator, "wait_for", state="visible", timeout=5_000)
            return locator
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    if last_error is not None:
        raise last_error
    raise RuntimeError("HH search input was not found")


async def _click_search_button(page: Any) -> bool:
    selectors = (
        'button[data-qa="search-button"]',
        'button[data-qa="vacancysearch__keywords-search-button"]',
        'button[type="submit"]',
        'input[type="submit"]',
    )
    for selector in selectors:
        try:
            locator = page.locator(selector)
            first = getattr(locator, "first", None)
            if callable(first):
                locator = first()
            is_visible = getattr(locator, "is_visible", None)
            if callable(is_visible) and not await is_visible():
                continue
            await _call_optional(locator, "click")
            return True
        except Exception:  # noqa: BLE001
            continue
    return False


async def _wait_for_results_signal(
    page: Any,
    policy: HhCollectionPolicy,
    timeout_ms: int,
) -> bool:
    try:
        await _call_optional(page, "wait_for_load_state", "domcontentloaded", timeout=timeout_ms)
    except Exception:  # noqa: BLE001
        pass
    if await _looks_like_results_page(page) or await _page_requires_manual_check(page):
        return True

    poll_ms = min(policy.manual_check_poll_ms, 500)
    attempts = max(1, min(timeout_ms, 5_000) // max(poll_ms, 1))
    for _ in range(attempts):
        await _wait_fixed_interval(page, poll_ms)
        if await _looks_like_results_page(page) or await _page_requires_manual_check(page):
            return True
    return False


async def _looks_like_results_page(page: Any) -> bool:
    current_url = str(getattr(page, "url", "")).lower()
    if "/search/vacancy" in current_url:
        return True

    page_text = (await get_body_text(page)).lower()
    page_html = (await get_page_content(page)).lower()
    result_markers = (
        "vacancy-serp__vacancy",
        "serp-item__title",
        "pager-next",
        "vacancy-card",
        "/vacancy/",
        "\u043d\u0430\u0439\u0434\u0435\u043d",
        "\u0432\u0430\u043a\u0430\u043d\u0441",
    )
    return any(marker in page_text or marker in page_html for marker in result_markers)


async def _call_optional(target: Any, method_name: str, *args: Any, **kwargs: Any) -> Any:
    method = getattr(target, method_name, None)
    if method is None:
        return None
    return await method(*args, **kwargs)
