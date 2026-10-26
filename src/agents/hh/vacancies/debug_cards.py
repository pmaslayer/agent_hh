"""Отладочная запись извлечения карточек HH."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from src.agents.hh.shared.public import HhVacancy, deduplicate_by_url
from src.agents.hh.vacancies.debug_log import (
    DESCRIPTION_EXTRACTION_LOG_NAME,
    DESCRIPTION_EXTRACTION_READABLE_HEADER,
    DESCRIPTION_EXTRACTION_READABLE_LOG_NAME,
)
from src.agents.hh.vacancies.debug_models import HhDebugField, HhDebugSnapshot
from src.agents.hh.vacancies.scripts import HH_EXTRACT_VACANCIES_DEBUG_SCRIPT


async def extract_vacancies_debug(page: Any) -> HhDebugSnapshot:
    row_data = await page.evaluate(HH_EXTRACT_VACANCIES_DEBUG_SCRIPT)
    return HhDebugSnapshot.model_validate(row_data)


async def extract_vacancies_with_debug(
    page: Any,
    warnings: list[str],
    *,
    limit: int | None,
) -> tuple[list[HhVacancy], str]:
    """Вернуть карточки и готовый текст отладки для страницы."""
    snapshot = await extract_vacancies_debug(page)
    report = render_debug_report(snapshot, warnings, url=page.url, limit=limit)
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
    return (vacancies if limit is None else vacancies[:limit]), report


def render_debug_report(
    snapshot: HhDebugSnapshot,
    warnings: list[str],
    *,
    url: str,
    limit: int | None,
) -> str:
    included_rows = deduplicate_by_url(
        [row for row in snapshot.rows if row.included], lambda row: row.url.value
    )
    returned_rows = included_rows if limit is None else included_rows[:limit]
    parts = [
        *warnings,
        "HH debug report",
        f"URL: {url}",
        f"cards_found: {snapshot.cards_found}",
        f"rows_before_filter: {snapshot.rows_before_filter}",
        f"rows_after_filter: {snapshot.rows_after_filter}",
        f"limit: {limit if limit is not None else 'all'}",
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


async def initialize_description_logs(directory: Path) -> None:
    await asyncio.to_thread(
        (directory / DESCRIPTION_EXTRACTION_LOG_NAME).write_text, "", encoding="utf-8"
    )
    await asyncio.to_thread(
        (directory / DESCRIPTION_EXTRACTION_READABLE_LOG_NAME).write_text,
        DESCRIPTION_EXTRACTION_READABLE_HEADER,
        encoding="utf-8",
    )
