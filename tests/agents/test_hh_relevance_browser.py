from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from src.agents.hh.classification.browser import (
    classify_hh_vacancies,
    classify_hh_vacancies_detailed,
)
from src.agents.hh.classification.relevance import (
    HhVacancyLlmBatchResult,
    HhVacancyLlmDecision,
    HhVacancyTitleLlmBatchResult,
    HhVacancyTitleLlmDecision,
)
from src.agents.hh.reports.storage import HhVacancyReportStorage
from src.agents.hh.shared.models import (
    HhCollectionPolicy,
    HhSearchRequest,
    HhSearchResult,
    HhVacancy,
)
from src.agents.hh.vacancies.text import HhVacancyInspectionStopped

from tests.agents.hh_helpers import FakeHhBrowserRunner, FakePage


class FakeAnalyzer:
    def __init__(self, decisions: list[HhVacancyLlmDecision]) -> None:
        self.decisions = decisions
        self.calls: list[list[str]] = []
        self.descriptions: list[list[str | None]] = []

    async def analyze(self, *, query: str, vacancies: list[HhVacancy]) -> HhVacancyLlmBatchResult:
        self.calls.append([vacancy.title for vacancy in vacancies])
        self.descriptions.append([vacancy.description for vacancy in vacancies])
        return HhVacancyLlmBatchResult(decisions=self.decisions)


class FakeTitleAnalyzer:
    def __init__(self, statuses: list[str]) -> None:
        self.statuses = statuses
        self.calls: list[list[str]] = []

    async def analyze(
        self, *, query: str, vacancies: list[HhVacancy]
    ) -> HhVacancyTitleLlmBatchResult:
        del query
        self.calls.append([vacancy.title for vacancy in vacancies])
        return HhVacancyTitleLlmBatchResult(
            decisions=[
                HhVacancyTitleLlmDecision(
                    index=index,
                    status=self.statuses[index],
                    reason="решение по названию",
                )
                for index in range(len(vacancies))
            ]
        )


class FakeDescriptionLoader:
    calls: list[str] = []
    descriptions: dict[str, str] = {}
    errors: dict[str, Exception] = {}

    def __init__(
        self,
        page: Any,
        *,
        timeout_ms: int,
        collection_policy: HhCollectionPolicy,
    ) -> None:
        del page, timeout_ms, collection_policy

    async def load(self, vacancy: HhVacancy) -> HhVacancy:
        self.calls.append(vacancy.url)
        if vacancy.url in self.errors:
            raise self.errors[vacancy.url]
        return vacancy.model_copy(update={"description": self.descriptions[vacancy.url]})


def _read_records(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.asyncio
async def test_description_extraction_log_keeps_full_unicode_text_and_skips_script_decisions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    FakeDescriptionLoader.calls = []
    vacancies = [
        HhVacancy(title="Python Developer", url="https://hh.ru/vacancy/1"),
        HhVacancy(title="Python Specialist", url="https://hh.ru/vacancy/2"),
        HhVacancy(title="Java Developer", url="https://hh.ru/vacancy/3"),
    ]
    description = "Первая строка\nUnicode: ё ☃\nПоследняя строка"
    FakeDescriptionLoader.descriptions = {vacancies[1].url: description}
    FakeDescriptionLoader.errors = {}
    monkeypatch.setattr(
        "src.agents.hh.classification.browser.HhVacancyDescriptionLoader",
        FakeDescriptionLoader,
    )

    analyzer = FakeAnalyzer([HhVacancyLlmDecision(index=0, relevant=True, reason="подходит")])
    result = await classify_hh_vacancies(
        query="Python developer",
        vacancies=vacancies,
        analyzer=analyzer,
        browser_runner=FakeHhBrowserRunner(FakePage()),
        collection_policy=HhCollectionPolicy(),
        description_debug_directory=tmp_path,
    )

    records = _read_records(tmp_path / "description-extraction.jsonl")
    readable_log = (tmp_path / "description-extraction.md").read_text(encoding="utf-8")
    assert FakeDescriptionLoader.calls == [vacancies[1].url]
    assert len(records) == 1
    assert isinstance(records[0]["duration_seconds"], float)
    assert records[0]["duration_seconds"] >= 0
    assert records[0] == {
        "timestamp": records[0]["timestamp"],
        "index": 1,
        "title": "Python Specialist",
        "url": "https://hh.ru/vacancy/2",
        "status": "success",
        "duration_seconds": records[0]["duration_seconds"],
        "navigation_seconds": None,
        "description": description,
    }
    assert "## Вакансия 1: Python Specialist" in readable_log
    assert "- Статус: `success`" in readable_log
    assert "### Описание\n\nПервая строка\nUnicode: ё ☃\nПоследняя строка" in readable_log
    assert result[0].method == "script"
    assert result[2].method == "script"
    assert result[1].vacancy.description == description


@pytest.mark.asyncio
async def test_description_extraction_log_keeps_errors_and_preserves_llm_indexes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    FakeDescriptionLoader.calls = []
    vacancies = [
        HhVacancy(title="Python Engineer", url="https://hh.ru/vacancy/1"),
        HhVacancy(title="Python Engineer", url="https://hh.ru/vacancy/2"),
        HhVacancy(title="Python Engineer", url="https://hh.ru/vacancy/3"),
    ]
    FakeDescriptionLoader.descriptions = {
        vacancies[1].url: "Описание второй",
        vacancies[2].url: "Описание третьей",
    }
    FakeDescriptionLoader.errors = {vacancies[0].url: ValueError("нет доступа")}
    monkeypatch.setattr(
        "src.agents.hh.classification.browser.HhVacancyDescriptionLoader",
        FakeDescriptionLoader,
    )

    analyzer = FakeAnalyzer(
        [
            HhVacancyLlmDecision(index=1, relevant=False, reason="вторая"),
            HhVacancyLlmDecision(index=0, relevant=True, reason="первая загруженная"),
        ]
    )
    result = await classify_hh_vacancies(
        query="Python backend developer",
        vacancies=vacancies,
        analyzer=analyzer,
        browser_runner=FakeHhBrowserRunner(FakePage()),
        collection_policy=HhCollectionPolicy(),
        description_debug_directory=tmp_path,
    )

    records = _read_records(tmp_path / "description-extraction.jsonl")
    readable_log = (tmp_path / "description-extraction.md").read_text(encoding="utf-8")
    assert [record["index"] for record in records] == [0, 1, 2]
    assert records[0]["status"] == "error"
    assert records[0]["error"] == "нет доступа"
    assert records[0]["error_type"] == "ValueError"
    assert records[0]["duration_seconds"] >= 0
    assert records[1]["description"] == "Описание второй"
    assert records[2]["description"] == "Описание третьей"
    assert "## Вакансия 0: Python Engineer" in readable_log
    assert "- Статус: `error`" in readable_log
    assert "- Тип ошибки: `ValueError`" in readable_log
    assert "- Ошибка: нет доступа" in readable_log
    assert result[0].method == "fallback"
    assert result[1].vacancy.url == vacancies[1].url
    assert result[1].relevant is True
    assert result[2].vacancy.url == vacancies[2].url
    assert result[2].relevant is False
    assert analyzer.calls == [["Python Engineer", "Python Engineer"]]
    assert analyzer.descriptions == [["Описание второй", "Описание третьей"]]
    model_records = _read_records(tmp_path / "description-model.jsonl")
    assert len(model_records) == 1
    assert model_records[0]["indexes"] == [1, 2]
    assert model_records[0]["urls"] == [vacancies[1].url, vacancies[2].url]
    assert model_records[0]["status"] == "success"
    assert model_records[0]["duration_seconds"] >= 0


@pytest.mark.asyncio
async def test_browser_loads_description_only_for_uncertain_title_decision(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    FakeDescriptionLoader.calls = []
    vacancies = [
        HhVacancy(title="ML-инженер", url="https://hh.ru/vacancy/1"),
        HhVacancy(title="Data Scientist", url="https://hh.ru/vacancy/2"),
        HhVacancy(title="Python Engineer", url="https://hh.ru/vacancy/3"),
    ]
    FakeDescriptionLoader.descriptions = {vacancies[2].url: "Описание Python вакансии"}
    FakeDescriptionLoader.errors = {}
    monkeypatch.setattr(
        "src.agents.hh.classification.browser.HhVacancyDescriptionLoader",
        FakeDescriptionLoader,
    )

    analyzer = FakeAnalyzer([HhVacancyLlmDecision(index=0, relevant=True, reason="описание")])
    title_analyzer = FakeTitleAnalyzer(["relevant", "irrelevant", "uncertain"])
    page = FakePage()
    result = await classify_hh_vacancies(
        query="AI инженер",
        vacancies=vacancies,
        analyzer=analyzer,
        title_analyzer=title_analyzer,
        browser_runner=FakeHhBrowserRunner(page),
        collection_policy=HhCollectionPolicy(),
        description_debug_directory=tmp_path,
    )

    assert [item.relevant for item in result] == [True, False, True]
    assert FakeDescriptionLoader.calls == [vacancies[2].url]
    assert title_analyzer.calls == [[vacancy.title for vacancy in vacancies]]
    assert page.goto_calls == []


@pytest.mark.asyncio
async def test_standard_route_loads_all_pending_descriptions_and_sends_titles_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    FakeDescriptionLoader.calls = []
    vacancies = [
        HhVacancy(title="Frontend-разработчик (AI Agent)", url="https://hh.ru/vacancy/1"),
        HhVacancy(title="AI-разметчик данных", url="https://hh.ru/vacancy/2"),
        HhVacancy(title="PHP-разработчик", url="https://hh.ru/vacancy/3"),
    ]
    FakeDescriptionLoader.descriptions = {
        vacancies[1].url: "Разметка данных для обучения AI-моделей",
        vacancies[2].url: "Разработка AI-агентов на PHP",
    }
    FakeDescriptionLoader.errors = {}
    monkeypatch.setattr(
        "src.agents.hh.classification.browser.HhVacancyDescriptionLoader",
        FakeDescriptionLoader,
    )
    analyzer = FakeAnalyzer(
        [
            HhVacancyLlmDecision(index=0, relevant=True, reason="разметка для моделей"),
            HhVacancyLlmDecision(index=1, relevant=True, reason="разработка агентов"),
        ]
    )

    result = await classify_hh_vacancies(
        query="AI разработчик",
        vacancies=vacancies,
        analyzer=analyzer,
        browser_runner=FakeHhBrowserRunner(FakePage()),
        collection_policy=HhCollectionPolicy(),
    )

    assert result[0].method == "script" and not result[0].relevant
    assert FakeDescriptionLoader.calls == [vacancies[1].url, vacancies[2].url]
    assert analyzer.calls == [[vacancies[1].title, vacancies[2].title]]
    assert analyzer.descriptions == [
        [
            "Разметка данных для обучения AI-моделей",
            "Разработка AI-агентов на PHP",
        ]
    ]
    assert all(item.relevant and item.method == "llm" for item in result[1:])


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["HH просит войти", "HH просит пройти капчу"])
async def test_manual_stop_keeps_completed_batch_and_omits_unread_from_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reason: str
) -> None:
    FakeDescriptionLoader.calls = []
    vacancies = [
        HhVacancy(title="Python Engineer", url=f"https://hh.ru/vacancy/{index}")
        for index in range(1, 4)
    ]
    FakeDescriptionLoader.descriptions = {vacancies[0].url: "Описание первой"}
    FakeDescriptionLoader.errors = {vacancies[1].url: HhVacancyInspectionStopped(reason)}
    monkeypatch.setattr(
        "src.agents.hh.classification.browser.HhVacancyDescriptionLoader", FakeDescriptionLoader
    )
    analyzer = FakeAnalyzer([HhVacancyLlmDecision(index=0, relevant=True, reason="подходит")])

    classified = await classify_hh_vacancies_detailed(
        query="Python backend developer",
        vacancies=vacancies,
        analyzer=analyzer,
        browser_runner=FakeHhBrowserRunner(FakePage()),
        collection_policy=HhCollectionPolicy(),
    )

    assert FakeDescriptionLoader.calls == [vacancies[0].url, vacancies[1].url]
    assert analyzer.calls == [[vacancies[0].title]]
    assert classified.stop_reason == reason
    assert classified.unread_count == 2
    assert [item.vacancy.url for item in classified.decisions] == [vacancies[0].url]
    result = HhSearchResult(
        request=HhSearchRequest(query="Python backend developer"), text="", vacancies=vacancies
    )
    paths = HhVacancyReportStorage(tmp_path).save_relevance_reports(
        result,
        original_query="Python developer",
        relevant=classified.decisions,
        irrelevant=[],
        unread_count=classified.unread_count,
        classification_stop_reason=classified.stop_reason,
    )
    for path in paths:
        report = path.read_text(encoding="utf-8")
        assert "Оценено вакансий: 1" in report
        assert "Осталось непрочитанных: 2" in report
        assert reason in report
        assert vacancies[1].url not in report
        assert vacancies[2].url not in report
