from __future__ import annotations

from pathlib import Path
from typing import Any

from src.agents.hh.debug import (
    extract_vacancies_debug,
    render_debug_report,
    save_debug_artifacts,
)
from src.agents.hh.filters import build_search_url
from src.agents.hh.models import HhBrowserRunner, HhSearchRequest, HhVacancy, HhWorkflow
from src.agents.hh.page import (
    LOGIN_HINT,
    get_body_text,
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
    ) -> None:
        self._vacancy_limit = vacancy_limit
        self._browser_runner = browser_runner
        self._parse_debug_enabled = parse_debug_enabled
        self._parse_debug_dir = parse_debug_dir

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
        await page.goto(
            url,
            wait_until="domcontentloaded",
            timeout=self._browser_runner.hh_timeout_ms,
        )

        page_text = await get_body_text(page)
        if requires_manual_login(page.url, page_text):
            return LOGIN_HINT

        limit = request.limit or self._vacancy_limit
        await load_more_vacancy_cards(page)
        if self._parse_debug_enabled and self._parse_debug_dir is not None:
            snapshot = await extract_vacancies_debug(page)
            source_html = await get_page_content(page)
            await save_debug_artifacts(
                render_debug_report(snapshot, warnings, url=page.url, limit=limit),
                source_html,
                self._parse_debug_dir,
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
            )[:limit]
            return render_report(vacancies, warnings)

        vacancies = await extract_vacancies(page, limit=limit)
        return render_report(vacancies, warnings)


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
    """Найти вакансии на hh.ru через сохраненный профиль браузера."""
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
        )
    return await workflow.run(request)
