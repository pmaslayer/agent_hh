# ruff: noqa: E501
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from src.agents.artifacts import add_attachment
from src.agents.hh.answer_bank import load_hh_answer_bank
from src.agents.hh.cover_letter import build_hh_cover_letter_generator
from src.agents.hh.debug import (
    HhDebugRun,
    create_debug_run,
    extract_vacancies_debug,
    render_debug_report,
    save_debug_artifacts,
)
from src.agents.hh.filters import (
    build_clean_results_url,
    build_search_url,
    resolve_published_period,
)
from src.agents.hh.models import (
    HhBrowserRunner,
    HhCollectionPolicy,
    HhSearchRequest,
    HhSearchResult,
    HhVacancy,
    HhWorkflow,
)
from src.agents.hh.page import (
    LOGIN_HINT,
    click_next_results_page,
    get_body_text,
    get_next_results_page_url,
    get_page_content,
    load_more_vacancy_cards,
    requires_manual_login,
    search_via_hh_ui,
    select_published_period,
    wait_for_manual_check_resolution,
)
from src.agents.hh.parser import extract_vacancies, render_report
from src.agents.hh.policy import collection_policy_from_settings
from src.agents.hh.query import normalize_hh_search_query
from src.agents.hh.relevance_browser import classify_hh_vacancies_detailed
from src.agents.hh.relevance_llm import build_enabled_hh_vacancy_analyzers
from src.agents.hh.response import HhVacancyResponseWorkflow
from src.agents.hh.response_questions import build_hh_question_answer_generator
from src.agents.hh.storage import HhVacancyReportStorage, resolve_hh_report_path
from src.agents.hh.tool_messages import format_markdown_attachment_reply
from src.agents.hh.utils import deduplicate_by_url
from src.browser import BrowserRuntimeConfig, PlaywrightBrowserService, PlaywrightUnavailableError
from src.browser.human_behavior import HumanBehavior
from src.config import Settings

logger = logging.getLogger(__name__)


class HhSearchWorkflow:
    def __init__(
        self,
        *,
        vacancy_limit: int,
        browser_runner: HhBrowserRunner,
        parse_debug_enabled: bool = False,
        parse_debug_dir: Path | None = None,
        collection_policy: HhCollectionPolicy | None = None,
    ) -> None:
        self._vacancy_limit = vacancy_limit
        self._browser_runner = browser_runner
        self._parse_debug_enabled = parse_debug_enabled
        self._parse_debug_dir = parse_debug_dir
        self._collection_policy = collection_policy or HhCollectionPolicy()

    async def run(self, request: HhSearchRequest) -> str:
        return (await self.run_detailed(request)).text

    async def run_detailed(self, request: HhSearchRequest) -> HhSearchResult:
        started_at = datetime.now().astimezone()
        try:
            return await self._browser_runner.run_with_hh_page(
                lambda page: self.run_on_page_detailed(page, request, started_at=started_at)
            )
        except PlaywrightUnavailableError:
            return HhSearchResult(
                request=request,
                text=(
                    "\u041f\u043e\u0438\u0441\u043a \u043d\u0430 HH.ru \u043d\u0435\u0434\u043e\u0441\u0442\u0443\u043f\u0435\u043d: \u043f\u0430\u043a\u0435\u0442 Playwright \u043d\u0435 \u0443\u0441\u0442\u0430\u043d\u043e\u0432\u043b\u0435\u043d. "
                    "\u0423\u0441\u0442\u0430\u043d\u043e\u0432\u0438\u0442\u0435 \u0437\u0430\u0432\u0438\u0441\u0438\u043c\u043e\u0441\u0442\u0438 \u0438 \u0432\u044b\u043f\u043e\u043b\u043d\u0438\u0442\u0435 `python -m playwright install chromium`."
                ),
                started_at=started_at,
            )
        except Exception as exc:  # noqa: BLE001
            return HhSearchResult(
                request=request,
                text=f"\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0432\u044b\u043f\u043e\u043b\u043d\u0438\u0442\u044c \u043f\u043e\u0438\u0441\u043a \u043d\u0430 HH.ru: {exc}",
                started_at=started_at,
            )

    async def run_on_page(self, page: Any, request: HhSearchRequest) -> str:
        return (await self.run_on_page_detailed(page, request)).text

    async def run_on_page_detailed(
        self,
        page: Any,
        request: HhSearchRequest,
        *,
        started_at: datetime | None = None,
    ) -> HhSearchResult:
        warnings: list[str] = []
        url = build_search_url(request, warnings)
        published_period_days = resolve_published_period(request.published_period, warnings)
        limit = request.limit
        started_at = started_at or datetime.now().astimezone()

        debug_run = await self._create_debug_run(request, url, limit)

        vacancies: list[HhVacancy] = []
        visited_urls: set[str] = set()
        next_url: str | None = None if self._collection_policy.use_ui_search else url
        current_page_loaded = self._collection_policy.use_ui_search
        period_selection_pending = published_period_days is not None
        stop_reason = "\u0412\u044b\u0434\u0430\u0447\u0430 \u0437\u0430\u043a\u043e\u043d\u0447\u0438\u043b\u0430\u0441\u044c."

        if self._collection_policy.use_ui_search:
            search_message = await search_via_hh_ui(
                page,
                request.query,
                self._collection_policy,
                self._browser_runner.hh_timeout_ms,
                url,
            )
            if search_message is not None:
                return self._message_result(
                    request, search_message, warnings, started_at, debug_run=debug_run
                )
            manual_check_message = await self._wait_for_manual_check(page)
            if manual_check_message is not None:
                return self._message_result(
                    request, manual_check_message, warnings, started_at, debug_run=debug_run
                )
            clean_url = build_clean_results_url(str(getattr(page, "url", "")), request, warnings)
            if clean_url != str(getattr(page, "url", "")):
                await page.goto(
                    clean_url,
                    wait_until="domcontentloaded",
                    timeout=self._browser_runner.hh_timeout_ms,
                )
                manual_check_message = await self._wait_for_manual_check(page)
                if manual_check_message is not None:
                    return self._message_result(
                        request, manual_check_message, warnings, started_at, debug_run=debug_run
                    )
        while current_page_loaded or next_url:
            if next_url is not None:
                if next_url in visited_urls:
                    stop_reason = "\u0421\u043b\u0435\u0434\u0443\u044e\u0449\u0430\u044f \u0441\u0442\u0440\u0430\u043d\u0438\u0446\u0430 \u0443\u0436\u0435 \u0431\u044b\u043b\u0430 \u043e\u0431\u0440\u0430\u0431\u043e\u0442\u0430\u043d\u0430."
                    break

                await page.goto(
                    next_url,
                    wait_until="domcontentloaded",
                    timeout=self._browser_runner.hh_timeout_ms,
                )
                manual_check_message = await self._wait_for_manual_check(page)
                if manual_check_message is not None:
                    return self._message_result(
                        request, manual_check_message, warnings, started_at, debug_run=debug_run
                    )
                visited_urls.add(next_url)
                next_url = None
            else:
                current_url = str(getattr(page, "url", ""))
                if current_url in visited_urls:
                    stop_reason = "\u0421\u043b\u0435\u0434\u0443\u044e\u0449\u0430\u044f \u0441\u0442\u0440\u0430\u043d\u0438\u0446\u0430 \u0443\u0436\u0435 \u0431\u044b\u043b\u0430 \u043e\u0431\u0440\u0430\u0431\u043e\u0442\u0430\u043d\u0430."
                    break
                if current_url:
                    visited_urls.add(current_url)
                current_page_loaded = False

            manual_check_message = await self._wait_for_manual_check(page)
            if manual_check_message is not None:
                return self._message_result(
                    request, manual_check_message, warnings, started_at, debug_run=debug_run
                )

            if period_selection_pending:
                period_message = await select_published_period(
                    page,
                    published_period_days,
                    self._browser_runner.hh_timeout_ms,
                    self._collection_policy,
                )
                if period_message is not None:
                    if debug_run is not None:
                        try:
                            await save_debug_artifacts(
                                period_message, await get_page_content(page), debug_run
                            )
                        except Exception:  # noqa: BLE001
                            logger.exception("Не удалось сохранить страницу при ошибке периода HH.")
                    return self._message_result(
                        request, period_message, warnings, started_at, debug_run=debug_run
                    )
                period_selection_pending = False

            page_text = await get_body_text(page)
            if requires_manual_login(page.url, page_text):
                return self._message_result(
                    request, LOGIN_HINT, warnings, started_at, debug_run=debug_run
                )

            await HumanBehavior(self._collection_policy).wait_before_first_scroll(page)
            await load_more_vacancy_cards(page, self._collection_policy)
            bottom_confirmed = await HumanBehavior(self._collection_policy).scroll_to_bottom(
                page, self._collection_policy.results_bottom_timeout_ms
            )
            logger.info("HH: конец страницы подтверждён=%s, url=%s", bottom_confirmed, page.url)
            current_page_url = str(getattr(page, "url", ""))
            page_vacancies = await self._extract_page_vacancies(page, warnings, limit, debug_run)
            previous_count = len(vacancies)
            vacancies = deduplicate_by_url(
                [*vacancies, *page_vacancies],
                lambda vacancy: vacancy.url,
            )
            if limit is not None:
                vacancies = vacancies[:limit]
                if len(vacancies) >= limit:
                    stop_reason = "\u0414\u043e\u0441\u0442\u0438\u0433\u043d\u0443\u0442 \u0437\u0430\u043f\u0440\u043e\u0448\u0435\u043d\u043d\u044b\u0439 \u043b\u0438\u043c\u0438\u0442 \u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0439."
                    break
            if not bottom_confirmed:
                next_url = await get_next_results_page_url(page)
                if next_url:
                    warning = (
                        "Переход на следующую страницу выполнен без подтверждения конца "
                        f"прокрутки (текущая страница: {current_page_url or 'неизвестна'})."
                    )
                    if warning not in warnings:
                        warnings.append(warning)
                    continue
                stop_reason = (
                    "Конец страницы не подтверждён: три попытки без продвижения "
                    "или истёк таймаут прокрутки. Полученные вакансии сохранены."
                )
                break
            if len(vacancies) == previous_count:
                stop_reason = "\u041d\u043e\u0432\u044b\u0435 \u0443\u043d\u0438\u043a\u0430\u043b\u044c\u043d\u044b\u0435 \u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0438 \u043d\u0435 \u043f\u043e\u044f\u0432\u0438\u043b\u0438\u0441\u044c."
                break

            await HumanBehavior(self._collection_policy).wait_before_next_page(page)
            if self._collection_policy.click_next_page:
                clicked_next = await click_next_results_page(
                    page, self._collection_policy, self._browser_runner.hh_timeout_ms
                )
                if clicked_next:
                    current_page_loaded = True
                    continue

            next_url = await get_next_results_page_url(page)
            if not next_url:
                stop_reason = "\u0421\u043b\u0435\u0434\u0443\u044e\u0449\u0430\u044f \u0441\u0442\u0440\u0430\u043d\u0438\u0446\u0430 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u0430."
                break

        report = render_report(vacancies, warnings, stop_reason=stop_reason)
        result = HhSearchResult(
            request=request,
            text=report,
            vacancies=vacancies,
            warnings=warnings,
            stop_reason=stop_reason,
            started_at=started_at,
        )
        if debug_run is not None:
            result.set_debug_run_directory(debug_run.directory)
        return result

    def _message_result(
        self,
        request: HhSearchRequest,
        message: str,
        warnings: list[str],
        started_at: datetime,
        *,
        debug_run: HhDebugRun | None = None,
    ) -> HhSearchResult:
        result = HhSearchResult(
            request=request,
            text=message,
            warnings=warnings,
            started_at=started_at,
        )
        if debug_run is not None:
            result.set_debug_run_directory(debug_run.directory)
        return result

    async def _wait_for_manual_check(self, page: Any) -> str | None:
        return await wait_for_manual_check_resolution(page, self._collection_policy)

    async def _extract_page_vacancies(
        self,
        page: Any,
        warnings: list[str],
        limit: int | None,
        debug_run: HhDebugRun | None,
    ) -> list[HhVacancy]:
        if debug_run is not None:
            snapshot = await extract_vacancies_debug(page)
            source_html = await get_page_content(page)
            await save_debug_artifacts(
                render_debug_report(snapshot, warnings, url=page.url, limit=limit),
                source_html,
                debug_run,
            )
            vacancies = deduplicate_by_url(
                [
                    HhVacancy(
                        title=row.title.value,
                        company=row.company.value or None,
                        salary=row.salary.value or None,
                        location=row.location.value or None,
                        url=row.url.value,
                    )
                    for row in snapshot.rows
                    if row.included
                ],
                lambda vacancy: vacancy.url,
            )
            if limit is None:
                return vacancies
            return vacancies[:limit]

        return await extract_vacancies(page, limit=limit)

    async def _create_debug_run(
        self,
        request: HhSearchRequest,
        url: str,
        limit: int | None,
    ) -> HhDebugRun | None:
        if not self._parse_debug_enabled or self._parse_debug_dir is None:
            return None
        return await create_debug_run(
            self._parse_debug_dir,
            request,
            start_url=url,
            limit=limit,
        )


async def search_hh_vacancies(
    query: str,
    area: str | None = None,
    only_remote: bool | None = None,
    experience: str | None = None,
    published_period: str | int | None = None,
    limit: int | str | None = None,
    *,
    workflow: HhWorkflow | None = None,
    settings: Settings | None = None,
) -> str:
    """Найти вакансии на hh.ru и прикрепить два отчёта по релевантности названий."""
    original_query = query.strip()
    request_limit = settings.hh_vacancy_limit if limit is None and settings is not None else limit
    request = HhSearchRequest(
        query=normalize_hh_search_query(query),
        area=area,
        only_remote=only_remote,
        experience=experience,
        published_period=published_period,
        limit=request_limit,
    )
    browser_runner: HhBrowserRunner | None = None
    if workflow is None:
        if settings is None:
            raise RuntimeError(
                "\u0414\u043b\u044f \u0437\u0430\u043f\u0443\u0441\u043a\u0430 HH workflow \u043d\u0443\u0436\u043d\u044b \u043d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0438 \u043f\u0440\u0438\u043b\u043e\u0436\u0435\u043d\u0438\u044f."
            )
        browser_service = PlaywrightBrowserService(BrowserRuntimeConfig.from_settings(settings))
        browser_runner = browser_service
        workflow = HhSearchWorkflow(
            vacancy_limit=settings.hh_vacancy_limit,
            browser_runner=browser_service,
            parse_debug_enabled=settings.hh_parse_debug_enabled,
            parse_debug_dir=settings.hh_parse_debug_path,
            collection_policy=collection_policy_from_settings(settings),
        )
    else:
        browser_runner = getattr(workflow, "browser_runner", None) or getattr(
            workflow, "_browser_runner", None
        )

    if hasattr(workflow, "run_detailed"):
        result = await workflow.run_detailed(request)  # type: ignore[attr-defined]
    else:
        text = await workflow.run(request)
        result = HhSearchResult(request=request, text=text)

    if settings is not None and result.vacancies:
        try:
            analyzer, title_analyzer = build_enabled_hh_vacancy_analyzers(settings)
            classification = await classify_hh_vacancies_detailed(
                query=original_query,
                vacancies=result.vacancies,
                analyzer=analyzer,
                title_analyzer=title_analyzer,
                script_enabled=settings.hh_script_classification_enabled,
                title_llm_enabled=settings.hh_title_llm_classification_enabled,
                description_llm_enabled=settings.hh_description_llm_classification_enabled,
                title_llm_max_concurrency=settings.hh_title_llm_max_concurrency,
                browser_runner=browser_runner,
                description_debug_directory=result.debug_run_directory,
                collection_policy=getattr(
                    workflow,
                    "collection_policy",
                    getattr(workflow, "_collection_policy", HhCollectionPolicy()),
                ),
            )
            relevant = [item for item in classification.decisions if item.relevant]
            irrelevant = [item for item in classification.decisions if not item.relevant]
            storage = HhVacancyReportStorage(settings.hh_vacancy_storage_path)
            paths = storage.save_relevance_reports(
                result,
                original_query=original_query,
                relevant=relevant,
                irrelevant=irrelevant,
                unread_count=classification.unread_count,
                classification_stop_reason=classification.stop_reason,
                started_at=result.started_at,
            )
        except Exception:  # noqa: BLE001
            logger.exception(
                "\u041d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c \u0441\u043e\u0445\u0440\u0430\u043d\u0438\u0442\u044c Markdown-\u043e\u0442\u0447\u0451\u0442 HH-\u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0439."
            )
        else:
            for path in paths:
                add_attachment(path, filename=path.name)
            return format_markdown_attachment_reply(
                len(result.vacancies),
                relevant_count=len(relevant),
                irrelevant_count=len(irrelevant),
                unread_count=classification.unread_count,
                stop_reason=classification.stop_reason,
            )

    return result.text


async def respond_hh_vacancies_from_file(
    report_path: str,
    *,
    workflow: HhVacancyResponseWorkflow | None = None,
    settings: Settings | None = None,
    on_manual_check: Callable[[str], Awaitable[None]] | None = None,
) -> str:
    """\u041e\u0442\u043a\u043b\u0438\u043a\u043d\u0443\u0442\u044c\u0441\u044f \u043d\u0430 \u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0438 HH.ru \u0438\u0437 \u0441\u043e\u0445\u0440\u0430\u043d\u0451\u043d\u043d\u043e\u0433\u043e markdown-\u043e\u0442\u0447\u0451\u0442\u0430."""
    if settings is not None:
        try:
            report_path = str(
                resolve_hh_report_path(
                    report_path,
                    storage_path=settings.hh_vacancy_storage_path,
                )
            )
        except ValueError as exc:
            return str(exc)
    if workflow is None:
        if settings is None:
            raise RuntimeError(
                "\u0414\u043b\u044f \u0437\u0430\u043f\u0443\u0441\u043a\u0430 HH workflow \u043d\u0443\u0436\u043d\u044b \u043d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0438 \u043f\u0440\u0438\u043b\u043e\u0436\u0435\u043d\u0438\u044f."
            )
        resume_path = settings.hh_resume_path
        if resume_path is None:
            return "\u0414\u043b\u044f \u043f\u043e\u0434\u0433\u043e\u0442\u043e\u0432\u043a\u0438 \u043e\u0442\u043a\u043b\u0438\u043a\u043e\u0432 \u0437\u0430\u0434\u0430\u0439\u0442\u0435 HH_RESUME_PATH \u0438 \u0443\u043a\u0430\u0436\u0438\u0442\u0435 \u043f\u0443\u0442\u044c \u043a \u0444\u0430\u0439\u043b\u0443 \u0440\u0435\u0437\u044e\u043c\u0435."
        if not resume_path.exists():
            return f"\u0424\u0430\u0439\u043b \u0440\u0435\u0437\u044e\u043c\u0435 \u0438\u0437 HH_RESUME_PATH \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d: {resume_path}"
        if not resume_path.is_file():
            return f"\u041f\u0443\u0442\u044c HH_RESUME_PATH \u043d\u0435 \u044f\u0432\u043b\u044f\u0435\u0442\u0441\u044f \u0444\u0430\u0439\u043b\u043e\u043c: {resume_path}"
        if not resume_path.read_text(encoding="utf-8").strip():
            return "\u0414\u043b\u044f \u043f\u043e\u0434\u0433\u043e\u0442\u043e\u0432\u043a\u0438 \u043e\u0442\u043a\u043b\u0438\u043a\u043e\u0432 \u0437\u0430\u0434\u0430\u0439\u0442\u0435 HH_RESUME_PATH \u0438 \u0443\u043a\u0430\u0436\u0438\u0442\u0435 \u043f\u0443\u0442\u044c \u043a \u0444\u0430\u0439\u043b\u0443 \u0440\u0435\u0437\u044e\u043c\u0435."

        browser_service = PlaywrightBrowserService(BrowserRuntimeConfig.from_settings(settings))
        workflow = HhVacancyResponseWorkflow(
            browser_runner=browser_service,
            response_debug_enabled=settings.hh_parse_debug_enabled,
            response_debug_dir=settings.hh_parse_debug_path,
            collection_policy=collection_policy_from_settings(settings),
            cover_letter_generator=build_hh_cover_letter_generator(settings),
            question_answer_generator=build_hh_question_answer_generator(
                settings,
                answer_bank=load_hh_answer_bank(settings.hh_answers_bank_path),
            ),
            resume_path=resume_path,
            on_manual_check=on_manual_check,
        )
    return await workflow.run(report_path)
