"""Сохранение и чтение отчётов HH."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.agents.hh.classification.public import HhClassificationResult
from src.agents.hh.reports.messages import format_markdown_attachment_reply
from src.agents.hh.reports.response_report import (
    HhResponseItem,
    HhResponseRunResult,
    render_hh_response_report,
)
from src.agents.hh.reports.response_urls import extract_hh_vacancy_urls_from_markdown
from src.agents.hh.reports.storage import HhVacancyReportStorage, resolve_hh_report_path
from src.agents.hh.shared.public import HhSearchResult


@dataclass(frozen=True)
class HhSavedRelevanceReports:
    paths: tuple[Path, Path]
    relevant_count: int
    irrelevant_count: int
    unread_count: int
    stop_reason: str | None


def save_classification_reports(
    result: HhSearchResult,
    *,
    original_query: str,
    classification: HhClassificationResult,
    storage_path: Path,
) -> HhSavedRelevanceReports:
    """Разделить решения и сохранить два отчёта с прежними именами и текстом."""
    relevant = [item for item in classification.decisions if item.relevant]
    irrelevant = [item for item in classification.decisions if not item.relevant]
    paths = HhVacancyReportStorage(storage_path).save_relevance_reports(
        result,
        original_query=original_query,
        relevant=relevant,
        irrelevant=irrelevant,
        unread_count=classification.unread_count,
        classification_stop_reason=classification.stop_reason,
        started_at=result.started_at,
    )
    return HhSavedRelevanceReports(
        paths=paths,
        relevant_count=len(relevant),
        irrelevant_count=len(irrelevant),
        unread_count=classification.unread_count,
        stop_reason=classification.stop_reason,
    )


__all__ = [
    "HhResponseItem",
    "HhResponseRunResult",
    "HhSavedRelevanceReports",
    "HhVacancyReportStorage",
    "extract_hh_vacancy_urls_from_markdown",
    "format_markdown_attachment_reply",
    "render_hh_response_report",
    "resolve_hh_report_path",
    "save_classification_reports",
]
