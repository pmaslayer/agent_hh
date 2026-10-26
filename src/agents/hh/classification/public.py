"""Вход в классификацию вакансий HH."""

from __future__ import annotations

from pathlib import Path

from src.agents.hh.classification.browser import classify_hh_vacancies_detailed
from src.agents.hh.classification.llm import build_enabled_hh_vacancy_analyzers
from src.agents.hh.classification.query import normalize_ai_classification_query
from src.agents.hh.classification.relevance import HhClassificationResult, HhVacancyRelevance
from src.agents.hh.classification.rules import _script_decision
from src.agents.hh.shared.public import HhBrowserRunner, HhCollectionPolicy, HhVacancy
from src.config import Settings


async def classify_vacancies(
    *,
    original_query: str,
    vacancies: list[HhVacancy],
    settings: Settings,
    browser_runner: HhBrowserRunner | None,
    collection_policy: HhCollectionPolicy,
    debug_directory: Path | None = None,
) -> HhClassificationResult:
    """Создать включённые анализаторы и оценить вакансии по исходному запросу."""
    analyzer, title_analyzer = build_enabled_hh_vacancy_analyzers(settings)
    return await classify_hh_vacancies_detailed(
        query=original_query,
        vacancies=vacancies,
        analyzer=analyzer,
        title_analyzer=title_analyzer,
        script_enabled=settings.hh_script_classification_enabled,
        title_llm_enabled=settings.hh_title_llm_classification_enabled,
        description_llm_enabled=settings.hh_description_llm_classification_enabled,
        title_llm_max_concurrency=settings.hh_title_llm_max_concurrency,
        browser_runner=browser_runner,
        description_debug_directory=debug_directory,
        collection_policy=collection_policy,
    )


def is_script_rejected_title(*, query: str, title: str) -> bool:
    """Проверить, отклоняют ли правила название вакансии."""
    decision = _script_decision(query=query, title=title)
    return decision is not None and decision["relevant"] is False


__all__ = [
    "HhClassificationResult",
    "HhVacancyRelevance",
    "classify_vacancies",
    "is_script_rejected_title",
    "normalize_ai_classification_query",
]
