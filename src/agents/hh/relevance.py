from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_ai import UnexpectedModelBehavior

from src.agents.hh.models import HhVacancy
from src.agents.hh.relevance_llm import (
    HhVacancyBatchAnalyzer,
    HhVacancyLlmBatchResult,
    HhVacancyLlmDecision,  # noqa: F401
    HhVacancyTitleBatchAnalyzer,
    HhVacancyTitleLlmBatchResult,
    HhVacancyTitleLlmDecision,  # noqa: F401
    LlmHhVacancyBatchAnalyzer,  # noqa: F401
    build_hh_vacancy_batch_analyzer,  # noqa: F401
    build_hh_vacancy_title_batch_analyzer,  # noqa: F401
    build_relevance_prompt,  # noqa: F401
    build_title_relevance_prompt,  # noqa: F401
)
from src.agents.hh.relevance_mapping import _map_batch_decisions, _map_indexed_decisions
from src.agents.hh.relevance_negative_titles import is_confirmed_negative_ai_developer_title
from src.agents.hh.relevance_rules import (
    ROLE_MATCHES,
    has_incompatible_role,
    unrelated_ai_developer_title,
)
from src.agents.hh.vacancy_text import HhVacancyInspectionStopped

DecisionMethod = Literal["script", "llm", "fallback"]

_TOKEN_RE = re.compile(r"[\w+#.]+", re.UNICODE)
_TEXT_RE = re.compile(r"[^\w+#.]+", re.UNICODE)
_DEFAULT_BATCH_SIZE = 5
_DEFAULT_TITLE_BATCH_SIZE = 10

_TECHNOLOGY_ALIASES: dict[str, tuple[str, ...]] = {
    "python": ("python", "python3", "пайтон"),
    "javascript": ("javascript", "js", "ecmascript", "джаваскрипт"),
    "typescript": ("typescript", "ts", "тайпскрипт"),
    "java": ("java", "джава"),
    "cpp": ("c++", "cpp", "с++", "си плюс плюс"),
    "csharp": ("c#", "c sharp", "csharp", "с#", "сишарп"),
    "golang": ("golang", "go"),
    "php": ("php",),
    "ruby": ("ruby",),
    "kotlin": ("kotlin",),
    "swift": ("swift",),
    "1c": ("1c", "1с", "1 с"),
    "sql": ("sql",),
    "react": ("react", "react.js", "реакт"),
    "angular": ("angular",),
    "nodejs": ("node.js", "nodejs", "node js"),
    "django": ("django",),
    "fastapi": ("fastapi",),
    "ai": ("ai", "ии", "искусственный интеллект"),
    "ml": ("ml", "machine learning", "машинное обучение"),
    "llm": ("llm", "large language model", "большие языковые модели"),
    "rag": ("rag",),
}

_ROLE_ALIASES: dict[str, tuple[str, ...]] = {
    "developer": (
        "developer",
        "software engineer",
        "software developer",
        "engineer",
        "разработчик",
        "программист",
        "инженер-программист",
        "инженер разработчик",
        "инженер-разработчик",
    ),
    "backend": ("backend", "back end", "бэкенд", "бекенд", "серверная разработка"),
    "frontend": ("frontend", "front end", "фронтенд", "клиентская разработка"),
    "fullstack": ("fullstack", "full stack", "фулстек"),
    "mobile": ("mobile developer", "мобильный разработчик", "ios developer", "android developer"),
    "data_engineer": ("data engineer", "инженер данных"),
    "analyst": ("analyst", "аналитик", "data analyst", "аналитик данных"),
    "data_scientist": ("data scientist", "дата саентист", "специалист по data science"),
    "qa": ("qa", "qa automation", "тестировщик", "tester", "инженер по тестированию"),
    "devops": ("devops", "dev ops", "девопс"),
    "sre": ("sre", "site reliability", "инженер надежности"),
    "dba": ("dba", "database administrator", "администратор баз данных"),
    "sysadmin": ("sysadmin", "system administrator", "системный администратор"),
    "security": ("security engineer", "инженер по безопасности", "кибербезопасность"),
    "manager": ("manager", "менеджер", "руководитель", "product manager", "project manager"),
    "sales": ("sales", "sales manager", "продажи", "менеджер по продажам"),
    "hr": ("hr", "human resources", "рекрутер", "подбор персонала"),
    "marketing": ("marketing", "маркетинг", "маркетолог"),
    "designer": ("designer", "дизайнер"),
    "teacher": ("teacher", "преподаватель", "учитель", "тренер"),
}


_IGNORED_QUERY_WORDS = {
    "a",
    "and",
    "для",
    "в",
    "и",
    "ищу",
    "на",
    "по",
    "с",
    "senior",
    "middle",
    "junior",
    "lead",
    "стажер",
    "стажёр",
    "старший",
    "младший",
}


class HhVacancyRelevanceDecision(BaseModel):
    """Решение гибридного фильтра без привязки к самой вакансии."""

    model_config = ConfigDict(extra="forbid")

    relevant: bool
    reason: str = Field(min_length=1)
    method: DecisionMethod

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        return " ".join(value.split())


class HhVacancyRelevance(HhVacancyRelevanceDecision):
    """Вакансия с решением гибридного фильтра."""

    vacancy: HhVacancy


@dataclass(frozen=True)
class HhClassificationResult:
    decisions: list[HhVacancyRelevance]
    unread_count: int = 0
    stop_reason: str | None = None


HhVacancyDescriptionLoaderCallback = Callable[[HhVacancy], Awaitable[HhVacancy | str]]


class HhHybridVacancyRelevanceClassifier:
    """Сначала применяет правила, затем название и при необходимости описание."""

    def __init__(
        self,
        llm_analyzer: HhVacancyBatchAnalyzer | None = None,
        *,
        title_analyzer: HhVacancyTitleBatchAnalyzer | None = None,
        description_analyzer: HhVacancyBatchAnalyzer | None = None,
        batch_size: int = _DEFAULT_BATCH_SIZE,
        title_batch_size: int = _DEFAULT_TITLE_BATCH_SIZE,
        title_llm_max_concurrency: int = 3,
        description_batch_size: int | None = None,
        description_loader: HhVacancyDescriptionLoaderCallback | None = None,
    ) -> None:
        if llm_analyzer is not None and description_analyzer is not None:
            raise ValueError("укажите только один анализатор описаний")
        self._description_analyzer = description_analyzer or llm_analyzer
        self._title_analyzer = title_analyzer
        self._batch_size = batch_size if description_batch_size is None else description_batch_size
        if self._batch_size < 1 or title_batch_size < 1 or title_llm_max_concurrency < 1:
            raise ValueError("размер пачки должен быть положительным")
        self._title_batch_size = title_batch_size
        self._title_llm_max_concurrency = title_llm_max_concurrency
        self._description_loader = description_loader

    async def classify(
        self,
        *,
        query: str,
        vacancies: Sequence[HhVacancy],
    ) -> list[HhVacancyRelevance]:
        return (await self.classify_detailed(query=query, vacancies=vacancies)).decisions

    async def classify_detailed(
        self,
        *,
        query: str,
        vacancies: Sequence[HhVacancy],
    ) -> HhClassificationResult:
        decisions: list[HhVacancyRelevance | None] = [None] * len(vacancies)
        pending_indexes: list[int] = []
        for index, vacancy in enumerate(vacancies):
            scripted = _script_decision(query=query, title=vacancy.title)
            if scripted is None:
                pending_indexes.append(index)
            else:
                decisions[index] = HhVacancyRelevance(vacancy=vacancy, **scripted)
        if self._title_analyzer is None:
            description_indexes = pending_indexes
        else:
            description_indexes = await self._classify_titles(
                query=query,
                pending_indexes=pending_indexes,
                vacancies=vacancies,
                decisions=decisions,
            )
        stop_reason = await self._classify_descriptions(
            query=query,
            indexes=description_indexes,
            vacancies=vacancies,
            decisions=decisions,
        )
        complete = [decision for decision in decisions if decision is not None]
        return HhClassificationResult(complete, len(vacancies) - len(complete), stop_reason)

    async def _classify_titles(
        self,
        *,
        query: str,
        pending_indexes: Sequence[int],
        vacancies: Sequence[HhVacancy],
        decisions: list[HhVacancyRelevance | None],
    ) -> list[int]:
        pending_batches = [
            list(pending_indexes[offset : offset + self._title_batch_size])
            for offset in range(0, len(pending_indexes), self._title_batch_size)
        ][::-1]
        semaphore = asyncio.Semaphore(self._title_llm_max_concurrency)

        async def classify_batch(current_indexes: list[int]) -> list[int]:
            current_vacancies = [vacancies[index] for index in current_indexes]
            try:
                async with semaphore:
                    raw_result = await self._title_analyzer.analyze(
                        query=query, vacancies=current_vacancies
                    )
                result = HhVacancyTitleLlmBatchResult.model_validate(raw_result)
                mapped = _map_indexed_decisions(
                    result.decisions, len(current_vacancies), context=" по названиям"
                )
            except (TimeoutError, UnexpectedModelBehavior):
                if len(current_indexes) > 1:
                    middle = len(current_indexes) // 2
                    groups = await asyncio.gather(
                        classify_batch(current_indexes[:middle]),
                        classify_batch(current_indexes[middle:]),
                    )
                    return [index for group in groups for index in group]
                else:
                    return current_indexes
            except Exception:  # noqa: BLE001
                return current_indexes
            else:
                description_indexes: list[int] = []
                for local_index, title_decision in mapped.items():
                    global_index = current_indexes[local_index]
                    if title_decision.status == "uncertain":
                        description_indexes.append(global_index)
                        continue
                    decisions[global_index] = HhVacancyRelevance(
                        vacancy=vacancies[global_index],
                        relevant=title_decision.status == "relevant",
                        reason=title_decision.reason,
                        method="llm",
                    )
                return description_indexes

        groups = await asyncio.gather(*(classify_batch(batch) for batch in pending_batches))
        return sorted(index for group in groups for index in group)

    async def _classify_descriptions(
        self,
        *,
        query: str,
        indexes: Sequence[int],
        vacancies: Sequence[HhVacancy],
        decisions: list[HhVacancyRelevance | None],
    ) -> str | None:
        stop_reason: str | None = None
        for offset in range(0, len(indexes), self._batch_size):
            batch_indexes = list(indexes[offset : offset + self._batch_size])

            def fallback(fallback_indexes: Sequence[int], reason: str) -> None:
                self._set_fallback(decisions, fallback_indexes, vacancies, reason)

            if self._description_analyzer is None:
                fallback(batch_indexes, "LLM-анализатор не настроен")
                continue
            loaded_indexes: list[int] = []
            batch: list[HhVacancy] = []
            for global_index in batch_indexes:
                try:
                    loaded_vacancy = await self._load_description(vacancies[global_index])
                except HhVacancyInspectionStopped as exc:
                    stop_reason = str(exc)
                    break
                except Exception as exc:  # noqa: BLE001
                    detail = str(exc).strip() or type(exc).__name__
                    fallback([global_index], f"Не удалось загрузить описание вакансии: {detail}")
                else:
                    loaded_indexes.append(global_index)
                    batch.append(loaded_vacancy)
            pending_batches = [(batch, loaded_indexes)] if batch else []
            while pending_batches:
                current_batch, current_indexes = pending_batches.pop()
                try:
                    raw_result = await self._description_analyzer.analyze(
                        query=query, vacancies=current_batch
                    )
                    result = HhVacancyLlmBatchResult.model_validate(raw_result)
                    mapped = _map_batch_decisions(result.decisions, len(current_batch))
                except (TimeoutError, UnexpectedModelBehavior) as exc:
                    if len(current_batch) > 1:
                        middle = len(current_batch) // 2
                        pending_batches.extend(
                            (
                                (current_batch[middle:], current_indexes[middle:]),
                                (current_batch[:middle], current_indexes[:middle]),
                            )
                        )
                    else:
                        fallback(current_indexes, f"LLM-анализ не выполнен: {type(exc).__name__}")
                except Exception as exc:  # noqa: BLE001
                    fallback(current_indexes, f"LLM-анализ не выполнен: {type(exc).__name__}")
                else:
                    for local_index, llm_decision in mapped.items():
                        global_index = current_indexes[local_index]
                        decisions[global_index] = HhVacancyRelevance(
                            vacancy=current_batch[local_index],
                            relevant=llm_decision.relevant,
                            reason=llm_decision.reason,
                            method="llm",
                        )
            if stop_reason is not None:
                break
        return stop_reason

    async def _load_description(self, vacancy: HhVacancy) -> HhVacancy:
        if self._description_loader is None:
            return vacancy
        loaded = await self._description_loader(vacancy)
        if isinstance(loaded, HhVacancy):
            loaded_vacancy = loaded
        elif isinstance(loaded, str):
            loaded_vacancy = vacancy.model_copy(update={"description": loaded})
        else:
            raise TypeError("загрузчик описания вернул неподдерживаемый тип")
        if not loaded_vacancy.description:
            raise ValueError("загрузчик описания вернул пустое описание")
        return loaded_vacancy

    @staticmethod
    def _set_fallback(
        decisions: list[HhVacancyRelevance | None],
        indexes: Sequence[int],
        vacancies: Sequence[HhVacancy],
        reason: str,
    ) -> None:
        for index in indexes:
            decisions[index] = HhVacancyRelevance(
                vacancy=vacancies[index],
                relevant=False,
                reason=reason,
                method="fallback",
            )


HybridHhVacancyRelevanceClassifier = HhHybridVacancyRelevanceClassifier
HhVacancyRelevanceClassifier = HhHybridVacancyRelevanceClassifier
HhClassifiedVacancy = HhVacancyRelevance


def _script_decision(*, query: str, title: str) -> dict[str, object] | None:
    query_profile = _build_profile(query)
    title_profile = _build_profile(title)
    ai_context = _is_ai_context_query(query)

    if (
        ai_context
        and "frontend" in title_profile.roles
        and not title_profile.roles.intersection({"backend", "fullstack"})
        and "frontend" not in query_profile.roles
    ):
        return {
            "relevant": False,
            "reason": "Основная должность — frontend-разработчик вне запроса на AI-фронтенд.",
            "method": "script",
        }

    if query_profile.roles == {"developer"} and ai_context:
        if is_confirmed_negative_ai_developer_title(title):
            return {
                "relevant": False,
                "reason": "Название отмечено как нерелевантное для AI-разработчика.",
                "method": "script",
            }

    if ai_context and "developer" in query_profile.roles:
        unrelated_role = unrelated_ai_developer_title(
            normalized_title=_normalize_text(title),
            has_ai_context=_is_ai_context_query(title),
            technologies=title_profile.technologies,
            roles=title_profile.roles,
        )
        if unrelated_role is not None:
            return {
                "relevant": False,
                "reason": f"В названии указана должность {unrelated_role} вне разработки AI.",
                "method": "script",
            }

    if not ai_context and has_incompatible_role(query_profile.roles, title_profile.roles):
        return {
            "relevant": False,
            "reason": "В названии указана несовместимая роль.",
            "method": "script",
        }
    if not ai_context and query_profile.technologies and title_profile.technologies:
        if not query_profile.technologies.intersection(title_profile.technologies):
            return {
                "relevant": False,
                "reason": "В названии указана другая технология.",
                "method": "script",
            }

    if ai_context and not title_profile.roles.intersection(ROLE_MATCHES):
        return None

    missing_technologies = query_profile.technologies - title_profile.technologies
    missing_roles = {
        role
        for role in query_profile.roles
        if not title_profile.roles.intersection(ROLE_MATCHES.get(role, {role}))
    }
    missing_terms = query_profile.terms - title_profile.terms
    if not missing_technologies and not missing_roles and not missing_terms:
        return {
            "relevant": True,
            "reason": "Все значимые части запроса найдены в названии.",
            "method": "script",
        }
    return None


class _Profile(NamedTuple):
    technologies: set[str]
    roles: set[str]
    terms: set[str]


def _build_profile(value: str) -> _Profile:
    normalized = _normalize_text(value)
    technologies, technology_words = _find_aliases(normalized, _TECHNOLOGY_ALIASES)
    roles, role_words = _find_aliases(normalized, _ROLE_ALIASES)
    covered_words = technology_words | role_words
    terms = {
        token
        for token in _TOKEN_RE.findall(normalized)
        if token not in covered_words and token not in _IGNORED_QUERY_WORDS and len(token) > 1
    }
    return _Profile(technologies=technologies, roles=roles, terms=terms)


def _find_aliases(
    normalized: str,
    aliases_by_concept: dict[str, tuple[str, ...]],
) -> tuple[set[str], set[str]]:
    concepts: set[str] = set()
    covered_words: set[str] = set()
    for concept, aliases in aliases_by_concept.items():
        for alias in sorted(aliases, key=len, reverse=True):
            alias_normalized = _normalize_text(alias)
            if _contains_alias(normalized, alias_normalized):
                concepts.add(concept)
                covered_words.update(_TOKEN_RE.findall(alias_normalized))
                break
    return concepts, covered_words


def _contains_alias(text: str, alias: str) -> bool:
    pattern = re.escape(alias).replace(r"\ ", r"\s+")
    return re.search(rf"(?<![\w]){pattern}(?![\w])", text, re.UNICODE) is not None


def _normalize_text(value: str) -> str:
    normalized = value.casefold().replace("ё", "е")
    return _TEXT_RE.sub(" ", normalized).strip()


def _is_ai_context_query(value: str) -> bool:
    normalized = _normalize_text(value)
    technologies, _ = _find_aliases(normalized, _TECHNOLOGY_ALIASES)
    return (
        bool(technologies.intersection({"ai", "ml", "llm", "rag"}))
        or re.search(r"(?<![\w])(?:automat|автоматиз)\w*(?![\w])", normalized) is not None
    )
