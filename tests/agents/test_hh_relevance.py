from __future__ import annotations

import json
from pathlib import Path

import pytest
from src.agents.hh.classification.relevance import (
    HhHybridVacancyRelevanceClassifier,
    HhVacancyLlmBatchResult,
    HhVacancyLlmDecision,
    build_relevance_prompt,
)
from src.agents.hh.classification.rules import _is_ai_context_query
from src.agents.hh.shared.models import HhVacancy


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


class FixedBatchAnalyzer:
    def __init__(self, *, relevant: bool) -> None:
        self.relevant = relevant
        self.calls: list[tuple[str, list[str], list[str | None]]] = []

    async def analyze(self, *, query: str, vacancies: list[HhVacancy]) -> HhVacancyLlmBatchResult:
        self.calls.append(
            (query, [item.title for item in vacancies], [item.description for item in vacancies])
        )
        return HhVacancyLlmBatchResult(
            decisions=[
                HhVacancyLlmDecision(
                    index=index, relevant=self.relevant, reason="решение тестового анализатора"
                )
                for index in range(len(vacancies))
            ]
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("title", "description"),
    [
        (
            "Программист разработчик (Python)",
            "Разработка backend-сервисов, интеграции LLM и RAG-моделей в AI-продукт.",
        ),
        (
            "Бизнес-аналитик по автоматизации и AI",
            "Поиск процессов для автоматизации, создание AI-прототипов и интеграций.",
        ),
    ],
)
async def test_ai_query_sends_adjacent_ai_roles_to_llm(
    title: str,
    description: str,
) -> None:
    analyzer = FixedBatchAnalyzer(relevant=True)
    result = await HhHybridVacancyRelevanceClassifier(analyzer).classify(
        query="AI инженер",
        vacancies=[vacancy(title, 1).model_copy(update={"description": description})],
    )

    assert result[0].relevant is True
    assert result[0].method == "llm"
    assert analyzer.calls == [("AI разработчик", [title], [description])]


@pytest.mark.asyncio
async def test_ai_query_keeps_accidental_ai_mention_irrelevant() -> None:
    analyzer = FixedBatchAnalyzer(relevant=False)
    description = "В работе иногда используется ChatGPT как пользовательский инструмент."
    result = await HhHybridVacancyRelevanceClassifier(analyzer).classify(
        query="AI инженер",
        vacancies=[
            vacancy("Ассистент руководителя", 1).model_copy(update={"description": description})
        ],
    )

    assert result[0].relevant is False
    assert result[0].method == "llm"
    assert analyzer.calls == [("AI разработчик", ["Ассистент руководителя"], [description])]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "title",
    [
        "Фронтенд разработчик",
        "Frontend-разработчик (AI Agent / SDLC Automation)",
        "Senior Frontend Developer (GigaCode)",
    ],
)
async def test_general_ai_developer_query_excludes_frontend_position(title: str) -> None:
    analyzer = FixedBatchAnalyzer(relevant=True)
    result = await HhHybridVacancyRelevanceClassifier(analyzer).classify(
        query="AI разработчик", vacancies=[vacancy(title, 1)]
    )

    assert result[0].relevant is False
    assert result[0].method == "script"
    assert analyzer.calls == []


@pytest.mark.asyncio
async def test_explicit_ai_frontend_query_keeps_frontend_position() -> None:
    analyzer = FixedBatchAnalyzer(relevant=True)
    result = await HhHybridVacancyRelevanceClassifier(analyzer).classify(
        query="AI frontend разработчик",
        vacancies=[vacancy("Frontend-разработчик (AI Agent)", 1)],
    )

    assert result[0].relevant is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "title",
    [
        "Full-stack разработчик AI-first",
        "Junior-разработчик / Junior-программист",
        "AI-разметчик данных",
        "Технический руководитель / AI Tech Lead продукта",
        "PHP-разработчик AI-агентов",
    ],
)
async def test_ai_adjacent_roles_remain_candidates(title: str) -> None:
    analyzer = FixedBatchAnalyzer(relevant=True)
    result = await HhHybridVacancyRelevanceClassifier(analyzer).classify(
        query="AI разработчик", vacancies=[vacancy(title, 1)]
    )

    assert result[0].relevant is True


@pytest.mark.parametrize(
    "query",
    ["автоматизацией", "автоматизация бизнес-процессов"],
)
def test_automation_queries_are_ai_context(query: str) -> None:
    assert _is_ai_context_query(query) is True


@pytest.mark.asyncio
async def test_mixed_developer_and_analyst_title_is_not_rejected() -> None:
    result = await HhHybridVacancyRelevanceClassifier().classify(
        query="Python developer",
        vacancies=[vacancy("Python Developer / Data Analyst / Master Data Specialist", 1)],
    )

    assert result[0].relevant is True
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
async def test_timeout_splits_batch_before_fallback(tmp_path: Path) -> None:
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

    result = await HhHybridVacancyRelevanceClassifier(
        analyzer, description_debug_directory=tmp_path
    ).classify(
        query="Python backend developer",
        vacancies=vacancies,
    )

    assert analyzer.calls == [5, 2, 3]
    assert len(result) == 5
    assert all(item.relevant and item.method == "llm" for item in result)
    records = [
        json.loads(line)
        for line in (tmp_path / "description-model.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [record["indexes"] for record in records] == [[0, 1, 2, 3, 4], [0, 1], [2, 3, 4]]
    assert [record["status"] for record in records] == ["error", "success", "success"]
    assert records[0]["error_type"] == "TimeoutError"


@pytest.mark.asyncio
async def test_unexpected_model_behavior_splits_batch_before_fallback() -> None:
    class UnexpectedOnBatchAnalyzer:
        def __init__(self) -> None:
            self.calls: list[int] = []

        async def analyze(
            self, *, query: str, vacancies: list[HhVacancy]
        ) -> HhVacancyLlmBatchResult:
            del query
            self.calls.append(len(vacancies))
            if len(vacancies) > 1:
                from pydantic_ai.exceptions import UnexpectedModelBehavior

                raise UnexpectedModelBehavior("пакетный ответ модели некорректен")
            return HhVacancyLlmBatchResult(
                decisions=[HhVacancyLlmDecision(index=0, relevant=True, reason="LLM")]
            )

    analyzer = UnexpectedOnBatchAnalyzer()
    vacancies = [vacancy("Python Developer", number) for number in range(1, 4)]

    result = await HhHybridVacancyRelevanceClassifier(analyzer).classify(
        query="AI инженер",
        vacancies=vacancies,
    )

    assert analyzer.calls == [3, 1, 2, 1, 1]
    assert [item.relevant for item in result] == [True, True, True]
    assert all(item.method == "llm" for item in result)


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
    assert all(item.decision_stage == "fallback" for item in result)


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
async def test_data_analyst_titles_are_sent_to_llm_with_descriptions() -> None:
    class AlwaysRelevantAnalyzer:
        def __init__(self) -> None:
            self.descriptions: list[str | None] = []

        async def analyze(
            self, *, query: str, vacancies: list[HhVacancy]
        ) -> HhVacancyLlmBatchResult:
            del query
            self.descriptions = [item.description for item in vacancies]
            return HhVacancyLlmBatchResult(
                decisions=[
                    HhVacancyLlmDecision(
                        index=index,
                        relevant=True,
                        reason="Python используется в работе",
                    )
                    for index in range(len(vacancies))
                ]
            )

    analyzer = AlwaysRelevantAnalyzer()

    async def load_description(vacancy: HhVacancy) -> HhVacancy:
        return vacancy.model_copy(
            update={"description": "Использование Python и нейросетей для анализа данных."}
        )

    result = await HhHybridVacancyRelevanceClassifier(
        analyzer,
        description_loader=load_description,
    ).classify(
        query="Python developer",
        vacancies=[vacancy("Аналитик данных Junior", 1), vacancy("Аналитик данных Junior", 2)],
    )

    assert [item.relevant for item in result] == [True, True]
    assert all(item.method == "llm" for item in result)
    assert analyzer.descriptions == [
        "Использование Python и нейросетей для анализа данных.",
        "Использование Python и нейросетей для анализа данных.",
    ]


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
