from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any

from src.agents.hh.models import HhDebugField, HhDebugSnapshot
from src.agents.hh.scripts import HH_EXTRACT_VACANCIES_DEBUG_SCRIPT
from src.agents.hh.utils import deduplicate_by_url


async def extract_vacancies_debug(page: Any) -> HhDebugSnapshot:
    row_data = await page.evaluate(HH_EXTRACT_VACANCIES_DEBUG_SCRIPT)
    return HhDebugSnapshot.model_validate(row_data)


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


async def save_debug_artifacts(
    report: str, source_html: str, target_dir: Path
) -> tuple[Path, Path | None]:
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    report_path = target_dir / f"{timestamp}-hh-parse.txt"
    source_path = target_dir / f"{timestamp}-hh-source.html"
    await asyncio.to_thread(target_dir.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(report_path.write_text, report, encoding="utf-8")
    if not source_html:
        return report_path, None
    await asyncio.to_thread(source_path.write_text, source_html, encoding="utf-8")
    return report_path, source_path
