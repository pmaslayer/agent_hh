# ruff: noqa: E501
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from src.agents.hh.cover_letter import HhCoverLetterGenerator
from src.agents.hh.match import LLM_ANALYSIS_FAILURE_REASON, HhVacancyAnalyzer
from src.agents.hh.models import HhBrowserRunner, HhCollectionPolicy
from src.agents.hh.page import (
    LOGIN_HINT,
    get_body_text,
    requires_manual_login,
    wait_for_manual_check_resolution,
    wait_like_user,
)
from src.agents.hh.policy import click_visible_locator
from src.agents.hh.response_controls import (
    find_locator_by_selectors,
    find_locator_by_text,
    follow_response_href_if_needed,
    locator_href,
    page_contains_response_button_marker,
)
from src.agents.hh.response_cover_letter import fill_cover_letter_form, find_cover_letter_locator
from src.agents.hh.response_debug import (
    save_hh_match_debug_artifact,
    save_hh_response_debug_artifact,
)
from src.agents.hh.response_questions import (
    HhQuestionAnswerGenerator,
    fill_question_answer_form,
)
from src.agents.hh.response_report import (
    HhResponseItem,
    HhResponseRunResult,
    render_hh_response_report,
)
from src.agents.hh.response_urls import extract_hh_vacancy_urls_from_markdown
from src.agents.hh.vacancy_text import extract_clean_hh_vacancy_text
from src.browser import PlaywrightUnavailableError

_RESPONSE_SELECTORS = (
    'a[data-qa="vacancy-response-link-top"]',
    'a[data-qa="vacancy-response-link"]',
    'a[href*="/applicant/vacancy_response"]',
    'button[data-qa*="vacancy-response"]',
    'a[data-qa*="vacancy-response"]',
    '[data-qa="vacancy-serp__vacancy_response"]',
)
_RESPONSE_BUTTON_TEXTS = (
    "\u041e\u0442\u043a\u043b\u0438\u043a\u043d\u0443\u0442\u044c\u0441\u044f",
)

_CONFIRM_RESPONSE_SELECTORS = (
    'button[data-qa="vacancy-response-submit-popup"]',
    'button[data-qa="vacancy-response-submit"]',
    'button[data-qa*="vacancy-response-submit"]',
)
_CONFIRM_RESPONSE_BUTTON_TEXTS = (
    "\u041e\u0442\u043f\u0440\u0430\u0432\u0438\u0442\u044c \u043e\u0442\u043a\u043b\u0438\u043a",
)

_SUCCESS_MARKERS = (
    "\u0432\u044b \u043e\u0442\u043a\u043b\u0438\u043a\u043d\u0443\u043b\u0438\u0441\u044c",
    "\u043e\u0442\u043a\u043b\u0438\u043a \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
    "\u043e\u0442\u043a\u043b\u0438\u043a \u0443\u0436\u0435 \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
    "\u0432\u044b \u0443\u0436\u0435 \u043e\u0442\u043a\u043b\u0438\u043a\u0430\u043b\u0438\u0441\u044c",
)
_MANUAL_FORM_MARKERS = (
    "\u0432\u044b\u0431\u0435\u0440\u0438\u0442\u0435 \u0440\u0435\u0437\u044e\u043c\u0435",
    "\u043f\u0440\u043e\u0439\u0442\u0438 \u0442\u0435\u0441\u0442",
    "\u0442\u0435\u0441\u0442\u043e\u0432\u043e\u0435 \u0437\u0430\u0434\u0430\u043d\u0438\u0435",
)

_MANUAL_STEP_REASON = "\u0048\u0048 \u0442\u0440\u0435\u0431\u0443\u0435\u0442 \u0440\u0443\u0447\u043d\u043e\u0439 \u0448\u0430\u0433"
_RESPONSE_BUTTON_NOT_FOUND_REASON = (
    "\u043a\u043d\u043e\u043f\u043a\u0430 \u043e\u0442\u043a\u043b\u0438\u043a\u0430 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u0430 "
    "\u043f\u043e\u0441\u043b\u0435 \u043e\u0436\u0438\u0434\u0430\u043d\u0438\u044f \u0437\u0430\u0433\u0440\u0443\u0437\u043a\u0438 \u0441\u0442\u0440\u0430\u043d\u0438\u0446\u044b"
)
_VISIBLE_RESPONSE_BUTTON_NOT_FOUND_REASON = (
    "\u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d \u0432\u0438\u0434\u0438\u043c\u044b\u0439 \u043a\u043b\u0438\u043a\u0430\u0431\u0435\u043b\u044c\u043d\u044b\u0439 "
    "\u044d\u043a\u0437\u0435\u043c\u043f\u043b\u044f\u0440 \u043a\u043d\u043e\u043f\u043a\u0438 \u043e\u0442\u043a\u043b\u0438\u043a\u0430"
)


class HhVacancyResponseWorkflow:
    def __init__(
        self,
        *,
        browser_runner: HhBrowserRunner,
        response_debug_enabled: bool = False,
        response_debug_dir: Path | None = None,
        collection_policy: HhCollectionPolicy | None = None,
        vacancy_analyzer: HhVacancyAnalyzer | None = None,
        cover_letter_generator: HhCoverLetterGenerator | None = None,
        question_answer_generator: HhQuestionAnswerGenerator | None = None,
        resume_path: Path | None = None,
    ) -> None:
        self._browser_runner = browser_runner
        self._response_debug_enabled = response_debug_enabled
        self._response_debug_dir = response_debug_dir
        self._collection_policy = collection_policy or HhCollectionPolicy()
        self._vacancy_analyzer = vacancy_analyzer
        self._cover_letter_generator = cover_letter_generator
        self._question_answer_generator = question_answer_generator
        self._resume_path = resume_path

    async def run(self, report_path: str) -> str:
        try:
            urls = extract_hh_vacancy_urls_from_markdown(report_path)
        except ValueError as exc:
            return str(exc)

        try:
            resume_text = await self._load_resume_text()
        except ValueError as exc:
            return str(exc)
        if isinstance(resume_text, str) and not resume_text.strip():
            return "Файл резюме из HH_RESUME_PATH пустой. Заполните резюме перед откликами."
        if resume_text is None and (
            self._vacancy_analyzer is not None
            or self._cover_letter_generator is not None
            or self._question_answer_generator is not None
        ):
            return "Для анализа вакансий задайте HH_RESUME_PATH и укажите путь к файлу резюме."

        result = HhResponseRunResult(found_count=len(urls))
        try:
            return await self._browser_runner.run_with_hh_page(
                lambda page: self._run_on_page(page, urls, result, resume_text)
            )
        except PlaywrightUnavailableError:
            return (
                "\u041e\u0442\u043a\u043b\u0438\u043a\u0438 \u043d\u0430 HH.ru \u043d\u0435\u0434\u043e\u0441\u0442\u0443\u043f\u043d\u044b: "
                "\u043f\u0430\u043a\u0435\u0442 Playwright \u043d\u0435 \u0443\u0441\u0442\u0430\u043d\u043e\u0432\u043b\u0435\u043d. "
                "\u0423\u0441\u0442\u0430\u043d\u043e\u0432\u0438\u0442\u0435 \u0437\u0430\u0432\u0438\u0441\u0438\u043c\u043e\u0441\u0442\u0438 \u0438 \u0432\u044b\u043f\u043e\u043b\u043d\u0438\u0442\u0435 `python -m playwright install chromium`."
            )
        except Exception as exc:  # noqa: BLE001
            return f"\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0432\u044b\u043f\u043e\u043b\u043d\u0438\u0442\u044c \u043e\u0442\u043a\u043b\u0438\u043a\u0438 \u043d\u0430 HH.ru: {exc}"

    async def _run_on_page(
        self,
        page: Any,
        urls: list[str],
        result: HhResponseRunResult,
        resume_text: str | None,
    ) -> str:
        for url in urls:
            try:
                item = await respond_to_hh_vacancy_on_page(
                    page,
                    url,
                    timeout_ms=self._browser_runner.hh_timeout_ms,
                    collection_policy=self._collection_policy,
                    vacancy_analyzer=self._vacancy_analyzer,
                    cover_letter_generator=self._cover_letter_generator,
                    question_answer_generator=self._question_answer_generator,
                    resume_text=resume_text,
                    match_debug_dir=(
                        self._response_debug_dir if self._response_debug_enabled else None
                    ),
                )
            except HhResponseStop as exc:
                result.stop_reason = str(exc)
                break
            except Exception as exc:  # noqa: BLE001
                item = HhResponseItem(url=url, status="error", reason=str(exc))
            result.items.append(await self._add_debug_artifact_for_problem(page, item))
        return render_hh_response_report(result)

    async def _add_debug_artifact_for_problem(
        self,
        page: Any,
        item: HhResponseItem,
    ) -> HhResponseItem:
        if item.status == "success" or item.debug_path is not None:
            return item
        if not self._response_debug_enabled or self._response_debug_dir is None:
            return item
        debug_path = await save_hh_response_debug_artifact(
            page,
            item.url,
            item.reason,
            self._response_debug_dir,
        )
        if debug_path is None:
            return item
        return HhResponseItem(
            item.url, item.status, item.reason, str(debug_path), item.uncovered_questions
        )

    async def _load_resume_text(self) -> str | None:
        if (
            self._vacancy_analyzer is None
            and self._cover_letter_generator is None
            and self._question_answer_generator is None
        ):
            return None
        if self._resume_path is None:
            return None
        if not self._resume_path.exists():
            raise ValueError(f"Файл резюме из HH_RESUME_PATH не найден: {self._resume_path}")
        if not self._resume_path.is_file():
            raise ValueError(f"Путь HH_RESUME_PATH не является файлом: {self._resume_path}")
        return await asyncio.to_thread(self._resume_path.read_text, encoding="utf-8")


class HhResponseStop(RuntimeError):
    pass


async def respond_to_hh_vacancy_on_page(
    page: Any,
    url: str,
    *,
    timeout_ms: int,
    collection_policy: HhCollectionPolicy | None = None,
    vacancy_analyzer: HhVacancyAnalyzer | None = None,
    cover_letter_generator: HhCoverLetterGenerator | None = None,
    question_answer_generator: HhQuestionAnswerGenerator | None = None,
    resume_text: str | None = None,
    match_debug_dir: Path | None = None,
) -> HhResponseItem:
    collection_policy = collection_policy or HhCollectionPolicy()
    await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    await _wait_for_load_state(page, timeout_ms)
    await _raise_if_manual_stop_needed(page, collection_policy)

    before_text = await _normalized_body_text(page)
    if _contains_any(before_text, _SUCCESS_MARKERS):
        return HhResponseItem(
            url,
            "success",
            "\u043e\u0442\u043a\u043b\u0438\u043a \u0443\u0436\u0435 \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
        )
    if _contains_any(before_text, _MANUAL_FORM_MARKERS):
        return HhResponseItem(url, "skipped", _MANUAL_STEP_REASON)

    vacancy_text: str | None = None
    if (
        vacancy_analyzer is not None
        or cover_letter_generator is not None
        or question_answer_generator is not None
    ):
        vacancy_text = await extract_clean_hh_vacancy_text(page)

    match_item = await _analyze_vacancy_match(
        vacancy_analyzer=vacancy_analyzer,
        resume_text=resume_text,
        vacancy_text=vacancy_text,
        url=url,
        match_debug_dir=match_debug_dir,
    )
    if match_item is not None:
        return match_item

    locator = await _find_response_locator_with_waits(page, timeout_ms, collection_policy)
    if locator is None:
        reason = (
            _VISIBLE_RESPONSE_BUTTON_NOT_FOUND_REASON
            if await page_contains_response_button_marker(page)
            else _RESPONSE_BUTTON_NOT_FOUND_REASON
        )
        return HhResponseItem(url, "skipped", reason)

    response_href = await locator_href(locator)
    await _click(page, locator, timeout_ms, collection_policy)
    await _wait_for_load_state(page, timeout_ms)
    await _wait_short(page)
    await _raise_if_manual_stop_needed(page, collection_policy)
    await follow_response_href_if_needed(
        page,
        response_href,
        url,
        timeout_ms,
        success_markers=_SUCCESS_MARKERS,
        manual_form_markers=_MANUAL_FORM_MARKERS,
    )

    after_text = await _normalized_body_text(page)
    if _contains_any(after_text, _SUCCESS_MARKERS):
        return HhResponseItem(
            url,
            "success",
            "\u043e\u0442\u043a\u043b\u0438\u043a \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
        )
    if _contains_any(after_text, _MANUAL_FORM_MARKERS):
        return HhResponseItem(url, "skipped", _MANUAL_STEP_REASON)

    question_item = await fill_question_answer_form(
        page=page,
        url=url,
        resume_text=resume_text,
        vacancy_text=vacancy_text,
        question_answer_generator=question_answer_generator,
        debug_dir=match_debug_dir,
    )
    if question_item is not None:
        return question_item
    cover_letter_locator = await find_cover_letter_locator(page, after_text)
    if cover_letter_locator is not None:
        cover_letter_item = await fill_cover_letter_form(
            page=page,
            locator=cover_letter_locator,
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            cover_letter_generator=cover_letter_generator,
            debug_dir=match_debug_dir,
        )
        if cover_letter_item is not None:
            return cover_letter_item

    confirm_locator = await _find_confirm_response_locator(page)
    if confirm_locator is None:
        return HhResponseItem(
            url,
            "skipped",
            "\u043f\u043e\u0441\u043b\u0435 \u043a\u043b\u0438\u043a\u0430 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d \u044f\u0432\u043d\u044b\u0439 \u0441\u0442\u0430\u0442\u0443\u0441 \u043e\u0442\u043f\u0440\u0430\u0432\u043a\u0438",
        )

    await _click(page, confirm_locator, timeout_ms, collection_policy)
    await _wait_for_load_state(page, timeout_ms)
    await _wait_short(page)
    await _raise_if_manual_stop_needed(page, collection_policy)

    confirmed_text = await _normalized_body_text(page)
    if _contains_any(confirmed_text, _SUCCESS_MARKERS):
        return HhResponseItem(
            url,
            "success",
            "\u043e\u0442\u043a\u043b\u0438\u043a \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
        )
    if _contains_any(confirmed_text, _MANUAL_FORM_MARKERS):
        return HhResponseItem(url, "skipped", _MANUAL_STEP_REASON)
    return HhResponseItem(
        url,
        "skipped",
        "\u043f\u043e\u0441\u043b\u0435 \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0435\u043d\u0438\u044f \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d \u044f\u0432\u043d\u044b\u0439 \u0441\u0442\u0430\u0442\u0443\u0441 \u043e\u0442\u043f\u0440\u0430\u0432\u043a\u0438",
    )


async def _analyze_vacancy_match(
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
        return HhResponseItem(
            url,
            "skipped",
            "для анализа вакансий не задан HH_RESUME_PATH",
        )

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


async def _find_response_locator(page: Any) -> Any | None:
    locator = await find_locator_by_selectors(page, _RESPONSE_SELECTORS)
    if locator is not None:
        return locator
    return await find_locator_by_text(page, _RESPONSE_BUTTON_TEXTS)


async def _find_confirm_response_locator(page: Any) -> Any | None:
    locator = await find_locator_by_selectors(page, _CONFIRM_RESPONSE_SELECTORS)
    if locator is not None:
        return locator
    return await find_locator_by_text(page, _CONFIRM_RESPONSE_BUTTON_TEXTS)


async def _find_response_locator_with_waits(
    page: Any,
    timeout_ms: int,
    collection_policy: HhCollectionPolicy,
) -> Any | None:
    wait_budget_ms = max(3_000, min(timeout_ms, 12_000))
    poll_ms = 500
    attempts = max(1, wait_budget_ms // poll_ms)
    for attempt in range(attempts):
        locator = await _find_response_locator(page)
        if locator is not None:
            return locator
        await _wait_for_dynamic_response_controls(
            page, timeout_ms
        ) if attempt == 0 else await _wait_short(page)
        await _raise_if_manual_stop_needed(page, collection_policy)
        page_text = await _normalized_body_text(page)
        if _contains_any(page_text, _SUCCESS_MARKERS + _MANUAL_FORM_MARKERS):
            break
    return await _find_response_locator(page)


async def _click(
    page: Any,
    locator: Any,
    timeout_ms: int,
    collection_policy: HhCollectionPolicy,
) -> None:
    await wait_like_user(page, collection_policy)
    await click_visible_locator(locator, timeout_ms)
    await wait_like_user(page, collection_policy)


async def _wait_for_load_state(page: Any, timeout_ms: int) -> None:
    wait_for_load_state = getattr(page, "wait_for_load_state", None)
    if wait_for_load_state is None:
        return
    try:
        await wait_for_load_state("domcontentloaded", timeout=timeout_ms)
    except Exception:  # noqa: BLE001
        pass


async def _wait_for_dynamic_response_controls(page: Any, timeout_ms: int) -> None:
    wait_for_load_state = getattr(page, "wait_for_load_state", None)
    if wait_for_load_state is not None:
        try:
            await wait_for_load_state("networkidle", timeout=min(timeout_ms, 5_000))
        except Exception:  # noqa: BLE001
            pass
    await _wait_short(page)


async def _wait_short(page: Any) -> None:
    wait_for_timeout = getattr(page, "wait_for_timeout", None)
    if wait_for_timeout is None:
        await asyncio.sleep(0)
        return
    await wait_for_timeout(500)


async def _raise_if_manual_stop_needed(
    page: Any,
    collection_policy: HhCollectionPolicy,
) -> None:
    page_text = await get_body_text(page)
    url = str(getattr(page, "url", ""))
    if requires_manual_login(url, page_text):
        raise HhResponseStop(LOGIN_HINT)
    manual_check_message = await wait_for_manual_check_resolution(page, collection_policy)
    if manual_check_message is not None:
        raise HhResponseStop(manual_check_message)


async def _normalized_body_text(page: Any) -> str:
    return " ".join((await get_body_text(page)).lower().split())


def _contains_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker.lower() in text for marker in markers)
