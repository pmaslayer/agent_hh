from __future__ import annotations

import random
from pathlib import Path
from typing import Any

from src.agents.hh.debug import (
    HhDebugRun,
    create_debug_run,
    extract_vacancies_debug,
    render_debug_report,
    save_debug_artifacts,
)
from src.agents.hh.filters import build_search_url
from src.agents.hh.models import (
    HhBrowserRunner,
    HhCollectionPolicy,
    HhSearchRequest,
    HhVacancy,
    HhWorkflow,
)
from src.agents.hh.page import (
    LOGIN_HINT,
    get_body_text,
    get_next_results_page_url,
    get_page_content,
    load_more_vacancy_cards,
    requires_manual_login,
)
from src.agents.hh.parser import extract_vacancies, render_report
from src.agents.hh.utils import deduplicate_by_url
from src.browser import BrowserRuntimeConfig, PlaywrightBrowserService, PlaywrightUnavailableError
from src.config import Settings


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
        try:
            return await self._browser_runner.run_with_hh_page(
                lambda page: self.run_on_page(page, request)
            )
        except PlaywrightUnavailableError:
            return (
                "Поиск на HH.ru недоступен: пакет Playwright не установлен. "
                "Установите зависимости и выполните `python -m playwright install chromium`."
            )
        except Exception as exc:  # noqa: BLE001
            return f"Не удалось выполнить поиск на HH.ru: {exc}"

    async def run_on_page(self, page: Any, request: HhSearchRequest) -> str:
        warnings: list[str] = []
        url = build_search_url(request, warnings)
        limit = request.limit or self._vacancy_limit

        debug_run = await self._create_debug_run(request, url, limit)

        vacancies: list[HhVacancy] = []
        visited_urls: set[str] = set()
        next_url: str | None = url
        stop_reason = "Выдача закончилась."
        while next_url:
            if next_url in visited_urls:
                stop_reason = "Следующая страница уже была обработана."
                break

            await page.goto(
                next_url,
                wait_until="domcontentloaded",
                timeout=self._browser_runner.hh_timeout_ms,
            )
            visited_urls.add(next_url)

            page_text = await get_body_text(page)
            if requires_manual_login(page.url, page_text):
                return LOGIN_HINT

            await load_more_vacancy_cards(page, self._collection_policy)
            page_vacancies = await self._extract_page_vacancies(page, warnings, limit, debug_run)
            previous_count = len(vacancies)
            vacancies = deduplicate_by_url(
                [*vacancies, *page_vacancies],
                lambda vacancy: vacancy.url,
            )[:limit]
            if len(vacancies) >= limit:
                stop_reason = "Достигнут запрошенный лимит вакансий."
                break
            if len(vacancies) == previous_count:
                stop_reason = "Новые уникальные вакансии не появились."
                break

            next_url = await get_next_results_page_url(page)
            if not next_url:
                stop_reason = "Следующая страница не найдена."
                break

            await self._wait_between_pages(page)

        return render_report(vacancies, warnings, stop_reason=stop_reason)

    async def _wait_between_pages(self, page: Any) -> None:
        if not self._collection_policy.human_scroll_enabled:
            return
        delay_ms = random.randint(
            self._collection_policy.delay_min_ms,
            self._collection_policy.delay_max_ms,
        )
        if delay_ms <= 0:
            return
        wait_for_timeout = getattr(page, "wait_for_timeout", None)
        if wait_for_timeout is None:
            return
        await wait_for_timeout(delay_ms)

    async def _extract_page_vacancies(
        self,
        page: Any,
        warnings: list[str],
        limit: int,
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
            return deduplicate_by_url(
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
            )[:limit]

        return await extract_vacancies(page, limit=limit)

    async def _create_debug_run(
        self,
        request: HhSearchRequest,
        url: str,
        limit: int,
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
    limit: int | None = None,
    *,
    workflow: HhWorkflow | None = None,
    settings: Settings | None = None,
) -> str:
    """Найти вакансии на hh.ru через сохранённый профиль браузера."""
    request = HhSearchRequest(
        query=query,
        area=area,
        only_remote=only_remote,
        experience=experience,
        limit=limit,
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
            collection_policy=HhCollectionPolicy(
                human_scroll_enabled=settings.hh_human_scroll_enabled,
                delay_min_ms=settings.hh_human_delay_min_ms,
                delay_max_ms=settings.hh_human_delay_max_ms,
                scroll_step_min_px=settings.hh_scroll_step_min_px,
                scroll_step_max_px=settings.hh_scroll_step_max_px,
            ),
        )
    return await workflow.run(request)
