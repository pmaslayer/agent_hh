from __future__ import annotations

from typing import Any

from src.agents.hh.models import HhVacancy
from src.agents.hh.scripts import HH_EXTRACT_VACANCIES_SCRIPT
from src.agents.hh.utils import deduplicate_by_url


async def extract_vacancies(page: Any, *, limit: int | None) -> list[HhVacancy]:
    rows = await page.evaluate(HH_EXTRACT_VACANCIES_SCRIPT)
    return build_vacancies_from_rows(rows, limit=limit)


def build_vacancies_from_rows(rows: list[dict[str, Any]], *, limit: int | None) -> list[HhVacancy]:
    vacancies = [
        HhVacancy.model_validate(
            {
                "title": row.get("title", ""),
                "company": row.get("company"),
                "salary": row.get("salary"),
                "location": row.get("location"),
                "url": row.get("url", ""),
            }
        )
        for row in rows
        if row.get("title") and row.get("url")
    ]
    vacancies = deduplicate_by_url(vacancies, lambda vacancy: vacancy.url)
    if limit is None:
        return vacancies
    return vacancies[:limit]


def render_report(
    vacancies: list[HhVacancy], warnings: list[str], *, stop_reason: str | None = None
) -> str:
    parts = [*warnings]
    if not vacancies:
        parts.append("Вакансии на HH.ru не найдены.")
        if stop_reason:
            parts.append(f"Причина остановки: {stop_reason}")
        return "\n".join(parts)

    parts.append(f"Найдено вакансий: {len(vacancies)}")
    if stop_reason:
        parts.append(f"Причина остановки: {stop_reason}")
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
