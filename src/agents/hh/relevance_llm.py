from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_ai import Agent, ModelSettings, NativeOutput

from src.agents.hh.models import HhVacancy
from src.agents.llm import build_openrouter_model
from src.config import Settings


class HhVacancyLlmDecision(BaseModel):
    """Одно решение LLM для вакансии с загруженным описанием."""

    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0)
    relevant: bool
    reason: str = Field(min_length=1)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        return " ".join(value.split())


class HhVacancyLlmBatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decisions: list[HhVacancyLlmDecision] = Field(default_factory=list)


HhVacancyTitleDecisionStatus = Literal["relevant", "irrelevant", "uncertain"]


class HhVacancyTitleLlmDecision(BaseModel):
    """Решение LLM только по названию вакансии."""

    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0)
    status: HhVacancyTitleDecisionStatus
    reason: str = Field(min_length=1)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        return " ".join(value.split())


class HhVacancyTitleLlmBatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decisions: list[HhVacancyTitleLlmDecision] = Field(default_factory=list)


# Короткие имена оставлены как совместимые варианты для внешних интеграций.
HhVacancyTitleDecision = HhVacancyTitleLlmDecision
HhVacancyTitleBatchResult = HhVacancyTitleLlmBatchResult


class HhVacancyBatchAnalyzer(Protocol):
    async def analyze(
        self,
        *,
        query: str,
        vacancies: Sequence[HhVacancy],
    ) -> HhVacancyLlmBatchResult: ...


class HhVacancyTitleBatchAnalyzer(Protocol):
    async def analyze(
        self,
        *,
        query: str,
        vacancies: Sequence[HhVacancy],
    ) -> HhVacancyTitleLlmBatchResult: ...


RELEVANCE_INSTRUCTIONS = """
Ты фильтруешь вакансии по исходному запросу пользователя, названию вакансии
и очищенному тексту вакансии.
Для каждой вакансии верни одно решение в поле decisions.
Индекс должен точно совпадать с индексом в текущем списке, начиная с нуля.
Не используй компанию, зарплату, локацию или URL как отдельные поля: их нет в задаче.
Считай вакансию релевантной, если название и текст соответствуют смыслу исходного запроса.
Для AI/ML/LLM/RAG/автоматизации учитывай смежные роли, если AI или автоматизация существенны.
Релевантны бизнес-аналитика с AI-автоматизациями и прототипами, маркетинг технического
AI-продукта и Python/backend-интеграции; не требуй слова «инженер» при технических обязанностях.
Разметка и подготовка данных для обучения моделей, аналитика и технические AI-роли тоже релевантны.
Производство текстов, изображений и видео с помощью AI не является разработкой AI-системы:
продюсеров и создателей такого контента считай нерелевантными.
Для специализированных должностей (PHP, Java, Android и подобных) проверяй основные задачи:
релевантна разработка AI-систем, агентов или их интеграций, но одного применения AI-инструментов
для написания обычного кода недостаточно. Общую должность разработчика без узкой специализации
считай релевантной, если постоянная работа с AI-инструментами обязательна и составляет
существенную часть процесса разработки, даже если продукт сам не является AI-системой.
Общий маркетинг, продажи, ассистентские и административные роли со случайным AI считай
нерелевантными.
Для обычных запросов сохраняй строгую проверку роли и технологии.
Если есть явный конфликт роли или технологии, считай вакансию нерелевантной.
Пиши короткую причину по-русски и не добавляй свободный текст вне структурированного ответа.
""".strip()

TITLE_RELEVANCE_INSTRUCTIONS = """
Ты оцениваешь вакансии только по исходному запросу пользователя и названию вакансии.
Описания, компании, зарплаты, локации и URL в этой задаче нет и использовать их нельзя.
Для каждой вакансии верни одно решение в поле decisions, индекс начиная с нуля.
status может быть только relevant, irrelevant или uncertain.

Сначала выдели из запроса искомую роль, технологию и предмет работы. Не подменяй
узкий запрос широкой темой: «AI-разработчик» не означает любую работу с AI.
Не додумывай обязанности по компании, модному слову или смежной профессии.

relevant — только когда само название явно подтверждает основные требования запроса.
Допускай общепринятые синонимы названий ролей и технологий, но не предполагаемые
навыки или задачи. Одного слова AI/ML/LLM/RAG/автоматизация недостаточно, если
запрошена конкретная роль. Упоминание AI-инструментов само по себе не означает
разработку AI-систем. Название «Специалист по AI» без уточнения задач для запроса
«AI-разработчик» считай uncertain, а не relevant.

irrelevant — когда название явно указывает на другую основную профессию или
несовместимую технологию. Для запроса на разработку AI-систем создание контента
с помощью AI, продажи, административная работа и маркетинг, включая маркетинг
AI-продукта, нерелевантны. Если пользователь ищет именно эти профессии, оценивай
их по его запросу, а не по этому примеру.

uncertain — когда название похоже на запрос, но не подтверждает важное требование
или допускает несколько трактовок. Отправляй на проверку описания общие технические
названия, смежные роли и специализированные PHP, Java, Android и другие должности,
если из названия нельзя понять, связаны ли их основные задачи с запрошенной работой.
Не превращай отсутствие нужного слова в названии в уверенное irrelevant, если
описание может подтвердить соответствие.

Примеры: для «AI-разработчик» «Разработчик LLM-агентов» — relevant,
«Специалист по AI» и «Программист Python» — uncertain,
«Маркетолог AI-продукта» и «Создатель AI-контента» — irrelevant.
Для «Python-разработчик» «Python Developer» — relevant,
«Backend Developer» — uncertain, «Java Developer» — irrelevant.
Пиши короткую причину по-русски и не добавляй свободный текст вне структурированного ответа.
""".strip()


class LlmHhVacancyBatchAnalyzer:
    def __init__(self, settings: Settings) -> None:
        self._agent = Agent[None, HhVacancyLlmBatchResult](
            build_openrouter_model(settings),
            output_type=NativeOutput(
                HhVacancyLlmBatchResult,
                name="hh_vacancy_relevance_batch",
                strict=True,
            ),
            instructions=RELEVANCE_INSTRUCTIONS,
            model_settings=ModelSettings(
                temperature=0,
                max_tokens=settings.agent_max_output_tokens,
            ),
        )
        self._timeout_seconds = settings.agent_request_timeout_seconds

    async def analyze(
        self,
        *,
        query: str,
        vacancies: Sequence[HhVacancy],
    ) -> HhVacancyLlmBatchResult:
        result = await asyncio.wait_for(
            self._agent.run(build_relevance_prompt(query=query, vacancies=vacancies)),
            timeout=self._timeout_seconds,
        )
        output = result.output
        if isinstance(output, HhVacancyLlmBatchResult):
            return output
        return HhVacancyLlmBatchResult.model_validate(output)


class LlmHhVacancyTitleBatchAnalyzer:
    def __init__(self, settings: Settings) -> None:
        self._agent = Agent[None, HhVacancyTitleLlmBatchResult](
            build_openrouter_model(settings),
            output_type=NativeOutput(
                HhVacancyTitleLlmBatchResult,
                name="hh_vacancy_title_relevance_batch",
                strict=True,
            ),
            instructions=TITLE_RELEVANCE_INSTRUCTIONS,
            model_settings=ModelSettings(
                temperature=0,
                max_tokens=settings.agent_max_output_tokens,
            ),
        )
        self._timeout_seconds = settings.agent_request_timeout_seconds

    async def analyze(
        self,
        *,
        query: str,
        vacancies: Sequence[HhVacancy],
    ) -> HhVacancyTitleLlmBatchResult:
        result = await asyncio.wait_for(
            self._agent.run(build_title_relevance_prompt(query=query, vacancies=vacancies)),
            timeout=self._timeout_seconds,
        )
        output = result.output
        if isinstance(output, HhVacancyTitleLlmBatchResult):
            return output
        return HhVacancyTitleLlmBatchResult.model_validate(output)


def build_relevance_prompt(*, query: str, vacancies: Sequence[HhVacancy]) -> str:
    records = "\n\n".join(
        "\n".join(
            (
                f"[{index}]",
                f"Название: {vacancy.title}",
                f"Описание: {vacancy.description or 'не загружено'}",
            )
        )
        for index, vacancy in enumerate(vacancies)
    )
    return (
        f"Исходный запрос пользователя:\n{query.strip()}"
        f"\n\nВакансии (индекс, название и очищенное описание):\n{records}"
    )


def build_title_relevance_prompt(*, query: str, vacancies: Sequence[HhVacancy]) -> str:
    records = "\n\n".join(
        f"[{index}]\nНазвание: {vacancy.title}" for index, vacancy in enumerate(vacancies)
    )
    return (
        f"Исходный запрос пользователя:\n{query.strip()}"
        f"\n\nВакансии (индекс и название):\n{records}"
    )


def build_hh_vacancy_batch_analyzer(settings: Settings) -> HhVacancyBatchAnalyzer:
    return LlmHhVacancyBatchAnalyzer(settings)


def build_hh_vacancy_title_batch_analyzer(settings: Settings) -> HhVacancyTitleBatchAnalyzer:
    return LlmHhVacancyTitleBatchAnalyzer(settings)
