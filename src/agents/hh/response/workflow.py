# ruff: noqa: E501
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from src.agents.hh.reports.public import (
    HhResponseItem,
    HhResponseRunResult,
    extract_hh_vacancy_urls_from_markdown,
    render_hh_response_report,
)
from src.agents.hh.response.cover_letter import HhCoverLetterGenerator
from src.agents.hh.response.interaction.controls import (
    follow_response_href_if_needed,
    locator_href,
    page_contains_response_button_marker,
    page_has_manual_response_step,
)
from src.agents.hh.response.interaction.cover_letter import (
    fill_cover_letter_form,
    find_cover_letter_locator,
)
from src.agents.hh.response.interaction.debug import save_hh_response_debug_artifact
from src.agents.hh.response.interaction.forms import fill_question_answer_form
from src.agents.hh.response.interaction.manual_check import (
    HhResponseStop,
    ManualCheckNotifier,
    raise_if_manual_stop_needed,
    respond_with_manual_check,
)
from src.agents.hh.response.interaction.models import HhQuestionAnswerGenerator
from src.agents.hh.response.interaction.page import (
    _ALREADY_RESPONDED_MARKERS,
    _MANUAL_FORM_MARKERS,
    _SUCCESS_MARKERS,
)
from src.agents.hh.response.interaction.page import (
    MANUAL_STEP_REASON as _MANUAL_STEP_REASON,
)
from src.agents.hh.response.interaction.page import (
    RESPONSE_BUTTON_NOT_FOUND_REASON as _RESPONSE_BUTTON_NOT_FOUND_REASON,
)
from src.agents.hh.response.interaction.page import (
    VISIBLE_RESPONSE_BUTTON_NOT_FOUND_REASON as _VISIBLE_RESPONSE_BUTTON_NOT_FOUND_REASON,
)
from src.agents.hh.response.interaction.page import (
    analyze_vacancy_match as _analyze_vacancy_match,
)
from src.agents.hh.response.interaction.page import (
    contains_any as _contains_any,
)
from src.agents.hh.response.interaction.page import (
    find_confirm_response_locator as _find_confirm_response_locator,
)
from src.agents.hh.response.interaction.page import (
    find_relocation_warning_locator as _find_relocation_warning_locator,
)
from src.agents.hh.response.interaction.page import (
    find_response_locator as _find_response_locator,
)
from src.agents.hh.response.interaction.page import (
    find_response_locator_with_waits as _find_response_locator_with_waits,
)
from src.agents.hh.response.interaction.page import (
    is_same_vacancy_page as _is_same_vacancy_page,
)
from src.agents.hh.response.interaction.page import (
    normalized_body_text as _normalized_body_text,
)
from src.agents.hh.response.interaction.page import (
    response_state_detail as _response_state_detail,
)
from src.agents.hh.response.interaction.page import (
    wait_for_load_state as _wait_for_load_state,
)
from src.agents.hh.response.interaction.page import (
    wait_short as _wait_short,
)
from src.agents.hh.response.interaction.window_monitor import (
    HhResponseWindowMonitor,
    UnknownResponseWindow,
)
from src.agents.hh.response.match import HhVacancyAnalyzer
from src.agents.hh.shared.public import HhBrowserRunner, HhCollectionPolicy
from src.agents.hh.vacancies.public import extract_clean_hh_vacancy_text
from src.browser import PlaywrightUnavailableError
from src.browser.human_behavior import HumanBehavior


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
        on_manual_check: ManualCheckNotifier | None = None,
    ) -> None:
        self._browser_runner = browser_runner
        self._response_debug_enabled = response_debug_enabled
        self._response_debug_dir = response_debug_dir
        self._collection_policy = collection_policy or HhCollectionPolicy()
        self._vacancy_analyzer = vacancy_analyzer
        self._cover_letter_generator = cover_letter_generator
        self._question_answer_generator = question_answer_generator
        self._resume_path = resume_path
        self._on_manual_check = on_manual_check

    async def run(self, report_path: str) -> str:
        try:
            urls = extract_hh_vacancy_urls_from_markdown(report_path)
        except ValueError as exc:
            return str(exc)
        if not urls:
            return render_hh_response_report(
                HhResponseRunResult(
                    found_count=0,
                    stop_reason="В отчёте нет ссылок на вакансии.",
                )
            )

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
        monitor = HhResponseWindowMonitor(
            page, self._response_debug_dir or Path("logs") / "hh-debug"
        )
        await monitor.start()
        for url in urls:
            try:
                if monitor is not None:
                    monitor.set_stage("перед открытием вакансии")
                    await monitor.check(url)
                item = await respond_with_manual_check(
                    page=page,
                    url=url,
                    policy=self._collection_policy,
                    notifier=self._on_manual_check,
                    respond=lambda url=url: respond_to_hh_vacancy_on_page(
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
                        window_monitor=monitor,
                    ),
                )
                if monitor is not None:
                    monitor.set_stage("после обработки вакансии")
                    await monitor.check(url)
            except UnknownResponseWindow as exc:
                result.items.append(HhResponseItem(url, "skipped", str(exc), str(exc.debug_path)))
                result.stop_reason = str(exc)
                break
            except HhResponseStop as exc:
                result.stop_reason = str(exc)
                break
            except Exception as exc:  # noqa: BLE001
                item = HhResponseItem(url=url, status="error", reason=str(exc))
            result.items.append(await self._add_debug_artifact_for_problem(page, item))
        if result.stop_reason is None and len(result.items) < len(urls):
            result.stop_reason = "Обработка остановлена до завершения списка вакансий."
        return render_hh_response_report(result)

    async def _add_debug_artifact_for_problem(
        self,
        page: Any,
        item: HhResponseItem,
    ) -> HhResponseItem:
        if item.status in {"success", "already_responded"} or item.debug_path is not None:
            return item
        if not self._response_debug_enabled or self._response_debug_dir is None:
            return item
        debug_path = await save_hh_response_debug_artifact(
            page,
            item.url,
            item.reason,
            self._response_debug_dir,
            details=item.debug_details,
        )
        if debug_path is None:
            return item
        return HhResponseItem(
            item.url,
            item.status,
            item.reason,
            str(debug_path),
            item.uncovered_questions,
            item.debug_details,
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
    window_monitor: HhResponseWindowMonitor | None = None,
) -> HhResponseItem:
    collection_policy = collection_policy or HhCollectionPolicy()
    await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    if window_monitor is not None:
        window_monitor.set_stage("открытие страницы вакансии")
        await window_monitor.check(url)
    await _wait_for_load_state(page, timeout_ms)
    await raise_if_manual_stop_needed(page, collection_policy)

    before_text = await _normalized_body_text(page)
    if _contains_any(before_text, _SUCCESS_MARKERS + _ALREADY_RESPONDED_MARKERS):
        return HhResponseItem(
            url,
            "already_responded",
            "\u0432 HH \u0443\u0436\u0435 \u0435\u0441\u0442\u044c \u0441\u0442\u0430\u0442\u0443\u0441 \u043e\u0442\u043a\u043b\u0438\u043a\u0430",
        )
    if await page_has_manual_response_step(page, _MANUAL_FORM_MARKERS):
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
    attempt_details = [
        f"До первого клика: current_url={getattr(page, 'url', '')}; response_href={response_href or 'не найден'}"
    ]
    await HumanBehavior(collection_policy).click(page, locator, timeout_ms)
    if window_monitor is not None:
        window_monitor.set_stage("нажатие кнопки отклика")
        await window_monitor.check(url)
    await _wait_for_load_state(page, timeout_ms)
    await _wait_short(page)
    await raise_if_manual_stop_needed(page, collection_policy)
    relocation_confirm = await _find_relocation_warning_locator(page)
    if relocation_confirm is not None:
        attempt_details.append("После первого клика: найдено предупреждение о другой стране")
        await HumanBehavior(collection_policy).click(page, relocation_confirm, timeout_ms)
        if window_monitor is not None:
            window_monitor.set_stage("подтверждение предупреждения о другой стране")
            await window_monitor.check(url)
        await _wait_for_load_state(page, timeout_ms)
        await _wait_short(page)
        await raise_if_manual_stop_needed(page, collection_policy)
        confirmed_text = await _normalized_body_text(page)
        warning_still_visible = await _find_relocation_warning_locator(page) is not None
        success_visible = _contains_any(
            confirmed_text, _SUCCESS_MARKERS + _ALREADY_RESPONDED_MARKERS
        )
        attempt_details.append(
            "После подтверждения предупреждения о другой стране: "
            f"success_marker={success_visible}; warning_still_visible={warning_still_visible}"
        )
        if success_visible:
            return HhResponseItem(
                url,
                "success",
                "отклик отправлен после подтверждения предупреждения о другой стране",
            )
        return HhResponseItem(
            url,
            "skipped",
            "после подтверждения предупреждения о другой стране не найден явный статус отправки",
            debug_details=tuple(attempt_details),
        )
    await follow_response_href_if_needed(
        page,
        response_href,
        url,
        timeout_ms,
        success_markers=_SUCCESS_MARKERS + _ALREADY_RESPONDED_MARKERS,
    )

    after_text = await _normalized_body_text(page)
    attempt_details.append(await _response_state_detail(page, "После первого перехода"))
    if _contains_any(after_text, _SUCCESS_MARKERS + _ALREADY_RESPONDED_MARKERS):
        return HhResponseItem(
            url,
            "success",
            "\u043e\u0442\u043a\u043b\u0438\u043a \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
        )
    if await page_has_manual_response_step(page, _MANUAL_FORM_MARKERS) or (
        _contains_any(after_text, _MANUAL_FORM_MARKERS)
        and await find_cover_letter_locator(page, after_text) is not None
    ):
        return HhResponseItem(url, "skipped", _MANUAL_STEP_REASON)

    retried = False
    if _is_same_vacancy_page(str(getattr(page, "url", "")), url):
        retry_locator = await _find_response_locator(page)
        if retry_locator is not None:
            retried = True
            attempt_details.append(
                "Первый переход оставил страницу вакансии с доступной кнопкой отклика; "
                "выполняется один повтор"
            )
            retry_href = await locator_href(retry_locator) or response_href
            await HumanBehavior(collection_policy).click(page, retry_locator, timeout_ms)
            if window_monitor is not None:
                window_monitor.set_stage("повторное нажатие кнопки отклика")
                await window_monitor.check(url)
            await _wait_for_load_state(page, timeout_ms)
            await _wait_short(page)
            await raise_if_manual_stop_needed(page, collection_policy)
            await follow_response_href_if_needed(
                page,
                retry_href,
                url,
                timeout_ms,
                success_markers=_SUCCESS_MARKERS + _ALREADY_RESPONDED_MARKERS,
            )
            after_text = await _normalized_body_text(page)
            attempt_details.append(
                await _response_state_detail(page, "После единственного повтора")
            )
            if _contains_any(after_text, _SUCCESS_MARKERS + _ALREADY_RESPONDED_MARKERS):
                return HhResponseItem(
                    url,
                    "success",
                    "отклик отправлен после одного повтора",
                )
            if await page_has_manual_response_step(page, _MANUAL_FORM_MARKERS):
                return HhResponseItem(url, "skipped", _MANUAL_STEP_REASON)

    question_item = await fill_question_answer_form(
        page=page,
        url=url,
        resume_text=resume_text,
        vacancy_text=vacancy_text,
        question_answer_generator=question_answer_generator,
        debug_dir=match_debug_dir,
        collection_policy=collection_policy,
        timeout_ms=timeout_ms,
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
            collection_policy=collection_policy,
            timeout_ms=timeout_ms,
        )
        if cover_letter_item is not None:
            return cover_letter_item

    confirm_locator = await _find_confirm_response_locator(page)
    if confirm_locator is None:
        reason = (
            "после одного повтора не удалось подтвердить открытие формы или отправку отклика"
            if retried
            else "после клика не найден явный статус отправки"
        )
        return HhResponseItem(
            url,
            "skipped",
            reason,
            debug_details=tuple(attempt_details),
        )

    await HumanBehavior(collection_policy).click(page, confirm_locator, timeout_ms)
    if window_monitor is not None:
        window_monitor.set_stage("подтверждение отправки отклика")
        await window_monitor.check(url)
    await _wait_for_load_state(page, timeout_ms)
    await _wait_short(page)
    await raise_if_manual_stop_needed(page, collection_policy)

    confirmed_text = await _normalized_body_text(page)
    if _contains_any(confirmed_text, _SUCCESS_MARKERS + _ALREADY_RESPONDED_MARKERS):
        return HhResponseItem(
            url,
            "success",
            "\u043e\u0442\u043a\u043b\u0438\u043a \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d",
        )
    if await page_has_manual_response_step(page, _MANUAL_FORM_MARKERS):
        return HhResponseItem(url, "skipped", _MANUAL_STEP_REASON)
    return HhResponseItem(
        url,
        "skipped",
        "после подтверждения не найден явный статус отправки",
        debug_details=tuple(attempt_details),
    )
