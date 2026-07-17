from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from src.agents.artifacts import add_attachment
from src.agents.hh.debug import (
    HhDebugRun,
    create_debug_run,
    extract_vacancies_debug,
    render_debug_report,
    save_debug_artifacts,
)
from src.agents.hh.filters import build_clean_results_url, build_search_url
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
    maybe_wait_page_dwell,
    requires_manual_login,
    search_via_hh_ui,
    wait_before_first_scroll,
    wait_for_manual_check_resolution,
    wait_like_user,
)
from src.agents.hh.parser import extract_vacancies, render_report
from src.agents.hh.response import HhVacancyResponseWorkflow
from src.agents.hh.storage import HhVacancyReportStorage
from src.agents.hh.utils import deduplicate_by_url
from src.browser import BrowserRuntimeConfig, PlaywrightBrowserService, PlaywrightUnavailableError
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
                    "Поиск на HH.ru недоступен: пакет Playwright не установлен. "
                    "Установите зависимости и выполните `python -m playwright install chromium`."
                ),
                started_at=started_at,
            )
        except Exception as exc:  # noqa: BLE001
            return HhSearchResult(
                request=request,
                text=f"Не удалось выполнить поиск на HH.ru: {exc}",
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
        limit = request.limit
        started_at = started_at or datetime.now().astimezone()

        debug_run = await self._create_debug_run(request, url, limit)

        vacancies: list[HhVacancy] = []
        visited_urls: set[str] = set()
        next_url: str | None = None if self._collection_policy.use_ui_search else url
        current_page_loaded = self._collection_policy.use_ui_search
        stop_reason = "Выдача закончилась."

        if self._collection_policy.use_ui_search:
            search_message = await search_via_hh_ui(
                page,
                request.query,
                self._collection_policy,
                self._browser_runner.hh_timeout_ms,
                url,
            )
            if search_message is not None:
                return self._message_result(request, search_message, warnings, started_at)
            manual_check_message = await self._wait_for_manual_check(page)
            if manual_check_message is not None:
                return self._message_result(request, manual_check_message, warnings, started_at)
            clean_url = build_clean_results_url(str(getattr(page, "url", "")), request, warnings)
            if clean_url != str(getattr(page, "url", "")):
                await page.goto(
                    clean_url,
                    wait_until="domcontentloaded",
                    timeout=self._browser_runner.hh_timeout_ms,
                )
                manual_check_message = await self._wait_for_manual_check(page)
                if manual_check_message is not None:
                    return self._message_result(request, manual_check_message, warnings, started_at)
        while current_page_loaded or next_url:
            if next_url is not None:
                if next_url in visited_urls:
                    stop_reason = "Следующая страница уже была обработана."
                    break

                await page.goto(
                    next_url,
                    wait_until="domcontentloaded",
                    timeout=self._browser_runner.hh_timeout_ms,
                )
                manual_check_message = await self._wait_for_manual_check(page)
                if manual_check_message is not None:
                    return self._message_result(request, manual_check_message, warnings, started_at)
                visited_urls.add(next_url)
                next_url = None
            else:
                current_url = str(getattr(page, "url", ""))
                if current_url in visited_urls:
                    stop_reason = "Следующая страница уже была обработана."
                    break
                if current_url:
                    visited_urls.add(current_url)
                current_page_loaded = False

            manual_check_message = await self._wait_for_manual_check(page)
            if manual_check_message is not None:
                return self._message_result(request, manual_check_message, warnings, started_at)

            page_text = await get_body_text(page)
            if requires_manual_login(page.url, page_text):
                return self._message_result(request, LOGIN_HINT, warnings, started_at)

            await wait_before_first_scroll(page, self._collection_policy)
            await load_more_vacancy_cards(page, self._collection_policy)
            page_vacancies = await self._extract_page_vacancies(page, warnings, limit, debug_run)
            previous_count = len(vacancies)
            vacancies = deduplicate_by_url(
                [*vacancies, *page_vacancies],
                lambda vacancy: vacancy.url,
            )
            if limit is not None:
                vacancies = vacancies[:limit]
                if len(vacancies) >= limit:
                    stop_reason = "Достигнут запрошенный лимит вакансий."
                    break
            if len(vacancies) == previous_count:
                stop_reason = "Новые уникальные вакансии не появились."
                break

            await maybe_wait_page_dwell(page, self._collection_policy)
            await wait_like_user(page, self._collection_policy)
            if self._collection_policy.click_next_page:
                clicked_next = await click_next_results_page(page, self._collection_policy)
                if clicked_next:
                    current_page_loaded = True
                    continue

            next_url = await get_next_results_page_url(page)
            if not next_url:
                stop_reason = "Следующая страница не найдена."
                break

            await wait_like_user(page, self._collection_policy)

        report = render_report(vacancies, warnings, stop_reason=stop_reason)
        return HhSearchResult(
            request=request,
            text=report,
            vacancies=vacancies,
            warnings=warnings,
            stop_reason=stop_reason,
            started_at=started_at,
        )

    def _message_result(
        self,
        request: HhSearchRequest,
        message: str,
        warnings: list[str],
        started_at: datetime,
    ) -> HhSearchResult:
        return HhSearchResult(
            request=request,
            text=message,
            warnings=warnings,
            started_at=started_at,
        )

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


def _collection_policy_from_settings(settings: Settings) -> HhCollectionPolicy:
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
    """Найти вакансии на hh.ru через сохранённый профиль браузера."""
    request_limit = settings.hh_vacancy_limit if limit is None and settings is not None else limit
    request = HhSearchRequest(
        query=query,
        area=area,
        only_remote=only_remote,
        experience=experience,
        published_period=published_period,
        limit=request_limit,
    )
    if workflow is None:
        if settings is None:
            raise RuntimeError("Для запуска HH workflow нужны настройки приложения.")
        browser_service = PlaywrightBrowserService(BrowserRuntimeConfig.from_settings(settings))
        workflow = HhSearchWorkflow(
            vacancy_limit=settings.hh_vacancy_limit,
            browser_runner=browser_service,
            parse_debug_enabled=settings.hh_parse_debug_enabled,
            parse_debug_dir=settings.hh_parse_debug_path,
            collection_policy=_collection_policy_from_settings(settings),
        )

    if hasattr(workflow, "run_detailed"):
        result = await workflow.run_detailed(request)  # type: ignore[attr-defined]
    else:
        text = await workflow.run(request)
        result = HhSearchResult(request=request, text=text)

    if settings is not None and result.vacancies:
        try:
            storage = HhVacancyReportStorage(settings.hh_vacancy_storage_path)
            path = storage.save(result)
        except Exception:  # noqa: BLE001
            logger.exception("Не удалось сохранить Markdown-отчёт HH-вакансий.")
        else:
            if path is not None:
                add_attachment(path, filename=path.name)
                return _format_markdown_attachment_reply(len(result.vacancies))

    return result.text


async def respond_hh_vacancies_from_file(
    report_path: str,
    *,
    workflow: HhVacancyResponseWorkflow | None = None,
    settings: Settings | None = None,
) -> str:
    """Откликнуться на вакансии HH.ru из сохранённого markdown-отчёта."""
    if settings is not None:
        try:
            report_path = str(
                _resolve_hh_report_path(
                    report_path,
                    storage_path=settings.hh_vacancy_storage_path,
                )
            )
        except ValueError as exc:
            return str(exc)
    if workflow is None:
        if settings is None:
            raise RuntimeError("Для запуска HH workflow нужны настройки приложения.")
        browser_service = PlaywrightBrowserService(BrowserRuntimeConfig.from_settings(settings))
        workflow = HhVacancyResponseWorkflow(
            browser_runner=browser_service,
            response_debug_enabled=settings.hh_parse_debug_enabled,
            response_debug_dir=settings.hh_parse_debug_path,
        )
    return await workflow.run(report_path)


def _resolve_hh_report_path(report_path: str, *, storage_path: Path) -> Path:
    raw_path = Path(report_path).expanduser()
    candidates: list[Path] = []

    def add_candidate(path: Path) -> None:
        if path not in candidates:
            candidates.append(path)

    add_candidate(raw_path)
    if raw_path.suffix == "":
        add_candidate(raw_path.with_suffix(".md"))
    if raw_path.name == str(raw_path):
        add_candidate(storage_path / raw_path)
        if raw_path.suffix == "":
            add_candidate(storage_path / raw_path.with_suffix(".md"))

    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate

    checked = "\n".join(f"- {candidate}" for candidate in candidates)
    raise ValueError(f"Markdown-отчёт HH не найден. Проверенные пути:\n{checked}")


def _format_markdown_attachment_reply(vacancy_count: int) -> str:
    return f"Готово: найдено вакансий: {vacancy_count}. Отчёт приложен Markdown-файлом."
