from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
DESCRIPTION_MODEL_LOG_NAME = "description-model.jsonl"
DESCRIPTION_MODEL_READABLE_LOG_NAME = "description-model.md"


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
