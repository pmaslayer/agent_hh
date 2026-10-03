from __future__ import annotations

import pytest
from src.agents.hh.models import HhVacancy
from src.agents.hh.relevance import (
    HhHybridVacancyRelevanceClassifier,
    HhVacancyLlmBatchResult,
    HhVacancyLlmDecision,
)
from src.agents.hh.relevance_negative_titles import _CONFIRMED_TITLE_KEYS, _CONFIRMED_TITLES


def vacancy(title: str, number: int) -> HhVacancy:
    return HhVacancy(title=title, url=f"https://hh.ru/vacancy/{number}")


class FixedBatchAnalyzer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str], list[str | None]]] = []

    async def analyze(self, *, query: str, vacancies: list[HhVacancy]) -> HhVacancyLlmBatchResult:
        self.calls.append(
            (query, [item.title for item in vacancies], [item.description for item in vacancies])
        )
        return HhVacancyLlmBatchResult(
            decisions=[
                HhVacancyLlmDecision(index=index, relevant=True, reason="тестовое решение")
                for index in range(len(vacancies))
            ]
        )


class TitleAnalyzerSpy:
    def __init__(self) -> None:
        self.calls = 0

    async def analyze(self, *, query: str, vacancies: list[HhVacancy]) -> None:
        self.calls += 1
        raise AssertionError("LLM не должен вызываться")


@pytest.mark.asyncio
async def test_all_confirmed_titles_skip_description_and_both_llm_stages() -> None:
    assert len(_CONFIRMED_TITLES) == 591
    assert len(_CONFIRMED_TITLE_KEYS) == len(_CONFIRMED_TITLES)
    assert "QA инженер (Python/AI)" in _CONFIRMED_TITLES
    analyzer = FixedBatchAnalyzer()
    title_analyzer = TitleAnalyzerSpy()
    loaded: list[str] = []

    async def load_description(item: HhVacancy) -> str:
        loaded.append(item.title)
        return "Описание"

    result = await HhHybridVacancyRelevanceClassifier(
        analyzer, title_analyzer=title_analyzer, description_loader=load_description
    ).classify(
        query="AI разработчик",
        vacancies=[vacancy(title, index) for index, title in enumerate(_CONFIRMED_TITLES, 1)],
    )

    assert len(result) == 591
    assert all(not item.relevant and item.method == "script" for item in result)
    assert loaded == []
    assert title_analyzer.calls == 0
    assert analyzer.calls == []


@pytest.mark.asyncio
async def test_confirmed_title_is_not_rejected_for_its_own_query() -> None:
    title = "Ассистент Генерального директора по аналитике и отчетности"
    result = await HhHybridVacancyRelevanceClassifier().classify(
        query=title, vacancies=[vacancy(title, 1)]
    )

    assert result[0].relevant is True
    assert result[0].method == "script"


@pytest.mark.asyncio
async def test_confirmed_frontend_title_remains_candidate_for_explicit_frontend_query() -> None:
    title = "Frontend-разработчик (AI Agent / SDLC Automation)"
    analyzer = FixedBatchAnalyzer()
    result = await HhHybridVacancyRelevanceClassifier(analyzer).classify(
        query="AI frontend разработчик", vacancies=[vacancy(title, 1)]
    )

    assert result[0].relevant is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "title",
    [
        "Продавец-кассир",
        "smm-специалист1",
        "SMM-менеджер123",
        "СММ специалист",
        "Бухгалтер первичного учета",
        "Агент по недвижимости",
        "Менеджер назначения встреч (телемаркетолог)",
        "Кредитный специалист",
        "Менеджер в отделение банка",
        "Консультант в отделение банка",
        "Руководитель сети отделений банка",
        "Менеджер по продажам B2B",
        "Regional Sales Manager",
        "Customer Support Specialist",
        "Customer Care Agent",
        "VIP Support Manager",
        "Супервайзер службы поддержки клиентов",
        "Оператор контакт-центра",
    ],
)
async def test_ai_developer_unrelated_title_skips_description_and_llm(title: str) -> None:
    analyzer = FixedBatchAnalyzer()
    title_analyzer = TitleAnalyzerSpy()
    loaded: list[str] = []

    async def load_description(item: HhVacancy) -> str:
        loaded.append(item.title)
        return "Описание"

    result = await HhHybridVacancyRelevanceClassifier(
        analyzer, title_analyzer=title_analyzer, description_loader=load_description
    ).classify(query="AI разработчик", vacancies=[vacancy(title, 1)])

    assert result[0].relevant is False
    assert result[0].method == "script"
    assert result[0].reason
    assert loaded == []
    assert analyzer.calls == []
    assert title_analyzer.calls == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "title"),
    [
        ("AI разработчик", "SMM-специалист1 по AI-автоматизации"),
        ("AI разработчик", "SMM-специалист1 / Python-разработчик"),
        ("AI разработчик", "SMM-специалист1 по разметке данных"),
        ("Python разработчик", "smm-специалист1"),
        ("AI разработчик", "Кредитный специалист по AI-автоматизации"),
        ("AI разработчик", "Бухгалтер по автоматизации"),
        ("AI разработчик", "Разработчик систем для кассиров"),
        ("AI разработчик", "Инженер по автоматизации банковских отделений"),
        ("AI разработчик", "Специалист по разметке данных для банка"),
        ("AI разработчик", "Руководитель процесса выдачи кредитных продуктов"),
        ("AI разработчик", "Менеджер AI-продукта"),
        ("AI разработчик", "Менеджер по продажам AI-продукта"),
        ("AI разработчик", "Менеджер поддержки клиентов (TenderGPT)"),
        ("AI разработчик", "Менеджер по продажам нейросетей"),
        ("AI разработчик", "Customer Support Automation Engineer"),
        ("AI разработчик", "Technical Support Manager"),
        ("AI разработчик", "Разработчик сервиса поддержки клиентов"),
        ("Python разработчик", "Продавец-кассир"),
        ("Python разработчик", "Customer Support Specialist"),
    ],
)
async def test_unrelated_title_rule_keeps_ambiguous_and_non_ai_queries(
    query: str, title: str
) -> None:
    analyzer = FixedBatchAnalyzer()
    loaded: list[str] = []

    async def load_description(item: HhVacancy) -> str:
        loaded.append(item.title)
        return "Описание"

    result = await HhHybridVacancyRelevanceClassifier(
        analyzer, description_loader=load_description
    ).classify(query=query, vacancies=[vacancy(title, 1)])

    assert loaded == [title]
    assert analyzer.calls == [(query, [title], ["Описание"])]
    assert result[0].method == "llm"
