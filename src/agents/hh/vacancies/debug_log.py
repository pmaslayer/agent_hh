from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
DESCRIPTION_EXTRACTION_LOG_NAME = "description-extraction.jsonl"
DESCRIPTION_EXTRACTION_READABLE_LOG_NAME = "description-extraction.md"
DESCRIPTION_EXTRACTION_READABLE_HEADER = "# Журнал извлечения описаний вакансий\n\n"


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
