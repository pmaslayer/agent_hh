"""Проверки внешних контрактов пакетов HH."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from src.agents.hh import HhSearchRequest, HhSearchWorkflow, search_hh_vacancies
from src.agents.hh.classification.public import (
    HhClassificationResult,
    HhVacancyRelevance,
    classify_vacancies,
)
from src.agents.hh.models import HhSearchRequest as CompatibleSearchRequest
from src.agents.hh.reports.public import save_classification_reports
from src.agents.hh.reports.storage import HhVacancyReportStorage
from src.agents.hh.response.public import respond_hh_vacancies_from_file
from src.agents.hh.search.public import HhSearchWorkflow as PublicSearchWorkflow
from src.agents.hh.search.public import search_hh_vacancies as public_search
from src.agents.hh.shared.public import HhCollectionPolicy, HhSearchResult, HhVacancy
from src.agents.hh.tool import respond_hh_vacancies_from_file as compatible_response
from src.agents.hh.tool import search_hh_vacancies as compatible_search

from tests.agents.hh_helpers import make_settings


def test_old_entry_points_refer_to_public_objects() -> None:
    assert HhSearchRequest is CompatibleSearchRequest
    assert HhSearchWorkflow is PublicSearchWorkflow
    assert search_hh_vacancies is public_search is compatible_search
    assert respond_hh_vacancies_from_file is compatible_response


@pytest.mark.asyncio
async def test_classification_contract_passes_original_query_and_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.agents.hh.classification import public as classification_public

    seen: dict[str, Any] = {}
    analyzer = object()
    title_analyzer = object()
    expected = HhClassificationResult(decisions=[])

    def build(settings: Any) -> tuple[object, object]:
        seen["settings"] = settings
        return analyzer, title_analyzer

    async def classify(**kwargs: Any) -> HhClassificationResult:
        seen.update(kwargs)
        return expected

    monkeypatch.setattr(classification_public, "build_enabled_hh_vacancy_analyzers", build)
    monkeypatch.setattr(classification_public, "classify_hh_vacancies_detailed", classify)
    settings = make_settings()
    vacancies = [HhVacancy(title="Python разработчик", url="https://hh.ru/vacancy/1")]
    policy = HhCollectionPolicy()

    result = await classify_vacancies(
        original_query="Найди Python разработчика",
        vacancies=vacancies,
        settings=settings,
        browser_runner=None,
        collection_policy=policy,
    )

    assert result is expected
    assert seen["query"] == "Найди Python разработчика"
    assert seen["vacancies"] is vacancies
    assert seen["settings"] is settings
    assert seen["analyzer"] is analyzer
    assert seen["title_analyzer"] is title_analyzer
    assert seen["collection_policy"] is policy


def test_report_contract_preserves_files_and_counts(tmp_path: Any) -> None:
    vacancies = [
        HhVacancy(title="Python", url="https://hh.ru/vacancy/1"),
        HhVacancy(title="Java", url="https://hh.ru/vacancy/2"),
    ]
    result = HhSearchResult(
        request=HhSearchRequest(query="python"),
        text="Найдено вакансий: 2",
        vacancies=vacancies,
        started_at=datetime(2026, 10, 26, 12, 30),
    )
    relevant = HhVacancyRelevance(
        vacancy=vacancies[0],
        relevant=True,
        method="script",
        decision_stage="title",
        reason="Python",
    )
    classification = HhClassificationResult(
        decisions=[relevant], unread_count=1, stop_reason="HH просит ручную проверку"
    )
    saved = save_classification_reports(
        result,
        original_query="Найди Python разработчика",
        classification=classification,
        storage_path=tmp_path / "public",
    )
    legacy_paths = HhVacancyReportStorage(tmp_path / "legacy").save_relevance_reports(
        result,
        original_query="Найди Python разработчика",
        relevant=[relevant],
        irrelevant=[],
        unread_count=1,
        classification_stop_reason="HH просит ручную проверку",
        started_at=result.started_at,
    )

    assert (saved.relevant_count, saved.irrelevant_count, saved.unread_count) == (1, 0, 1)
    assert saved.stop_reason == "HH просит ручную проверку"
    assert [path.name for path in saved.paths] == [path.name for path in legacy_paths]
    assert [path.read_bytes() for path in saved.paths] == [
        path.read_bytes() for path in legacy_paths
    ]
