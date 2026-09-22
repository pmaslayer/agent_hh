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
async def test_default_batch_size_is_five_and_keeps_order_around_scripted_decisions() -> None:
    analyzer = FakeBatchAnalyzer()
    vacancies = [
        vacancy("Python Engineer 1", 1),
        vacancy("Python Engineer 2", 2),
        vacancy("Python backend developer", 3),
        vacancy("Python Engineer 4", 4),
        vacancy("Python Engineer 5", 5),
        vacancy("Python Engineer 6", 6),
        vacancy("Python Engineer 7", 7),
    ]

    result = await HhHybridVacancyRelevanceClassifier(analyzer).classify(
        query="Python backend developer",
        vacancies=vacancies,
    )

    assert [[title for title in titles] for _, titles in analyzer.calls] == [
        [
            "Python Engineer 1",
            "Python Engineer 2",
            "Python Engineer 4",
            "Python Engineer 5",
            "Python Engineer 6",
        ],
        ["Python Engineer 7"],
    ]
    assert [item.vacancy.url for item in result] == [
        "https://hh.ru/vacancy/1",
        "https://hh.ru/vacancy/2",
        "https://hh.ru/vacancy/3",
        "https://hh.ru/vacancy/4",
        "https://hh.ru/vacancy/5",
        "https://hh.ru/vacancy/6",
        "https://hh.ru/vacancy/7",
    ]
    assert len(result) == len(vacancies)
    assert [item.relevant for item in result] == [True, False, True, False, False, False, True]
    assert result[2].method == "script"
    assert all(item.method == "llm" for item in result[:2] + result[3:])


@pytest.mark.asyncio
async def test_timeout_splits_batch_before_fallback() -> None:
    class TimeoutOnFullBatchAnalyzer:
        def __init__(self) -> None:
            self.calls: list[int] = []

        async def analyze(
            self, *, query: str, vacancies: list[HhVacancy]
        ) -> HhVacancyLlmBatchResult:
            del query
            self.calls.append(len(vacancies))
            if len(vacancies) == 5:
                raise TimeoutError
            return HhVacancyLlmBatchResult(
                decisions=[
                    HhVacancyLlmDecision(index=index, relevant=True, reason="LLM")
                    for index in range(len(vacancies))
                ]
            )

    analyzer = TimeoutOnFullBatchAnalyzer()
    vacancies = [vacancy("Python Engineer", number) for number in range(1, 6)]

    result = await HhHybridVacancyRelevanceClassifier(analyzer).classify(
        query="Python backend developer",
        vacancies=vacancies,
    )

    assert analyzer.calls == [5, 2, 3]
    assert len(result) == 5
    assert all(item.relevant and item.method == "llm" for item in result)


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


def test_relevance_prompt_contains_query_title_and_description_only() -> None:
    prompt = build_relevance_prompt(
        query="Python developer",
        vacancies=[
            HhVacancy(
                title="Python Developer",
                description="Очищенное описание вакансии",
                company="Company should not be included",
                salary="100",
                location="Москва",
                url="https://hh.ru/vacancy/1",
            )
        ],
    )

    assert "Python developer" in prompt
    assert "Python Developer" in prompt
    assert "Очищенное описание вакансии" in prompt
    assert "Company should not be included" not in prompt
    assert "100" not in prompt
    assert "Москва" not in prompt
    assert "https://hh.ru" not in prompt


@pytest.mark.asyncio
async def test_description_loader_runs_only_for_ambiguous_vacancies() -> None:
    analyzer = FakeBatchAnalyzer()
    loaded_urls: list[str] = []

    async def load_description(vacancy: HhVacancy) -> HhVacancy:
        loaded_urls.append(vacancy.url)
        return vacancy.model_copy(update={"description": "Описание"})

    vacancies = [
        vacancy("Python Developer", 1),
        vacancy("Python Specialist", 2),
    ]
    result = await HhHybridVacancyRelevanceClassifier(
        analyzer,
        description_loader=load_description,
    ).classify(query="Python developer", vacancies=vacancies)

    assert loaded_urls == ["https://hh.ru/vacancy/2"]
    assert analyzer.calls == [("Python developer", ["Python Specialist"])]
    assert result[0].method == "script"
    assert result[1].method == "llm"
    assert result[1].vacancy.description == "Описание"


@pytest.mark.asyncio
async def test_description_load_error_is_fallback_and_does_not_shift_llm_indexes() -> None:
    analyzer = FakeBatchAnalyzer()

    async def load_description(vacancy: HhVacancy) -> HhVacancy:
        if vacancy.url.endswith("/1"):
            raise RuntimeError("страница недоступна")
        return vacancy.model_copy(update={"description": "Описание"})

    result = await HhHybridVacancyRelevanceClassifier(
        analyzer,
        description_loader=load_description,
    ).classify(
        query="Python backend developer",
        vacancies=[vacancy("Python Engineer", 1), vacancy("Python Engineer", 2)],
    )

    assert result[0].relevant is False
    assert result[0].method == "fallback"
    assert "страница недоступна" in result[0].reason
    assert result[1].relevant is True
    assert result[1].method == "llm"
    assert analyzer.calls == [("Python backend developer", ["Python Engineer"])]
