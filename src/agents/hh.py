from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlencode

from pydantic import BaseModel, Field, field_validator

from src.config import Settings

LOGIN_HINT = (
    "HH.ru просит войти в аккаунт или пройти проверку. "
    "Откройте ручную авторизацию командой `python -m scripts.hh_login`, "
    "завершите вход в видимом браузере и повторите поиск."
)

AREA_CODES = {
    "москва": "1",
    "санкт-петербург": "2",
    "спб": "2",
    "россия": "113",
}

EXPERIENCE_CODES = {
    "нет опыта": "noExperience",
    "без опыта": "noExperience",
    "noexperience": "noExperience",
    "no_experience": "noExperience",
    "1-3": "between1And3",
    "от 1 до 3": "between1And3",
    "between1and3": "between1And3",
    "3-6": "between3And6",
    "от 3 до 6": "between3And6",
    "between3and6": "between3And6",
    "6+": "moreThan6",
    "более 6": "moreThan6",
    "morethan6": "moreThan6",
}


class HhSearchRequest(BaseModel):
    query: str = Field(min_length=1)
    area: str | None = None
    only_remote: bool | None = None
    experience: str | None = None
    limit: int | None = Field(default=None, ge=1, le=50)

    @field_validator("query")
    @classmethod
    def normalize_query(cls, value: str) -> str:
        return value.strip()

    @field_validator("area", "experience")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class HhVacancy(BaseModel):
    title: str
    company: str | None = None
    salary: str | None = None
    location: str | None = None
    url: str


class HhWorkflow(Protocol):
    async def run(self, request: HhSearchRequest) -> str: ...


class HhSearchWorkflow:
    def __init__(
        self,
        *,
        profile_dir: str,
        vacancy_limit: int,
        headless: bool = False,
    ) -> None:
        self._profile_dir = profile_dir
        self._vacancy_limit = vacancy_limit
        self._headless = headless

    async def run(self, request: HhSearchRequest) -> str:
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return (
                "Поиск на HH.ru недоступен: пакет Playwright не установлен. "
                "Установите зависимости и выполните `python -m playwright install chromium`."
            )

        profile_dir = Path(self._profile_dir)
        await asyncio.to_thread(profile_dir.mkdir, parents=True, exist_ok=True)

        try:
            async with async_playwright() as playwright:
                context = await playwright.chromium.launch_persistent_context(
                    user_data_dir=str(profile_dir),
                    headless=self._headless,
                )
                try:
                    page = context.pages[0] if context.pages else await context.new_page()
                    return await self.run_on_page(page, request)
                finally:
                    await context.close()
        except Exception as exc:  # noqa: BLE001
            return f"Не удалось выполнить поиск на HH.ru: {exc}"

    async def run_on_page(self, page: Any, request: HhSearchRequest) -> str:
        warnings: list[str] = []
        url = self._build_search_url(request, warnings)
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)

        page_text = await self._get_body_text(page)
        if self._requires_manual_login(page.url, page_text):
            return LOGIN_HINT

        limit = request.limit or self._vacancy_limit
        vacancies = await self._extract_vacancies(page, limit=limit)
        return self._render_report(vacancies, warnings)

    def _build_search_url(self, request: HhSearchRequest, warnings: list[str]) -> str:
        params = {"text": request.query}
        if request.only_remote is True:
            params["schedule"] = "remote"

        area_code = self._resolve_area(request.area)
        if area_code:
            params["area"] = area_code
        elif request.area:
            warnings.append(f"Регион не применен: {request.area}.")

        experience_code = self._resolve_experience(request.experience)
        if experience_code:
            params["experience"] = experience_code
        elif request.experience:
            warnings.append(f"Опыт не применен: {request.experience}.")

        return f"https://hh.ru/search/vacancy?{urlencode(params)}"

    def _resolve_area(self, area: str | None) -> str | None:
        if not area:
            return None
        normalized = area.strip().lower()
        if normalized.isdigit():
            return normalized
        return AREA_CODES.get(normalized)

    def _resolve_experience(self, experience: str | None) -> str | None:
        if not experience:
            return None
        normalized = experience.strip().lower().replace(" ", "")
        if experience in EXPERIENCE_CODES.values():
            return experience
        return EXPERIENCE_CODES.get(experience.strip().lower()) or EXPERIENCE_CODES.get(normalized)

    async def _get_body_text(self, page: Any) -> str:
        try:
            return await page.locator("body").inner_text(timeout=5_000)
        except Exception:  # noqa: BLE001
            return ""

    def _requires_manual_login(self, url: str, page_text: str) -> bool:
        normalized_url = url.lower()
        normalized_text = " ".join(page_text.lower().split())
        login_markers = (
            "account/login",
            "account/signup",
            "captcha",
            "проверка безопасности",
            "войдите в аккаунт, чтобы продолжить",
            "подтвердите, что вы не робот",
            "докажите, что вы не робот",
        )
        return any(
            marker in normalized_url or marker in normalized_text for marker in login_markers
        )

    async def _extract_vacancies(self, page: Any, *, limit: int) -> list[HhVacancy]:
        rows = await page.evaluate(
            r"""
            () => {
                const cards = Array.from(document.querySelectorAll(
                    '[data-qa="vacancy-serp__vacancy"], .vacancy-serp-item, [class*="vacancy-card"]'
                )).slice(0, 50);

                const pickText = (root, selectors) => {
                    for (const selector of selectors) {
                        const element = root.querySelector(selector);
                        const value = element?.innerText?.trim().replace(/\s+/g, ' ');
                        if (value) return value;
                    }
                    return '';
                };

                const pickLink = (root) => {
                    const link = root.querySelector(
                        'a[data-qa="serp-item__title"], a[href*="/vacancy/"]'
                    );
                    return link?.href || '';
                };

                return cards.map((card) => ({
                    title: pickText(card, [
                        '[data-qa="serp-item__title"]',
                        'a[href*="/vacancy/"]',
                    ]),
                    company: pickText(card, [
                        '[data-qa="vacancy-serp__vacancy-employer"]',
                        '[data-qa="vacancy-serp__vacancy-employer-text"]',
                        '[class*="company"]',
                    ]),
                    salary: pickText(card, [
                        '[data-qa="vacancy-serp__vacancy-compensation"]',
                        '[class*="compensation"]',
                        '[class*="salary"]',
                    ]),
                    location: pickText(card, [
                        '[data-qa="vacancy-serp__vacancy-address"]',
                        '[class*="address"]',
                    ]),
                    url: pickLink(card),
                })).filter((item) => item.title && item.url);
            }
            """
        )
        vacancies = [HhVacancy.model_validate(row) for row in rows]
        return vacancies[:limit]

    def _render_report(self, vacancies: list[HhVacancy], warnings: list[str]) -> str:
        parts = [*warnings]
        if not vacancies:
            parts.append("Вакансии на HH.ru не найдены.")
            return "\n".join(parts)

        parts.append(f"Найдено вакансий: {len(vacancies)}")
        for index, vacancy in enumerate(vacancies, start=1):
            details = [vacancy.title]
            if vacancy.company:
                details.append(vacancy.company)
            if vacancy.salary:
                details.append(vacancy.salary)
            if vacancy.location:
                details.append(vacancy.location)
            parts.append(f"{index}. {' | '.join(details)}\n{vacancy.url}")
        return "\n".join(parts)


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
        workflow = HhSearchWorkflow(
            profile_dir=str(settings.hh_browser_profile_path),
            vacancy_limit=settings.hh_vacancy_limit,
            headless=settings.browser_headless,
        )
    return await workflow.run(request)
