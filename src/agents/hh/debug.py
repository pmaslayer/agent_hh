from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from src.agents.hh.filters import resolve_published_period
from src.agents.hh.models import HhDebugField, HhDebugSnapshot, HhSearchRequest
from src.agents.hh.scripts import HH_EXTRACT_VACANCIES_DEBUG_SCRIPT
from src.agents.hh.utils import deduplicate_by_url

logger = logging.getLogger(__name__)

DESCRIPTION_EXTRACTION_LOG_NAME = "description-extraction.jsonl"
DESCRIPTION_MODEL_LOG_NAME = "description-model.jsonl"
DESCRIPTION_MODEL_READABLE_LOG_NAME = "description-model.md"
DESCRIPTION_EXTRACTION_READABLE_LOG_NAME = "description-extraction.md"
_DESCRIPTION_EXTRACTION_READABLE_HEADER = "# Журнал извлечения описаний вакансий\n\n"


class HhDebugRun(BaseModel):
    directory: Path
    page_number: int = 0


async def extract_vacancies_debug(page: Any) -> HhDebugSnapshot:
    row_data = await page.evaluate(HH_EXTRACT_VACANCIES_DEBUG_SCRIPT)
    return HhDebugSnapshot.model_validate(row_data)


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


async def save_debug_artifacts(
    report: str,
    source_html: str,
    debug_run: HhDebugRun,
) -> tuple[Path, Path | None]:
    debug_run.page_number += 1
    file_prefix = f"page-{debug_run.page_number:03d}"
    report_path = debug_run.directory / f"{file_prefix}-report.txt"
    source_path = debug_run.directory / f"{file_prefix}-source.html"
    await asyncio.to_thread(report_path.write_text, report, encoding="utf-8")
    if not source_html:
        return report_path, None
    await asyncio.to_thread(source_path.write_text, source_html, encoding="utf-8")
    return report_path, source_path


async def append_description_extraction_log(
    debug_directory: Path,
    *,
    index: int,
    title: str,
    url: str,
    status: str,
    description: str | None = None,
    error: str | None = None,
    error_type: str | None = None,
    duration_seconds: float | None = None,
    navigation_seconds: float | None = None,
) -> None:
    record: dict[str, Any] = {
        "timestamp": datetime.now().astimezone().isoformat(),
        "index": index,
        "title": title,
        "url": url,
        "status": status,
        "duration_seconds": duration_seconds,
        "navigation_seconds": navigation_seconds,
    }
    if status == "success":
        record["description"] = description or ""
    else:
        record["error"] = error or ""
        record["error_type"] = error_type or "Exception"

    try:
        await asyncio.to_thread(
            _append_description_extraction_records,
            debug_directory / DESCRIPTION_EXTRACTION_LOG_NAME,
            debug_directory / DESCRIPTION_EXTRACTION_READABLE_LOG_NAME,
            record,
        )
    except Exception:  # noqa: BLE001
        logger.exception(
            "Не удалось записать журнал извлечения описания вакансии: %s",
            debug_directory / DESCRIPTION_EXTRACTION_LOG_NAME,
        )


def _append_description_extraction_records(
    jsonl_path: Path,
    readable_path: Path,
    record: dict[str, Any],
) -> None:
    with jsonl_path.open("a", encoding="utf-8") as jsonl_file:
        jsonl_file.write(json.dumps(record, ensure_ascii=False) + "\n")
    with readable_path.open("a", encoding="utf-8") as readable_file:
        readable_file.write(_render_description_extraction_record(record))


def _render_description_extraction_record(record: dict[str, Any]) -> str:
    lines = [
        f"## Вакансия {record['index']}: {record['title']}",
        "",
        f"- Время: {record['timestamp']}",
        f"- Статус: `{record['status']}`",
        f"- URL: {record['url']}",
        f"- Время открытия и извлечения: {record['duration_seconds']:.3f} с",
        (
            f"- Время перехода к странице: {record['navigation_seconds']:.3f} с"
            if record["navigation_seconds"] is not None
            else "- Время перехода к странице: не измерено"
        ),
    ]
    if record["status"] == "success":
        lines.extend(["", "### Описание", "", str(record.get("description") or "")])
    else:
        lines.extend(
            [
                f"- Тип ошибки: `{record['error_type']}`",
                f"- Ошибка: {record['error']}",
            ]
        )
    lines.extend(["", "---", "", ""])
    return "\n".join(lines)


async def append_description_model_log(debug_directory: Path, record: dict[str, Any]) -> None:
    """Сохраняет длительность каждой попытки анализа пачки описаний."""
    try:
        await asyncio.to_thread(
            _append_model_record,
            debug_directory / DESCRIPTION_MODEL_LOG_NAME,
            debug_directory / DESCRIPTION_MODEL_READABLE_LOG_NAME,
            record,
        )
    except Exception:  # noqa: BLE001
        logger.exception("Не удалось записать журнал вызовов модели: %s", debug_directory)


def _append_jsonl_record(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as output:
        output.write(json.dumps(record, ensure_ascii=False) + "\n")


def _append_model_record(jsonl_path: Path, readable_path: Path, record: dict[str, Any]) -> None:
    _append_jsonl_record(jsonl_path, record)
    with readable_path.open("a", encoding="utf-8") as output:
        for index, url in zip(record["indexes"], record["urls"], strict=True):
            output.write(
                f"- Вакансия {index}: {url}; общее время пачки "
                f"{record['duration_seconds']:.3f} с; статус {record['status']}"
                f"; ошибка {record['error_type'] or 'нет'}\n"
            )


async def create_debug_run(
    root_dir: Path,
    request: HhSearchRequest,
    *,
    start_url: str,
    limit: int | None,
) -> HhDebugRun:
    started_at = datetime.now()
    run_dir = await asyncio.to_thread(
        _create_unique_run_dir,
        root_dir,
        _build_run_dir_name(started_at, request.query),
    )
    published_period_days = resolve_published_period(request.published_period, [])
    published_period = published_period_days if published_period_days is not None else "all_time"
    meta = "\n".join(
        [
            f"started_at: {started_at.isoformat(timespec='seconds')}",
            f"query: {request.query}",
            f"area: {request.area or ''}",
            f"only_remote: {request.only_remote}",
            f"experience: {request.experience or ''}",
            f"published_period: {published_period}",
            f"limit: {limit if limit is not None else 'all'}",
            f"start_url: {start_url}",
            "",
        ]
    )
    await asyncio.to_thread((run_dir / "meta.txt").write_text, meta, encoding="utf-8")
    await asyncio.to_thread(
        (run_dir / DESCRIPTION_EXTRACTION_LOG_NAME).write_text,
        "",
        encoding="utf-8",
    )
    await asyncio.to_thread(
        (run_dir / DESCRIPTION_EXTRACTION_READABLE_LOG_NAME).write_text,
        _DESCRIPTION_EXTRACTION_READABLE_HEADER,
        encoding="utf-8",
    )
    return HhDebugRun(directory=run_dir)


def _build_run_dir_name(started_at: datetime, query: str) -> str:
    slug = _slugify_query(query)
    return f"{started_at.strftime('%Y%m%d-%H%M%S')}-{slug}"


def _slugify_query(query: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", query.strip().lower())
    slug = slug.strip("-")
    return slug or "hh-search"


def _create_unique_run_dir(root_dir: Path, name: str) -> Path:
    root_dir.mkdir(parents=True, exist_ok=True)
    for index in range(100):
        suffix = "" if index == 0 else f"-{index + 1}"
        run_dir = root_dir / f"{name}{suffix}"
        try:
            run_dir.mkdir()
        except FileExistsError:
            continue
        return run_dir
    raise FileExistsError(f"Cannot create unique HH debug directory: {root_dir / name}")
