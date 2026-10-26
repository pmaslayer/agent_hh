from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from src.agents.hh.shared.public import (
    LOGIN_HINT,
    MANUAL_CHECK_HEADLESS_HINT,
    MANUAL_CHECK_HINT,
    HhCollectionPolicy,
    get_body_text,
    get_page_content,
    requires_manual_check,
    requires_manual_login,
)

ManualCheckNotifier = Callable[[str], Awaitable[None]]


class HhResponseStop(RuntimeError):
    pass


async def raise_if_manual_stop_needed(page: Any, policy: HhCollectionPolicy) -> None:
    page_text = await get_body_text(page)
    url = str(getattr(page, "url", ""))
    if requires_manual_login(url, page_text):
        raise HhResponseStop(LOGIN_HINT)
    manual_check_message = await wait_for_manual_check_resolution(page, policy)
    if manual_check_message is not None:
        raise HhResponseStop(manual_check_message)


async def respond_with_manual_check[ResponseItemT](
    *,
    page: Any,
    url: str,
    policy: HhCollectionPolicy,
    respond: Callable[[], Awaitable[ResponseItemT]],
    notifier: ManualCheckNotifier | None,
) -> ResponseItemT:
    deadline: float | None = None
    retries = 0
    while True:
        try:
            return await respond()
        except HhResponseStop as exc:
            if retries >= 3:
                raise HhResponseStop(
                    "HH повторно запросил ручную проверку для одной вакансии."
                ) from exc
            if deadline is None:
                deadline = time.monotonic() + policy.manual_check_timeout_ms / 1000
            stop_reason = await _wait_for_manual_action(
                page=page,
                url=url,
                policy=policy,
                notifier=notifier,
                deadline=deadline,
                original_reason=str(exc),
            )
            if stop_reason is not None:
                raise HhResponseStop(stop_reason) from exc
            retries += 1


async def _wait_for_manual_action(
    *,
    page: Any,
    url: str,
    policy: HhCollectionPolicy,
    notifier: ManualCheckNotifier | None,
    deadline: float,
    original_reason: str,
) -> str | None:
    if (
        not policy.manual_check_enabled
        or not policy.manual_check_visible_browser
        or notifier is None
    ):
        return original_reason

    minutes = policy.manual_check_timeout_ms / 60_000
    try:
        await notifier(
            f"HH.ru требует ручного действия для вакансии {url}. "
            "Пройдите проверку в уже открытом Chromium и не закрывайте окно. "
            f"Бот подождёт до {minutes:g} мин и продолжит отклики автоматически."
        )
    except Exception as exc:  # noqa: BLE001
        return f"Не удалось отправить уведомление о ручной проверке: {exc}"

    clear_checks = 0
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "Время ожидания ручной проверки HH.ru истекло."
        await asyncio.sleep(min(policy.manual_check_poll_ms / 1000, remaining))
        page_text = await get_body_text(page)
        page_url = str(getattr(page, "url", ""))
        if requires_manual_login(page_url, page_text):
            clear_checks = 0
            continue
        if await wait_for_manual_check_resolution(page, policy) is not None:
            clear_checks = 0
            continue
        clear_checks += 1
        if clear_checks >= 2:
            return None


async def wait_for_manual_check_resolution(page: Any, policy: HhCollectionPolicy) -> str | None:
    if not policy.manual_check_enabled:
        return None
    page_text = await get_body_text(page)
    page_html = await get_page_content(page)
    if not requires_manual_check(str(getattr(page, "url", "")), page_text, page_html):
        return None
    return MANUAL_CHECK_HINT if policy.manual_check_visible_browser else MANUAL_CHECK_HEADLESS_HINT
