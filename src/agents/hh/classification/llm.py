from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_ai import Agent, ModelSettings, NativeOutput

from src.agents.hh.shared.public import HhVacancy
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
Сначала определи, какую работу ищет пользователь. Название и обязанности должны
подтверждать соответствие исходному запросу.
Для запроса «AI разработчик» и равнозначных запросов ищи подходящую работу для
AI-разработчика, даже если работодатель не создаёт AI-систему.
Считай релевантной backend-разработку на любом языке, разработку на Python и
fullstack-разработку, когда разработка ПО входит в основные обязанности.
Не требуй AI в продукте или задачах этих разработчиков. Применение AI только
как помощника при написании кода не отменяет релевантность разработки.
Также релевантны создание и внедрение автоматизации рабочих процессов через
AI-инструменты, скрипты, API или правила. Автоматизация может работать и без AI.
Внедрение AI в рабочие процессы и их автоматизация с помощью AI-инструментов —
самостоятельные подходящие обязанности. Для них не требуй написания кода,
создания AI-системы или сложной технической интеграции. Если они прямо указаны
среди обязанностей, вакансия релевантна, даже когда она также включает создание
контента и помощь руководителю. Эпизодическое использование AI для черновиков
в обычной ассистентской работе без внедрения и автоматизации нерелевантно.
Для ассистента и системного администратора проверяй реальные обязанности:
название само по себе не доказывает отсутствие AI-автоматизации.
QA и разработку на 1С не считай подходящими лишь из-за упоминания AI или
использования AI-инструментов при обычной работе.
Разработка AI-систем, агентов и интеграций, а также технические AI/ML-роли
тоже релевантны. Чистое создание текстов, изображений или видео с помощью AI
без внедрения и автоматизации процессов считай нерелевантным. Продажи AI-продукта
и общий маркетинг без подходящих обязанностей тоже нерелевантны.
Для остальных запросов проверяй именно указанную пользователем роль и технологию.
При явном конфликте роли или технологии считай вакансию нерелевантной.
Пиши короткую причину по-русски и не добавляй свободный текст вне структурированного ответа.
""".strip()

TITLE_RELEVANCE_INSTRUCTIONS = """
Ты оцениваешь вакансии только по исходному запросу пользователя и названию вакансии.
Для каждой вакансии верни одно решение в поле decisions, индекс начиная с нуля.
status может быть только relevant, irrelevant или uncertain.
Для каждого решения напиши короткую причину по-русски.

Сначала выдели из запроса искомую роль, технологию и предмет работы.
Оценивай вакансию относительно исходного запроса. Для запросов на разработку AI
учитывай разные инженерные роли, связанные с созданием AI-систем. Не требуй
буквального совпадения названия должности или конкретного языка программирования,
если пользователь этого не потребовал. Не додумывай обязанности, которых нет
в названии.

relevant — название достаточно ясно подтверждает основные требования запроса.
Допускай общепринятые синонимы ролей и технологий. Для запросов на разработку AI
подходят инженерные роли, связанные с AI-моделями, AI-агентами, компьютерным
зрением и другими AI-системами. Упоминание одного лишь слова AI без понятной
инженерной роли не делает вакансию relevant.

irrelevant — название явно указывает на другую основную профессию или работу,
не соответствующую запросу. Упоминание AI-продукта или AI-инструментов в названии
другой профессии не делает её вакансией AI-разработчика. Не выводи несовместимость
из предполагаемых типичных обязанностей: для отказа нужны признаки в самом названии.

uncertain — название не подтверждает важное требование запроса, но допускает
подходящие задачи или несколько трактовок. Отправляй на проверку описания общие
технические названия, смежные роли и специализированные должности, если из
названия нельзя понять, связаны ли их основные задачи с запрошенной работой.
Для продуктовых ролей с AI и ростом продукта используй uncertain, если по названию
неясно, включает ли работа создание AI-решений или только управление и продвижение.
Работа с техническими данными, включая геоданные и картографию, может включать
создание моделей и систем обработки. Если название не раскрывает конкретных задач,
выбирай uncertain даже при слове «операционный». Если название прямо указывает на
ручной ввод данных, отчётность или другую несовместимую работу, выбирай irrelevant.
Не считай вакансию irrelevant только из-за отсутствия нужного слова в названии.
Ассистента и системного администратора отправляй на описание: в их обязанностях
может быть внедрение AI и автоматизации. QA и разработку на 1С не помечай relevant
лишь из-за слова AI или использования AI при выполнении обычных задач.

Примеры:

relevant:
AI-инженер
Python (AI-native) разработчик
Разработчик AI-агентов PRO
AI-инженер мультиагентных систем
AI Agent Engineer в GyroMind
Back-end разработчик с акцентом на разработку в области ИИ
Senior / Principal Golang developer (AI Agents, MCP)
Tech Lead/Senior Computer Vision Engineer (офис)
ML-инженер (Python · PyTorch · fine-tuning )
Java Developer — AI Agent/Gen AI
Fullstack AI Engineer
AI-разработчик / Full-stack разработчик (работа в офисе)
Senior AI-engineer (AI-Агенты, Agent RecSys)
AI Engineer / LLM Engineer
Senior Backend-разработчик (Node.js / TypeScript, интеграции и AI-агенты)
ML Tech Lead (Applied AI & Research)
Team Lead LLM engineer GenAI (Enterprise harness)
ML Engineer (GigaChat TTS)

uncertain:
ML-инженер
Python Backend Developer
Python Backend Engineer Senior
Senior Full Stack Developer
Программист/разработчик C++, ЦОС
Data Scientist Middle/Senior Scoring
MLOps
Lead AI Enablement Engineer (AI-First DevEx / Agentic Workflows)
Специалист по ИИ и автоматизации бизнес-процессов
Технический помощник руководителя / AI-инженер
Rust developer
Golang-ра зработчик
Data Engineer в AI-команду

irrelevant:
Менеджер по продажам IT B2B (AI продукт)
Product Marketing Manager (B2B SaaS) — Казахстан + Россия
Growth-маркетолог (B2B SaaS, ИИ-автоматизация)
Junior Software Development Engineer in Test (Quality & AI focus)
AQA-инженер ГигаЧат Бизнес
Руководитель технической поддержки L3
Наставник в онлайн-школу программирования Хекслет
Chief Data Officer (CDO) в сервис путешествий
Бренд-амбассадор / Ведущая Reels и видеообзоров / Контент-креатор (Auto, Travel, AI)
Руководитель отдела маркетинга (контекст, SEO, лидогенерация, AI)
QA Engineer (Mobile & Web)
IT Руководитель проектов Мобильной Разработки
3D-художник по персонажам
SMM-менеджер / AI студия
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


def build_enabled_hh_vacancy_analyzers(
    settings: Settings,
) -> tuple[HhVacancyBatchAnalyzer | None, HhVacancyTitleBatchAnalyzer | None]:
    description_analyzer = (
        build_hh_vacancy_batch_analyzer(settings)
        if settings.hh_description_llm_classification_enabled
        else None
    )
    title_analyzer = (
        build_hh_vacancy_title_batch_analyzer(settings)
        if settings.hh_title_llm_classification_enabled
        else None
    )
    return description_analyzer, title_analyzer
