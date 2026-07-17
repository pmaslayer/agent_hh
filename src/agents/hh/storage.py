from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from src.agents.hh.models import HhSearchResult, HhVacancy

_UNSAFE_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\s]+')


def safe_vacancy_report_stem(query: str) -> str:
    stem = _UNSAFE_FILENAME_CHARS_RE.sub("_", query.strip())
    stem = re.sub(r"_+", "_", stem).strip("._ ")
    return stem or "hh_search"


class HhVacancyReportStorage:
    def __init__(self, storage_dir: Path) -> None:
        self._storage_dir = storage_dir

    def save(
        self,
        result: HhSearchResult,
        *,
        started_at: datetime | None = None,
    ) -> Path | None:
        if not result.vacancies:
            return None

        report_time = started_at or result.started_at or datetime.now().astimezone()
        filename = (
            f"{report_time:%Y.%m.%d_%H-%M}_{safe_vacancy_report_stem(result.request.query)}.md"
        )
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        path = self._storage_dir / filename
        path.write_text(render_markdown_report(result, report_time=report_time), encoding="utf-8")
        return path


def render_markdown_report(result: HhSearchResult, *, report_time: datetime | None = None) -> str:
    request = result.request
    created_at = report_time or result.started_at or datetime.now().astimezone()
    lines = [
        f"# HH: {request.query}",
        "",
        f"Время запуска: {created_at:%Y-%m-%d %H:%M:%S %z}".rstrip(),
        "",
        "## Фильтры",
        "",
        f"- area: {_format_filter(request.area)}",
        f"- only_remote: {_format_filter(request.only_remote)}",
        f"- experience: {_format_filter(request.experience)}",
        f"- published_period: {_format_filter(request.published_period)}",
        f"- limit: {_format_filter(request.limit)}",
        "",
        "## Итоги",
        "",
        f"- Причина остановки: {_format_filter(result.stop_reason)}",
        f"- Найдено вакансий: {len(result.vacancies)}",
    ]
    if result.warnings:
        lines.extend(["", "## Предупреждения", ""])
        lines.extend(f"- {warning}" for warning in result.warnings)

    lines.extend(["", "## Вакансии", ""])
    for index, vacancy in enumerate(result.vacancies, start=1):
        lines.extend(_render_vacancy(index, vacancy))

    return "\n".join(lines).rstrip() + "\n"


def _render_vacancy(index: int, vacancy: HhVacancy) -> list[str]:
    return [
        f"### {index}. {vacancy.title}",
        "",
        f"- Компания: {_format_filter(vacancy.company)}",
        f"- Зарплата: {_format_filter(vacancy.salary)}",
        f"- Локация: {_format_filter(vacancy.location)}",
        f"- URL: {vacancy.url}",
        "",
    ]


def _format_filter(value: object) -> str:
    if value is None or value == "":
        return "не задано"
    return str(value)
