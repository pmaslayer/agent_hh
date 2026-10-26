from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from src.agents.hh.search.filters import resolve_published_period
from src.agents.hh.shared.public import HhSearchRequest
from src.agents.hh.vacancies.public import initialize_description_logs

logger = logging.getLogger(__name__)


class HhDebugRun(BaseModel):
    directory: Path
    page_number: int = 0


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
    await initialize_description_logs(run_dir)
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
