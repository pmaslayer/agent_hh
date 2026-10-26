from __future__ import annotations

import asyncio

import pytest
from src.agents.hh.classification.relevance import (
    HhHybridVacancyRelevanceClassifier,
    HhVacancyLlmBatchResult,
    HhVacancyLlmDecision,
    HhVacancyTitleLlmBatchResult,
    HhVacancyTitleLlmDecision,
    build_title_relevance_prompt,
)
from src.agents.hh.classification.rules import needs_description_for_ai_product_growth
from src.agents.hh.shared.models import HhVacancy


def vacancy(title: str, number: int) -> HhVacancy:
    return HhVacancy(title=title, url=f"https://hh.ru/vacancy/{number}")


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
                HhVacancyLlmDecision(index=index, relevant=self.relevant, reason="решение")
                for index in range(len(vacancies))
            ]
        )


class FakeTitleAnalyzer:
    def __init__(self, statuses: list[str] | None = None) -> None:
        self.statuses = statuses
        self.calls: list[tuple[str, list[str]]] = []

    async def analyze(
        self, *, query: str, vacancies: list[HhVacancy]
    ) -> HhVacancyTitleLlmBatchResult:
        self.calls.append((query, [item.title for item in vacancies]))
        statuses = self.statuses or ["uncertain"] * len(vacancies)
        return HhVacancyTitleLlmBatchResult(
            decisions=[
                HhVacancyTitleLlmDecision(
                    index=index,
                    status=statuses[index % len(statuses)],
                    reason="решение по названию",
                )
                for index in range(len(vacancies))
            ]
        )


def test_title_prompt_contains_only_query_and_titles() -> None:
    prompt = build_title_relevance_prompt(
        query="AI инженер",
        vacancies=[
            HhVacancy(
                title="AI Engineer",
                description="Описание не должно попасть в prompt",
                company="Компания не должна попасть в prompt",
                salary="100",
                location="Москва",
                url="https://hh.ru/vacancy/1",
            )
        ],
    )

    assert "AI инженер" in prompt and "AI Engineer" in prompt
    assert "Описание не должно попасть в prompt" not in prompt
    assert "Компания не должна попасть в prompt" not in prompt
    assert "100" not in prompt and "Москва" not in prompt
    assert "https://hh.ru" not in prompt


@pytest.mark.asyncio
async def test_title_decisions_are_final_and_skip_description_loading() -> None:
    title_analyzer = FakeTitleAnalyzer(["relevant", "irrelevant"])
    description_analyzer = FixedBatchAnalyzer(relevant=False)
    loaded_urls: list[str] = []

    async def load_description(vacancy: HhVacancy) -> HhVacancy:
        loaded_urls.append(vacancy.url)
        return vacancy.model_copy(update={"description": "Описание"})

    result = await HhHybridVacancyRelevanceClassifier(
        description_analyzer,
        title_analyzer=title_analyzer,
        description_loader=load_description,
    ).classify(
        query="AI инженер",
        vacancies=[vacancy("ML-инженер", 1), vacancy("Data Scientist", 2)],
    )

    assert [item.relevant for item in result] == [True, False]
    assert all(item.method == "llm" for item in result)
    assert [item.decision_stage for item in result] == ["title", "title"]
    assert description_analyzer.calls == [] and loaded_urls == []


@pytest.mark.asyncio
async def test_script_decisions_do_not_enter_title_stage_and_java_stays_rejected() -> None:
    title_analyzer = FakeTitleAnalyzer(["relevant"])
    result = await HhHybridVacancyRelevanceClassifier(
        title_analyzer=title_analyzer,
    ).classify(
        query="Python developer",
        vacancies=[vacancy("Python Developer", 1), vacancy("Java Developer", 2)],
    )

    assert [item.relevant for item in result] == [True, False]
    assert [item.method for item in result] == ["script", "script"]
    assert [item.decision_stage for item in result] == ["title", "title"]
    assert title_analyzer.calls == []


@pytest.mark.asyncio
async def test_uncertain_title_is_sent_to_description_stage() -> None:
    title_analyzer = FakeTitleAnalyzer(["uncertain"])
    description_analyzer = FixedBatchAnalyzer(relevant=True)
    loaded_urls: list[str] = []

    async def load_description(vacancy: HhVacancy) -> HhVacancy:
        loaded_urls.append(vacancy.url)
        return vacancy.model_copy(update={"description": "Техническое описание"})

    result = await HhHybridVacancyRelevanceClassifier(
        description_analyzer,
        title_analyzer=title_analyzer,
        description_loader=load_description,
    ).classify(
        query="AI инженер",
        vacancies=[vacancy("Программист разработчик (Python)", 1)],
    )

    assert result[0].relevant and result[0].method == "llm"
    assert result[0].decision_stage == "description"
    assert loaded_urls == ["https://hh.ru/vacancy/1"]
    assert description_analyzer.calls[0][1:] == (
        ["Программист разработчик (Python)"],
        ["Техническое описание"],
    )


@pytest.mark.asyncio
async def test_ai_product_growth_title_rejection_is_reviewed_by_description() -> None:
    title_analyzer = FakeTitleAnalyzer(["irrelevant"])
    description_analyzer = FixedBatchAnalyzer(relevant=True)
    loaded_urls: list[str] = []

    async def load_description(item: HhVacancy) -> HhVacancy:
        loaded_urls.append(item.url)
        return item.model_copy(update={"description": "Создание автоматизированных AI-решений"})

    result = await HhHybridVacancyRelevanceClassifier(
        description_analyzer,
        title_analyzer=title_analyzer,
        description_loader=load_description,
    ).classify(
        query="AI разработчик",
        vacancies=[vacancy("Руководитель по росту продукта (AI-native)", 1)],
    )

    assert loaded_urls == ["https://hh.ru/vacancy/1"]
    assert len(description_analyzer.calls) == 1
    assert result[0].relevant is True
    assert result[0].decision_stage == "description"


@pytest.mark.parametrize(
    ("query", "title", "expected"),
    [
        ("AI разработчик", "Руководитель по росту продукта (AI-native)", True),
        ("AI разработчик", "Product Growth Lead (Gen AI)", True),
        ("AI разработчик", "Growth-маркетолог AI-продукта", False),
        ("AI разработчик", "Менеджер по продажам и росту AI-продукта", False),
        ("AI разработчик", "Руководитель по росту продукта", False),
        ("Python разработчик", "Руководитель по росту продукта (AI-native)", False),
    ],
)
def test_ai_product_growth_review_boundary(query: str, title: str, expected: bool) -> None:
    assert needs_description_for_ai_product_growth(query=query, title=title) is expected


@pytest.mark.asyncio
async def test_ai_adjacent_roles_are_allowed_by_title_and_random_ai_roles_are_not_loaded() -> None:
    title_analyzer = FakeTitleAnalyzer(["relevant", "relevant", "irrelevant", "irrelevant"])
    description_analyzer = FixedBatchAnalyzer(relevant=True)
    loaded_urls: list[str] = []

    async def load_description(vacancy: HhVacancy) -> HhVacancy:
        loaded_urls.append(vacancy.url)
        return vacancy.model_copy(update={"description": "Описание"})

    vacancies = [
        vacancy("Бизнес-аналитик по автоматизации и AI", 1),
        vacancy("Маркетолог технического AI-продукта", 2),
        vacancy("Ассистент руководителя", 3),
        vacancy("Менеджер по продажам AI", 4),
    ]
    result = await HhHybridVacancyRelevanceClassifier(
        description_analyzer,
        title_analyzer=title_analyzer,
        description_loader=load_description,
    ).classify(query="AI инженер", vacancies=vacancies)

    assert [item.relevant for item in result] == [True, True, True, False]
    assert loaded_urls == ["https://hh.ru/vacancy/3"]
    assert len(description_analyzer.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("title", "status"),
    [
        ("Ассистент руководителя", "irrelevant"),
        ("Системный администратор", "irrelevant"),
        ("Разработчик 1С AI", "relevant"),
        ("QA-разработчик AI", "relevant"),
    ],
)
async def test_ambiguous_ai_title_requires_description(title: str, status: str) -> None:
    title_analyzer = FakeTitleAnalyzer([status])
    description_analyzer = FixedBatchAnalyzer(relevant=True)

    async def load_description(item: HhVacancy) -> HhVacancy:
        return item.model_copy(update={"description": "Внедрение AI-автоматизации"})

    result = await HhHybridVacancyRelevanceClassifier(
        description_analyzer,
        title_analyzer=title_analyzer,
        description_loader=load_description,
    ).classify(query="ИИ инженер", vacancies=[vacancy(title, 1)])

    assert result[0].decision_stage == "description"
    assert description_analyzer.calls


@pytest.mark.asyncio
async def test_title_batches_use_ten_vacancies() -> None:
    title_analyzer = FakeTitleAnalyzer(["relevant"])
    vacancies = [vacancy("Python Engineer", index) for index in range(1, 12)]

    result = await HhHybridVacancyRelevanceClassifier(
        title_analyzer=title_analyzer,
    ).classify(query="AI инженер", vacancies=vacancies)

    assert len(result) == len(vacancies)
    assert sorted(len(titles) for _, titles in title_analyzer.calls) == [1, 10]


@pytest.mark.asyncio
async def test_title_batches_are_concurrent_with_configured_limit_and_keep_order() -> None:
    class DelayedAnalyzer(FakeTitleAnalyzer):
        def __init__(self) -> None:
            super().__init__(["relevant"])
            self.active = 0
            self.maximum_active = 0

        async def analyze(
            self, *, query: str, vacancies: list[HhVacancy]
        ) -> HhVacancyTitleLlmBatchResult:
            self.active += 1
            self.maximum_active = max(self.maximum_active, self.active)
            try:
                await asyncio.sleep(0.02 if vacancies[0].title.endswith("1") else 0.001)
                return await super().analyze(query=query, vacancies=vacancies)
            finally:
                self.active -= 1

    analyzer = DelayedAnalyzer()
    vacancies = [vacancy(f"Python Engineer {index}", index) for index in range(1, 32)]
    result = await HhHybridVacancyRelevanceClassifier(
        title_analyzer=analyzer, title_llm_max_concurrency=2
    ).classify(query="AI Engineer", vacancies=vacancies)

    assert analyzer.maximum_active == 2
    assert [item.vacancy.url for item in result] == [item.url for item in vacancies]


@pytest.mark.asyncio
async def test_title_analyzer_error_goes_to_description_stage() -> None:
    class BrokenTitleAnalyzer:
        async def analyze(
            self, *, query: str, vacancies: list[HhVacancy]
        ) -> HhVacancyTitleLlmBatchResult:
            del query, vacancies
            raise RuntimeError("title LLM недоступен")

    description_analyzer = FixedBatchAnalyzer(relevant=True)
    loaded_urls: list[str] = []

    async def load_description(vacancy: HhVacancy) -> HhVacancy:
        loaded_urls.append(vacancy.url)
        return vacancy.model_copy(update={"description": "Описание"})

    result = await HhHybridVacancyRelevanceClassifier(
        description_analyzer,
        title_analyzer=BrokenTitleAnalyzer(),
        description_loader=load_description,
    ).classify(query="AI инженер", vacancies=[vacancy("Python Engineer", 1)])

    assert result[0].relevant and result[0].method == "llm"
    assert loaded_urls == ["https://hh.ru/vacancy/1"]
    assert len(description_analyzer.calls) == 1
