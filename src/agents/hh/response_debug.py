from __future__ import annotations

import asyncio
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from src.agents.hh.page import get_body_text, get_page_content


async def save_hh_response_debug_artifact(
    page: Any,
    url: str,
    reason: str,
    root_dir: Path,
) -> Path | None:
    try:
        page_text = await get_body_text(page)
        page_html = await get_page_content(page)
        debug_dir = await asyncio.to_thread(_create_response_debug_dir, root_dir, url)
        report = "\n".join(
            [
                "HH response debug report",
                f"URL: {url}",
                f"current_url: {getattr(page, 'url', '')}",
                f"reason: {reason}",
                "",
                "page_text:",
                page_text[:4_000],
                "",
            ]
        )
        report_path = debug_dir / "response-report.txt"
        await asyncio.to_thread(report_path.write_text, report, encoding="utf-8")
        if page_html:
            await asyncio.to_thread(
                (debug_dir / "response-source.html").write_text,
                page_html,
                encoding="utf-8",
            )
        return report_path
    except Exception:  # noqa: BLE001
        return None


def _create_response_debug_dir(root_dir: Path, url: str) -> Path:
    root = root_dir / "responses"
    root.mkdir(parents=True, exist_ok=True)
    vacancy_id = _debug_vacancy_id(url)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for index in range(100):
        suffix = "" if index == 0 else f"-{index + 1}"
        debug_dir = root / f"{timestamp}-{vacancy_id}{suffix}"
        try:
            debug_dir.mkdir()
        except FileExistsError:
            continue
        return debug_dir
    raise FileExistsError(f"Cannot create unique HH response debug directory: {root}")


def _debug_vacancy_id(url: str) -> str:
    match = re.search(r"/vacancy/(\d+)", url)
    if match is not None:
        return f"vacancy-{match.group(1)}"
    return "vacancy"
