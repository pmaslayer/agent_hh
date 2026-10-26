from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from src.agents.hh.reports.public import HhResponseItem
from src.agents.hh.response.interaction.controls import (
    find_locator_by_selectors,
    find_locator_by_text,
    normalize_hh_response_text,
)
from src.agents.hh.response.interaction.debug import save_hh_match_debug_artifact
from src.agents.hh.response.interaction.manual_check import raise_if_manual_stop_needed
from src.agents.hh.response.match import LLM_ANALYSIS_FAILURE_REASON, HhVacancyAnalyzer
from src.agents.hh.shared.public import HhCollectionPolicy, get_body_text

_RESPONSE_SELECTORS = (
    'a[data-qa="vacancy-response-link-top"]',
    'a[data-qa="vacancy-response-link"]',
    'a[href*="/applicant/vacancy_response"]',
    'button[data-qa*="vacancy-response"]',
    'a[data-qa*="vacancy-response"]',
    '[data-qa="vacancy-serp__vacancy_response"]',
)
_RESPONSE_BUTTON_TEXTS = ("Откликнуться",)
_CONFIRM_RESPONSE_SELECTORS = (
    'button[data-qa="vacancy-response-submit-popup"]',
    'button[data-qa="vacancy-response-submit"]',
    'button[data-qa*="vacancy-response-submit"]',
)
_CONFIRM_RESPONSE_BUTTON_TEXTS = ("Отправить отклик",)
_SUCCESS_MARKERS = (
    "вы откликнулись",
    "отклик отправлен",
    "отклик уже отправлен",
    "вы уже откликались",
)
_ALREADY_RESPONDED_MARKERS = ("вас пригласили", "вам отказали")
_MANUAL_FORM_MARKERS = (
    "выберите резюме",
    "пройти тест",
    "тестовое задание",
)
MANUAL_STEP_REASON = "HH требует ручной шаг"
RESPONSE_BUTTON_NOT_FOUND_REASON = "кнопка отклика не найдена после ожидания загрузки страницы"
VISIBLE_RESPONSE_BUTTON_NOT_FOUND_REASON = "не найден видимый кликабельный экземпляр кнопки отклика"


async def analyze_vacancy_match(
    *,
    vacancy_analyzer: HhVacancyAnalyzer | None,
    resume_text: str | None,
    vacancy_text: str | None,
    url: str,
    match_debug_dir: Path | None,
) -> HhResponseItem | None:
    if vacancy_analyzer is None:
        return None
    if resume_text is None:
        return HhResponseItem(url, "skipped", "для анализа вакансий не задан HH_RESUME_PATH")

    vacancy_text = vacancy_text or ""
    debug_path: Path | None = None
    try:
        decision = await vacancy_analyzer.analyze(
            resume_text=resume_text,
            vacancy_text=vacancy_text,
        )
    except Exception:  # noqa: BLE001
        if match_debug_dir is not None:
            debug_path = await save_hh_match_debug_artifact(
                url=url,
                resume_text=resume_text,
                vacancy_text=vacancy_text,
                reason=LLM_ANALYSIS_FAILURE_REASON,
                root_dir=match_debug_dir,
            )
        return HhResponseItem(
            url,
            "skipped",
            LLM_ANALYSIS_FAILURE_REASON,
            str(debug_path) if debug_path is not None else None,
        )

    reason = decision.reason or "LLM-анализ разрешил отклик"
    if match_debug_dir is not None:
        debug_path = await save_hh_match_debug_artifact(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            reason=reason,
            root_dir=match_debug_dir,
        )
    if decision.respond:
        return None
    return HhResponseItem(
        url,
        "skipped",
        f"LLM-анализ: {reason}",
        str(debug_path) if debug_path is not None else None,
    )


async def find_response_locator(page: Any) -> Any | None:
    locator = await find_locator_by_selectors(page, _RESPONSE_SELECTORS)
    if locator is not None:
        return locator
    return await find_locator_by_text(page, _RESPONSE_BUTTON_TEXTS)


async def find_confirm_response_locator(page: Any) -> Any | None:
    locator = await find_locator_by_selectors(page, _CONFIRM_RESPONSE_SELECTORS)
    if locator is not None:
        return locator
    return await find_locator_by_text(page, _CONFIRM_RESPONSE_BUTTON_TEXTS)


async def find_relocation_warning_locator(page: Any) -> Any | None:
    return await find_locator_by_selectors(page, ('button[data-qa="relocation-warning-confirm"]',))


async def find_response_locator_with_waits(
    page: Any,
    timeout_ms: int,
    collection_policy: HhCollectionPolicy,
) -> Any | None:
    wait_budget_ms = max(3_000, min(timeout_ms, 12_000))
    attempts = max(1, wait_budget_ms // 500)
    for attempt in range(attempts):
        locator = await find_response_locator(page)
        if locator is not None:
            return locator
        if attempt == 0:
            await _wait_for_dynamic_response_controls(page, timeout_ms)
        else:
            await wait_short(page)
        await raise_if_manual_stop_needed(page, collection_policy)
        if contains_any(await normalized_body_text(page), _SUCCESS_MARKERS):
            break
    return await find_response_locator(page)


async def wait_for_load_state(page: Any, timeout_ms: int) -> None:
    wait_for_load_state_method = getattr(page, "wait_for_load_state", None)
    if wait_for_load_state_method is None:
        return
    try:
        await wait_for_load_state_method("domcontentloaded", timeout=timeout_ms)
    except Exception:  # noqa: BLE001
        pass


async def wait_short(page: Any) -> None:
    wait_for_timeout = getattr(page, "wait_for_timeout", None)
    if wait_for_timeout is None:
        await asyncio.sleep(0)
        return
    await wait_for_timeout(500)


async def normalized_body_text(page: Any) -> str:
    return normalize_hh_response_text(await get_body_text(page))


def contains_any(text: str, markers: tuple[str, ...]) -> bool:
    normalized_text = normalize_hh_response_text(text)
    return any(normalize_hh_response_text(marker) in normalized_text for marker in markers)


async def response_state_detail(page: Any, label: str) -> str:
    current_url = str(getattr(page, "url", ""))
    response_button_visible = await find_response_locator(page) is not None
    confirm_button_visible = await find_confirm_response_locator(page) is not None
    body_text = await normalized_body_text(page)
    success_visible = contains_any(body_text, _SUCCESS_MARKERS)
    already_responded_visible = contains_any(body_text, _ALREADY_RESPONDED_MARKERS)
    return (
        f"{label}: current_url={current_url}; "
        f"response_button_visible={response_button_visible}; "
        f"confirm_button_visible={confirm_button_visible}; "
        f"success_marker={success_visible}; already_responded_marker={already_responded_visible}"
    )


def is_same_vacancy_page(current_url: str, vacancy_url: str) -> bool:
    current_path = urlsplit(current_url).path.rstrip("/")
    vacancy_path = urlsplit(vacancy_url).path.rstrip("/")
    return bool(vacancy_path) and current_path == vacancy_path


async def _wait_for_dynamic_response_controls(page: Any, timeout_ms: int) -> None:
    wait_for_load_state_method = getattr(page, "wait_for_load_state", None)
    if wait_for_load_state_method is not None:
        try:
            await wait_for_load_state_method("networkidle", timeout=min(timeout_ms, 5_000))
        except Exception:  # noqa: BLE001
            pass
    await wait_short(page)
