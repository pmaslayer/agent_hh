from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlencode

from pydantic import BaseModel, Field, field_validator

from src.agents.hh_utils import deduplicate_by_url
from src.browser import (
    BrowserPageCallback,
    BrowserRuntimeConfig,
    PlaywrightBrowserService,
    PlaywrightUnavailableError,
)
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
    limit: int | None = Field(default=None, validate_default=True)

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

    @field_validator("limit", mode="before")
    @classmethod
    def normalize_limit(cls, value: int | str | None) -> int:
        if value is None:
            return 10
        limit = int(value)
        return min(max(limit, 10), 50)


class HhVacancy(BaseModel):
    title: str
    company: str | None = None
    salary: str | None = None
    location: str | None = None
    url: str


class HhDebugField(BaseModel):
    value: str
    selector: str | None = None


class HhDebugRow(BaseModel):
    index: int
    card_selector: str | None = None
    title: HhDebugField
    company: HhDebugField
    salary: HhDebugField
    location: HhDebugField
    url: HhDebugField
    included: bool
    drop_reason: str | None = None
    raw_text: str


class HhDebugSnapshot(BaseModel):
    cards_found: int
    rows_before_filter: int
    rows_after_filter: int
    rows: list[HhDebugRow]


class HhWorkflow(Protocol):
    async def run(self, request: HhSearchRequest) -> str: ...


class HhBrowserRunner(Protocol):
    @property
    def hh_timeout_ms(self) -> int: ...

    async def run_with_hh_page(self, callback: BrowserPageCallback[str]) -> str: ...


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
        if self._parse_debug_enabled and self._parse_debug_dir is not None:
            snapshot = await extract_vacancies_debug(page)
            await save_debug_report(
                render_debug_report(snapshot, warnings, url=page.url, limit=limit),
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


def build_search_url(request: HhSearchRequest, warnings: list[str]) -> str:
    params = {"text": request.query}
    if request.only_remote is True:
        params["schedule"] = "remote"

    area_code = resolve_area(request.area)
    if area_code:
        params["area"] = area_code
    elif request.area:
        warnings.append(f"Регион не применен: {request.area}.")

    experience_code = resolve_experience(request.experience)
    if experience_code:
        params["experience"] = experience_code
    elif request.experience:
        warnings.append(f"Опыт не применен: {request.experience}.")

    return f"https://hh.ru/search/vacancy?{urlencode(params)}"


def resolve_area(area: str | None) -> str | None:
    if not area:
        return None
    normalized = area.strip().lower()
    if normalized.isdigit():
        return normalized
    return AREA_CODES.get(normalized)


def resolve_experience(experience: str | None) -> str | None:
    if not experience:
        return None
    normalized = experience.strip().lower().replace(" ", "")
    if experience in EXPERIENCE_CODES.values():
        return experience
    return EXPERIENCE_CODES.get(experience.strip().lower()) or EXPERIENCE_CODES.get(normalized)


async def get_body_text(page: Any) -> str:
    try:
        return await page.locator("body").inner_text(timeout=5_000)
    except Exception:  # noqa: BLE001
        return ""


def requires_manual_login(url: str, page_text: str) -> bool:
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
    return any(marker in normalized_url or marker in normalized_text for marker in login_markers)


async def extract_vacancies(page: Any, *, limit: int) -> list[HhVacancy]:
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
    return deduplicate_by_url(vacancies, lambda vacancy: vacancy.url)[:limit]


async def extract_vacancies_debug(page: Any) -> HhDebugSnapshot:
    row_data = await page.evaluate(
        r"""
        () => {
            const cardSelectors = [
                '[data-qa="vacancy-serp__vacancy"]',
                '.vacancy-serp-item',
                '[class*="vacancy-card"]',
            ];
            const cards = Array.from(document.querySelectorAll(cardSelectors.join(', ')))
                .slice(0, 50);

            const normalizeText = (value) => (value || '').trim().replace(/\s+/g, ' ');

            const pickText = (root, selectors) => {
                for (const selector of selectors) {
                    const element = root.querySelector(selector);
                    const value = normalizeText(element?.innerText);
                    if (value) return { value, selector };
                }
                return { value: '', selector: null };
            };

            const pickLink = (root) => {
                const selectors = [
                    'a[data-qa="serp-item__title"]',
                    'a[href*="/vacancy/"]',
                ];
                for (const selector of selectors) {
                    const element = root.querySelector(selector);
                    const value = element?.href || '';
                    if (value) return { value, selector };
                }
                return { value: '', selector: null };
            };

            const findCardSelector = (card) => {
                for (const selector of cardSelectors) {
                    if (card.matches(selector)) return selector;
                }
                return null;
            };

            const rows = cards.map((card, index) => {
                const title = pickText(card, [
                    '[data-qa="serp-item__title"]',
                    'a[href*="/vacancy/"]',
                ]);
                const company = pickText(card, [
                    '[data-qa="vacancy-serp__vacancy-employer"]',
                    '[data-qa="vacancy-serp__vacancy-employer-text"]',
                    '[class*="company"]',
                ]);
                const salary = pickText(card, [
                    '[data-qa="vacancy-serp__vacancy-compensation"]',
                    '[class*="compensation"]',
                    '[class*="salary"]',
                ]);
                const location = pickText(card, [
                    '[data-qa="vacancy-serp__vacancy-address"]',
                    '[class*="address"]',
                ]);
                const url = pickLink(card);
                const included = Boolean(title.value && url.value);
                const missing = [];
                if (!title.value) missing.push('title');
                if (!url.value) missing.push('url');

                return {
                    index: index + 1,
                    card_selector: findCardSelector(card),
                    title,
                    company,
                    salary,
                    location,
                    url,
                    included,
                    drop_reason: included ? null : `missing ${missing.join(', ')}`,
                    raw_text: normalizeText(card.innerText).slice(0, 600),
                };
            });

            return {
                cards_found: cards.length,
                rows_before_filter: rows.length,
                rows_after_filter: rows.filter((row) => row.included).length,
                rows,
            };
        }
        """
    )
    return HhDebugSnapshot.model_validate(row_data)


def render_report(vacancies: list[HhVacancy], warnings: list[str]) -> str:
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


def render_debug_report(
    snapshot: HhDebugSnapshot,
    warnings: list[str],
    *,
    url: str,
    limit: int,
) -> str:
    included_rows = deduplicate_by_url(
        [row for row in snapshot.rows if row.included], lambda row: row.url.value
    )
    returned_rows = included_rows[:limit]
    parts = [
        *warnings,
        "HH debug report",
        f"URL: {url}",
        f"cards_found: {snapshot.cards_found}",
        f"rows_before_filter: {snapshot.rows_before_filter}",
        f"rows_after_filter: {snapshot.rows_after_filter}",
        f"limit: {limit}",
        f"rows_returned_to_llm: {len(returned_rows)}",
    ]

    if not snapshot.rows:
        parts.append("DOM cards were not found.")
        return "\n".join(parts)

    parts.append("Parsed cards:")
    for row in snapshot.rows:
        parts.extend(
            [
                f"{row.index}. included: {str(row.included).lower()}",
                f"card_selector: {row.card_selector or 'not found'}",
                _render_debug_field("title", row.title),
                _render_debug_field("company", row.company),
                _render_debug_field("salary", row.salary),
                _render_debug_field("location", row.location),
                _render_debug_field("url", row.url),
                f"drop_reason: {row.drop_reason or ''}",
                f"raw_text: {row.raw_text}",
            ]
        )
    return "\n".join(parts)


def _render_debug_field(name: str, field: HhDebugField) -> str:
    selector = field.selector or "not found"
    return f"{name}: {field.value} | selector: {selector}"


async def save_debug_report(report: str, target_dir: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target_path = target_dir / f"{timestamp}-hh-parse.txt"
    await asyncio.to_thread(target_dir.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(target_path.write_text, report, encoding="utf-8")
    return target_path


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
