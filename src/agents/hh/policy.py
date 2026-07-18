from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.agents.hh.models import HhCollectionPolicy
from src.config import Settings


@dataclass(frozen=True)
class HhLocatorDiagnostics:
    selector: str
    candidates_found: int
    visible_found: int


def collection_policy_from_settings(settings: Settings) -> HhCollectionPolicy:
    return HhCollectionPolicy(
        human_scroll_enabled=settings.hh_human_scroll_enabled,
        use_ui_search=settings.hh_use_ui_search,
        click_next_page=settings.hh_click_next_page,
        manual_check_enabled=settings.hh_manual_check_enabled,
        manual_check_visible_browser=not settings.browser_headless,
        manual_check_timeout_ms=settings.hh_manual_check_timeout_ms,
        manual_check_poll_ms=settings.hh_manual_check_poll_ms,
        delay_min_ms=settings.hh_human_delay_min_ms,
        delay_max_ms=settings.hh_human_delay_max_ms,
        results_first_scroll_delay_min_ms=settings.hh_results_first_scroll_delay_min_ms,
        results_first_scroll_delay_max_ms=settings.hh_results_first_scroll_delay_max_ms,
        mid_page_pause_chance=settings.hh_mid_page_pause_chance,
        mid_page_delay_min_ms=settings.hh_mid_page_delay_min_ms,
        mid_page_delay_max_ms=settings.hh_mid_page_delay_max_ms,
        page_dwell_chance=settings.hh_page_dwell_chance,
        page_dwell_delay_min_ms=settings.hh_page_dwell_delay_min_ms,
        page_dwell_delay_max_ms=settings.hh_page_dwell_delay_max_ms,
        reverse_scroll_chance=settings.hh_reverse_scroll_chance,
        scroll_step_min_px=settings.hh_scroll_step_min_px,
        scroll_step_max_px=settings.hh_scroll_step_max_px,
    )


async def find_visible_locator_by_selectors(
    page: Any,
    selectors: tuple[str, ...],
) -> tuple[Any | None, list[HhLocatorDiagnostics]]:
    diagnostics: list[HhLocatorDiagnostics] = []
    for selector in selectors:
        try:
            locator = page.locator(selector)
        except Exception:  # noqa: BLE001
            diagnostics.append(HhLocatorDiagnostics(selector, 0, 0))
            continue
        visible_locator, selector_diagnostics = await first_visible_locator(locator, selector)
        diagnostics.append(selector_diagnostics)
        if visible_locator is not None:
            return visible_locator, diagnostics
    return None, diagnostics


async def find_visible_locator_by_role(page: Any, role: str, name: str) -> Any | None:
    get_by_role = getattr(page, "get_by_role", None)
    if get_by_role is None:
        return None
    try:
        locator = get_by_role(role, name=name, exact=True)
    except Exception:  # noqa: BLE001
        return None
    visible_locator, _ = await first_visible_locator(locator, f"role:{role}:{name}")
    return visible_locator


async def find_visible_locator_by_text(page: Any, text: str) -> Any | None:
    get_by_text = getattr(page, "get_by_text", None)
    if get_by_text is None:
        return None
    try:
        locator = get_by_text(text, exact=True)
    except Exception:  # noqa: BLE001
        return None
    visible_locator, _ = await first_visible_locator(locator, f"text:{text}")
    return visible_locator


async def first_visible_locator(
    locator: Any,
    selector: str,
) -> tuple[Any | None, HhLocatorDiagnostics]:
    locators = await _candidate_locators(locator)
    visible_found = 0
    first_visible: Any | None = None
    for candidate in locators:
        if await is_visible(candidate):
            visible_found += 1
            if first_visible is None:
                first_visible = candidate

    diagnostics = HhLocatorDiagnostics(
        selector=selector,
        candidates_found=len(locators),
        visible_found=visible_found,
    )
    if first_visible is None:
        return None, diagnostics
    await scroll_into_view_if_needed(first_visible)
    return first_visible, diagnostics


async def scroll_into_view_if_needed(locator: Any) -> None:
    scroll = getattr(locator, "scroll_into_view_if_needed", None)
    if scroll is None:
        return
    await scroll()


async def click_visible_locator(locator: Any, timeout_ms: int) -> None:
    await scroll_into_view_if_needed(locator)
    try:
        await locator.click(timeout=timeout_ms)
    except TypeError:
        await locator.click()


async def is_visible(locator: Any) -> bool:
    is_visible_method = getattr(locator, "is_visible", None)
    if is_visible_method is None:
        return True
    return bool(await is_visible_method())


async def _candidate_locators(locator: Any) -> list[Any]:
    count_method = getattr(locator, "count", None)
    nth_method = getattr(locator, "nth", None)
    if callable(count_method) and callable(nth_method):
        try:
            count = await count_method()
        except Exception:  # noqa: BLE001
            count = None
        if isinstance(count, int):
            return [nth_method(index) for index in range(count)]

    first_method = getattr(locator, "first", None)
    if callable(first_method):
        try:
            return [first_method()]
        except Exception:  # noqa: BLE001
            return [locator]
    return [locator]
