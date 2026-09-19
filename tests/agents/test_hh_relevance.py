from __future__ import annotations

import pytest
from src.agents.hh.models import HhVacancy
from src.agents.hh.relevance import (
    HhHybridVacancyRelevanceClassifier,
    HhVacancyLlmBatchResult,
    HhVacancyLlmDecision,
    build_relevance_prompt,
)


def vacancy(title: str, number: int) -> HhVacancy:
    return HhVacancy(title=title, url=f"https://hh.ru/vacancy/{number}")


@pytest.mark.asyncio
async def test_script_marks_explicit_relevant_title() -> None:
    result = await HhHybridVacancyRelevanceClassifier().classify(
        query="Python developer",
        vacancies=[vacancy("Python Backend Engineer", 1)],
    )

    assert result[0].relevant is True
    assert result[0].method == "script"


@pytest.mark.asyncio
async def test_script_marks_explicit_incompatible_title() -> None:
    result = await HhHybridVacancyRelevanceClassifier().classify(
        query="Python developer",
        vacancies=[vacancy("Java Developer", 1)],
    )

    assert result[0].relevant is False
    assert result[0].method == "script"


class FakeBatchAnalyzer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str]]] = []

    async def analyze(self, *, query: str, vacancies: list[HhVacancy]) -> HhVacancyLlmBatchResult:
        self.calls.append((query, [item.title for item in vacancies]))
        return HhVacancyLlmBatchResult(
            decisions=[
                HhVacancyLlmDecision(index=index, relevant=index == 0, reason=f"решение {index}")
                for index in reversed(range(len(vacancies)))
            ]
        )


@pytest.mark.asyncio
async def test_ambiguous_titles_are_sent_in_batches_and_mapped_by_index() -> None:
    analyzer = FakeBatchAnalyzer()
    vacancies = [
        vacancy("Python Engineer", 1),
        vacancy("Python Engineer", 2),
        vacancy("Python Engineer", 3),
    ]

    result = await HhHybridVacancyRelevanceClassifier(analyzer, batch_size=2).classify(
        query="Python backend developer",
        vacancies=vacancies,
    )

    assert len(analyzer.calls) == 2
    assert [item.relevant for item in result] == [True, False, True]
    assert all(item.method == "llm" for item in result)
    assert all("backend" not in title.lower() for _, titles in analyzer.calls for title in titles)


@pytest.mark.asyncio
async def test_incomplete_llm_result_becomes_fallback_irrelevant() -> None:
    class IncompleteAnalyzer:
        async def analyze(
            self, *, query: str, vacancies: list[HhVacancy]
        ) -> HhVacancyLlmBatchResult:
            return HhVacancyLlmBatchResult(
                decisions=[HhVacancyLlmDecision(index=0, relevant=True, reason="неполно")]
            )

    result = await HhHybridVacancyRelevanceClassifier(IncompleteAnalyzer()).classify(
        query="Python backend developer",
        vacancies=[vacancy("Python Engineer", 1), vacancy("Python Engineer", 2)],
    )

    assert [item.relevant for item in result] == [False, False]
    assert all(item.method == "fallback" for item in result)


def test_relevance_prompt_contains_only_query_and_titles() -> None:
    prompt = build_relevance_prompt(
        query="Python developer",
        vacancies=[
            HhVacancy(
                title="Python Developer",
                company="Company should not be included",
                salary="100",
                location="Москва",
                url="https://hh.ru/vacancy/1",
            )
        ],
    )

    assert "Python developer" in prompt
    assert "Python Developer" in prompt
    assert "Company should not be included" not in prompt
    assert "https://hh.ru" not in prompt
