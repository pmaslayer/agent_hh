from __future__ import annotations

from pathlib import Path
from time import monotonic
from typing import Any

from src.agents.hh.classification.relevance import (
    HhClassificationResult,
    HhHybridVacancyRelevanceClassifier,
    HhVacancyBatchAnalyzer,
    HhVacancyRelevance,
    HhVacancyTitleBatchAnalyzer,
)
from src.agents.hh.shared.public import HhBrowserRunner, HhCollectionPolicy, HhVacancy
from src.agents.hh.vacancies.public import (
    HhVacancyDescriptionLoader,
    append_description_extraction_log,
)


async def classify_hh_vacancies(
    *,
    query: str,
    vacancies: list[HhVacancy],
    analyzer: HhVacancyBatchAnalyzer | None,
    browser_runner: HhBrowserRunner | None,
    collection_policy: HhCollectionPolicy,
    title_analyzer: HhVacancyTitleBatchAnalyzer | None = None,
    script_enabled: bool = True,
    title_llm_enabled: bool = True,
    description_llm_enabled: bool = True,
    title_llm_max_concurrency: int = 3,
    description_debug_directory: Path | None = None,
) -> list[HhVacancyRelevance]:
    return (
        await classify_hh_vacancies_detailed(
            query=query,
            vacancies=vacancies,
            analyzer=analyzer,
            browser_runner=browser_runner,
            collection_policy=collection_policy,
            title_analyzer=title_analyzer,
            script_enabled=script_enabled,
            title_llm_enabled=title_llm_enabled,
            description_llm_enabled=description_llm_enabled,
            title_llm_max_concurrency=title_llm_max_concurrency,
            description_debug_directory=description_debug_directory,
        )
    ).decisions


async def classify_hh_vacancies_detailed(
    *,
    query: str,
    vacancies: list[HhVacancy],
    analyzer: HhVacancyBatchAnalyzer | None,
    browser_runner: HhBrowserRunner | None,
    collection_policy: HhCollectionPolicy,
    title_analyzer: HhVacancyTitleBatchAnalyzer | None = None,
    script_enabled: bool = True,
    title_llm_enabled: bool = True,
    description_llm_enabled: bool = True,
    title_llm_max_concurrency: int = 3,
    description_debug_directory: Path | None = None,
) -> HhClassificationResult:
    if browser_runner is None:
        return await HhHybridVacancyRelevanceClassifier(
            analyzer,
            title_analyzer=title_analyzer,
            script_enabled=script_enabled,
            title_llm_enabled=title_llm_enabled,
            description_llm_enabled=description_llm_enabled,
            title_llm_max_concurrency=title_llm_max_concurrency,
        ).classify_detailed(
            query=query,
            vacancies=vacancies,
        )

    async def classify_on_page(page: Any) -> HhClassificationResult:
        description_loader = HhVacancyDescriptionLoader(
            page,
            timeout_ms=browser_runner.hh_timeout_ms,
            collection_policy=collection_policy,
        )
        load_description = description_loader.load
        if description_debug_directory is not None:
            vacancy_indexes = {id(vacancy): index for index, vacancy in enumerate(vacancies)}

            async def load_description(vacancy: HhVacancy) -> HhVacancy:
                index = vacancy_indexes.get(id(vacancy), -1)
                started = monotonic()
                try:
                    loaded_vacancy = await description_loader.load(vacancy)
                except Exception as exc:  # noqa: BLE001
                    await append_description_extraction_log(
                        description_debug_directory,
                        index=index,
                        title=vacancy.title,
                        url=vacancy.url,
                        status="error",
                        error=str(exc) or type(exc).__name__,
                        error_type=type(exc).__name__,
                        duration_seconds=monotonic() - started,
                        navigation_seconds=getattr(
                            description_loader, "navigation_duration_seconds", None
                        ),
                    )
                    raise
                await append_description_extraction_log(
                    description_debug_directory,
                    index=index,
                    title=vacancy.title,
                    url=vacancy.url,
                    status="success",
                    description=loaded_vacancy.description,
                    duration_seconds=monotonic() - started,
                    navigation_seconds=getattr(
                        description_loader, "navigation_duration_seconds", None
                    ),
                )
                return loaded_vacancy

        relevance_classifier = HhHybridVacancyRelevanceClassifier(
            analyzer,
            title_analyzer=title_analyzer,
            script_enabled=script_enabled,
            title_llm_enabled=title_llm_enabled,
            description_llm_enabled=description_llm_enabled,
            title_llm_max_concurrency=title_llm_max_concurrency,
            description_loader=load_description,
            description_debug_directory=description_debug_directory,
        )
        return await relevance_classifier.classify_detailed(query=query, vacancies=vacancies)

    return await browser_runner.run_with_hh_page(classify_on_page)
