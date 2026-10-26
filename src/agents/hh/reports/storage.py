from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Literal

from src.agents.hh.classification.public import HhVacancyRelevance
from src.agents.hh.shared.public import HhSearchResult, HhVacancy

_UNSAFE_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\s]+')


def safe_vacancy_report_stem(query: str) -> str:
    stem = _UNSAFE_FILENAME_CHARS_RE.sub("_", query.strip())
    stem = re.sub(r"_+", "_", stem).strip("._ ")
    return stem or "hh_search"


def resolve_hh_report_path(report_path: str, *, storage_path: Path) -> Path:
    """Найти Markdown-отчёт по указанному пути или имени в каталоге хранения."""
    raw_path = Path(report_path).expanduser()
    candidates: list[Path] = []

    def add_candidate(path: Path) -> None:
        if path not in candidates:
            candidates.append(path)

    add_candidate(raw_path)
    if raw_path.suffix == "":
        add_candidate(raw_path.with_suffix(".md"))
    if raw_path.name == str(raw_path):
        add_candidate(storage_path / raw_path)
        if raw_path.suffix == "":
            add_candidate(storage_path / raw_path.with_suffix(".md"))

    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate

    checked = "\n".join(f"- {candidate}" for candidate in candidates)
    raise ValueError(f"Markdown-отчёт HH не найден. Проверенные пути:\n{checked}")


LiteralCategory = Literal["relevant", "irrelevant"]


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

    def save_relevance_reports(
        self,
        result: HhSearchResult,
        *,
        original_query: str,
        relevant: Sequence[HhVacancyRelevance],
        irrelevant: Sequence[HhVacancyRelevance],
        unread_count: int = 0,
        classification_stop_reason: str | None = None,
        started_at: datetime | None = None,
    ) -> tuple[Path, Path]:
        """Сохранить два отчёта с одинаковым временем запуска."""
        report_time = started_at or result.started_at or datetime.now().astimezone()
        stem = safe_vacancy_report_stem(original_query)
        method_counts = {method: 0 for method in ("script", "llm", "fallback")}
        stage_counts = {stage: 0 for stage in ("title", "description", "fallback")}
        llm_stage_counts = {stage: 0 for stage in ("title", "description")}
        for item in [*relevant, *irrelevant]:
            method_counts[item.method] += 1
            stage_counts[item.decision_stage] += 1
            if item.method == "llm":
                llm_stage_counts[item.decision_stage] += 1
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        relevant_path = self._storage_dir / f"{report_time:%Y.%m.%d_%H-%M}_{stem}_relevant.md"
        irrelevant_path = self._storage_dir / f"{report_time:%Y.%m.%d_%H-%M}_{stem}_irrelevant.md"
        relevant_path.write_text(
            render_relevance_report(
                result,
                original_query=original_query,
                category="relevant",
                items=relevant,
                relevant_count=len(relevant),
                irrelevant_count=len(irrelevant),
                unread_count=unread_count,
                classification_stop_reason=classification_stop_reason,
                method_counts=method_counts,
                stage_counts=stage_counts,
                llm_stage_counts=llm_stage_counts,
                report_time=report_time,
            ),
            encoding="utf-8",
        )
        irrelevant_path.write_text(
            render_relevance_report(
                result,
                original_query=original_query,
                category="irrelevant",
                items=irrelevant,
                relevant_count=len(relevant),
                irrelevant_count=len(irrelevant),
                unread_count=unread_count,
                classification_stop_reason=classification_stop_reason,
                method_counts=method_counts,
                stage_counts=stage_counts,
                llm_stage_counts=llm_stage_counts,
                report_time=report_time,
            ),
            encoding="utf-8",
        )
        return relevant_path, irrelevant_path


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


def render_relevance_report(
    result: HhSearchResult,
    *,
    original_query: str,
    category: LiteralCategory,
    items: Sequence[HhVacancyRelevance],
    relevant_count: int,
    irrelevant_count: int,
    unread_count: int = 0,
    classification_stop_reason: str | None = None,
    method_counts: dict[str, int],
    stage_counts: dict[str, int],
    llm_stage_counts: dict[str, int],
    report_time: datetime,
) -> str:
    """Сформировать отчёт одной категории после фильтрации по названию."""
    all_items = list(items)
    report_llm_title_count = sum(
        item.method == "llm" and item.decision_stage == "title" for item in all_items
    )
    report_llm_description_count = sum(
        item.method == "llm" and item.decision_stage == "description" for item in all_items
    )
    category_title = "Релевантные вакансии" if category == "relevant" else "Нерелевантные вакансии"
    lines = [
        f"# HH: {original_query}",
        "",
        f"Время запуска: {report_time:%Y-%m-%d %H:%M:%S %z}".rstrip(),
        "",
        "## Поисковый запрос",
        "",
        f"- Исходный запрос: {original_query}",
        f"- Запрос для HH: {result.request.query}",
        "",
        "## Фильтры HH",
        "",
        f"- area: {_format_filter(result.request.area)}",
        f"- only_remote: {_format_filter(result.request.only_remote)}",
        f"- experience: {_format_filter(result.request.experience)}",
        f"- published_period: {_format_filter(result.request.published_period)}",
        f"- limit: {_format_filter(result.request.limit)}",
        "",
        "## Итоги",
        "",
        f"- Всего найдено вакансий: {len(result.vacancies)}",
        f"- Оценено вакансий: {relevant_count + irrelevant_count}",
        f"- Осталось непрочитанных: {unread_count}",
        f"- Релевантных: {relevant_count}",
        f"- Нерелевантных: {irrelevant_count}",
        f"- В этом отчёте: {len(all_items)}",
        f"- Решено скриптом (всего): {method_counts['script']}",
        f"- Решено через LLM (всего): {method_counts['llm']}",
        f"- Решено по названию (всего): {stage_counts['title']}",
        f"- Решено через LLM по названию (всего): {llm_stage_counts['title']}",
        f"- Решено через LLM по описанию (всего): {llm_stage_counts['description']}",
        f"- Переведено в fallback (всего): {method_counts['fallback']}",
        f"- Решено скриптом в этом отчёте: {sum(item.method == 'script' for item in all_items)}",
        f"- Решено через LLM в этом отчёте: {sum(item.method == 'llm' for item in all_items)}",
        "- Решено по названию в этом отчёте: "
        f"{sum(item.decision_stage == 'title' for item in all_items)}",
        f"- Решено через LLM по названию в этом отчёте: {report_llm_title_count}",
        f"- Решено через LLM по описанию в этом отчёте: {report_llm_description_count}",
        "- Переведено в fallback в этом отчёте: "
        f"{sum(item.method == 'fallback' for item in all_items)}",
        f"- Причина остановки: {_format_filter(result.stop_reason)}",
    ]
    if classification_stop_reason is not None:
        lines.append(f"- Причина остановки оценки: {classification_stop_reason}")
    if result.warnings:
        lines.extend(["", "## Предупреждения", ""])
        lines.extend(f"- {warning}" for warning in result.warnings)

    lines.extend(["", f"## {category_title}", ""])
    if not all_items:
        lines.append("В этой категории вакансий нет.")
    else:
        for index, item in enumerate(all_items, start=1):
            lines.extend(_render_relevance_vacancy(index, item))
    return "\n".join(lines).rstrip() + "\n"


def _render_relevance_vacancy(index: int, item: HhVacancyRelevance) -> list[str]:
    vacancy = item.vacancy
    method_name = {
        "script": "скрипт",
        "llm": "LLM",
        "fallback": "fallback",
    }[item.method]
    return [
        f"### {index}. {vacancy.title}",
        "",
        f"- Компания: {_format_filter(vacancy.company)}",
        f"- Зарплата: {_format_filter(vacancy.salary)}",
        f"- Локация: {_format_filter(vacancy.location)}",
        f"- URL: {vacancy.url}",
        f"- Релевантность: {'да' if item.relevant else 'нет'}",
        f"- Метод решения: {method_name}",
        f"- Метод решения (код): {item.method}",
        "- Уровень классификации: "
        + {"title": "название", "description": "описание", "fallback": "fallback"}[
            item.decision_stage
        ],
        f"- Причина: {item.reason}",
        "",
    ]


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
