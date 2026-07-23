from __future__ import annotations

from typing import Any
from urllib.parse import urljoin

from src.agents.hh.policy import (
    find_visible_locator_by_role,
    find_visible_locator_by_selectors,
    find_visible_locator_by_text,
)


async def page_contains_response_button_marker(page: Any) -> bool:
    page_html = (await _page_content(page)).lower()
    markers = (
        "vacancy-response-link-top",
        "vacancy-response-link",
        "/applicant/vacancy_response",
        "vacancy-response",
        "vacancy-serp__vacancy_response",
    )
    return any(marker in page_html for marker in markers)


async def _page_content(page: Any) -> str:
    content = getattr(page, "content", None)
    if content is None:
        return ""
    try:
        return str(await content())
    except Exception:  # noqa: BLE001
        return ""


async def locator_href(locator: Any) -> str | None:
    get_attribute = getattr(locator, "get_attribute", None)
    if get_attribute is None:
        return None
    try:
        href = await get_attribute("href")
    except Exception:  # noqa: BLE001
        return None
    return href if isinstance(href, str) and href.strip() else None


async def follow_response_href_if_needed(
    page: Any,
    href: str | None,
    vacancy_url: str,
    timeout_ms: int,
    *,
    success_markers: tuple[str, ...],
    manual_form_markers: tuple[str, ...],
) -> None:
    if href is None or "/applicant/vacancy_response" not in href:
        return
    current_url = str(getattr(page, "url", ""))
    if "/applicant/vacancy_response" in current_url:
        return
    page_text = " ".join((await _body_text(page)).lower().split())
    markers = success_markers + manual_form_markers
    if any(marker.lower() in page_text for marker in markers):
        return
    await page.goto(urljoin(vacancy_url, href), wait_until="domcontentloaded", timeout=timeout_ms)


async def _body_text(page: Any) -> str:
    locator_method = getattr(page, "locator", None)
    if locator_method is None:
        return ""
    try:
        body = locator_method("body")
        inner_text = getattr(body, "inner_text", None)
        if inner_text is None:
            return ""
        return str(await inner_text(timeout=5_000))
    except TypeError:
        return str(await page.locator("body").inner_text())
    except Exception:  # noqa: BLE001
        return ""


async def find_locator_by_selectors(page: Any, selectors: tuple[str, ...]) -> Any | None:
    locator, _ = await find_visible_locator_by_selectors(page, selectors)
    return locator


async def find_locator_by_text(page: Any, texts: tuple[str, ...]) -> Any | None:
    for text in texts:
        for role in ("button", "link"):
            role_locator = await find_visible_locator_by_role(page, role, text)
            if role_locator is not None:
                return role_locator

        text_locator = await find_visible_locator_by_text(page, text)
        if text_locator is not None:
            return text_locator

        for selector in (
            f'a:has-text("{text}")',
            f'button:has-text("{text}")',
            f'text="{text}"',
            f"text={text}",
        ):
            locator, _ = await find_visible_locator_by_selectors(page, (selector,))
            if locator is not None:
                return locator
    return None
