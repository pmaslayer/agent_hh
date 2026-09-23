from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable, Sequence
from typing import Literal, NamedTuple, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_ai import Agent, ModelSettings, UnexpectedModelBehavior

from src.agents.hh.models import HhVacancy
from src.agents.llm import build_openrouter_model
from src.config import Settings

DecisionMethod = Literal["script", "llm", "fallback"]

_TOKEN_RE = re.compile(r"[\w+#.]+", re.UNICODE)
_TEXT_RE = re.compile(r"[^\w+#.]+", re.UNICODE)
_DEFAULT_BATCH_SIZE = 5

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

_ROLE_COMPATIBILITY: dict[str, set[str]] = {
    "developer": {
        "developer",
        "backend",
        "frontend",
        "fullstack",
        "mobile",
        "data_engineer",
        "data_scientist",
    },
    "backend": {"developer", "backend", "fullstack", "data_engineer"},
    "frontend": {"developer", "frontend", "fullstack"},
    "fullstack": {"developer", "backend", "frontend", "fullstack"},
    "mobile": {"developer", "mobile"},
    "data_engineer": {"developer", "backend", "data_engineer"},
    "analyst": {"analyst", "data_scientist"},
    "data_scientist": {"developer", "data_scientist", "analyst"},
}

_ROLE_MATCHES: dict[str, set[str]] = {
    "developer": {
        "developer",
        "backend",
        "frontend",
        "fullstack",
        "mobile",
        "data_engineer",
        "data_scientist",
    },
    "backend": {"backend", "fullstack"},
    "frontend": {"frontend", "fullstack"},
    "fullstack": {"fullstack"},
    "mobile": {"mobile"},
    "data_engineer": {"data_engineer"},
    "analyst": {"analyst", "data_scientist"},
    "data_scientist": {"data_scientist"},
}

_SR = "qa devops sre dba sysadmin security manager sales hr marketing designer teacher"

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


class HhVacancyLlmDecision(BaseModel):
    """Одно решение LLM. Индекс относится к текущему пакету и начинается с нуля."""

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


class HhVacancyBatchAnalyzer(Protocol):
    async def analyze(
        self,
        *,
        query: str,
        vacancies: Sequence[HhVacancy],
    ) -> HhVacancyLlmBatchResult: ...


HhVacancyDescriptionLoaderCallback = Callable[[HhVacancy], Awaitable[HhVacancy | str]]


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
Общий маркетинг, продажи, ассистентские и административные роли со случайным AI считай
нерелевантными.
Для обычных запросов сохраняй строгую проверку роли и технологии.
Если есть явный конфликт роли или технологии, считай вакансию нерелевантной.
Пиши короткую причину по-русски и не добавляй свободный текст вне структурированного ответа.
""".strip()


class LlmHhVacancyBatchAnalyzer:
    def __init__(self, settings: Settings) -> None:
        self._agent = Agent[None, HhVacancyLlmBatchResult](
            build_openrouter_model(settings),
            output_type=HhVacancyLlmBatchResult,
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
        prompt = build_relevance_prompt(query=query, vacancies=vacancies)
        result = await asyncio.wait_for(
            self._agent.run(prompt),
            timeout=self._timeout_seconds,
        )
        output = result.output
        if isinstance(output, HhVacancyLlmBatchResult):
            return output
        return HhVacancyLlmBatchResult.model_validate(output)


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


def build_hh_vacancy_batch_analyzer(settings: Settings) -> HhVacancyBatchAnalyzer:
    return LlmHhVacancyBatchAnalyzer(settings)


class HhHybridVacancyRelevanceClassifier:
    """Сначала применяет прозрачные правила, затем пакетный LLM-анализ."""

    def __init__(
        self,
        llm_analyzer: HhVacancyBatchAnalyzer | None = None,
        *,
        batch_size: int = _DEFAULT_BATCH_SIZE,
        description_loader: HhVacancyDescriptionLoaderCallback | None = None,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size должен быть положительным")
        self._llm_analyzer = llm_analyzer
        self._batch_size = batch_size
        self._description_loader = description_loader

    async def classify(
        self,
        *,
        query: str,
        vacancies: Sequence[HhVacancy],
    ) -> list[HhVacancyRelevance]:
        decisions: list[HhVacancyRelevance | None] = [None] * len(vacancies)
        pending_indexes: list[int] = []
        for index, vacancy in enumerate(vacancies):
            scripted = _script_decision(query=query, title=vacancy.title)
            if scripted is None:
                pending_indexes.append(index)
            else:
                decisions[index] = HhVacancyRelevance(vacancy=vacancy, **scripted)
        for offset in range(0, len(pending_indexes), self._batch_size):
            batch_indexes = pending_indexes[offset : offset + self._batch_size]

            def fallback(indexes: Sequence[int], reason: str) -> None:
                self._set_fallback(decisions, indexes, vacancies, reason)

            if self._llm_analyzer is None:
                fallback(batch_indexes, "LLM-анализатор не настроен")
                continue
            loaded_indexes: list[int] = []
            batch: list[HhVacancy] = []
            for global_index in batch_indexes:
                vacancy = vacancies[global_index]
                try:
                    loaded_vacancy = await self._load_description(vacancy)
                except Exception as exc:  # noqa: BLE001
                    detail = str(exc).strip() or type(exc).__name__
                    fallback([global_index], f"Не удалось загрузить описание вакансии: {detail}")
                else:
                    loaded_indexes.append(global_index)
                    batch.append(loaded_vacancy)

            if not batch:
                continue
            pending_batches = [(batch, loaded_indexes)]
            while pending_batches:
                current_batch, current_indexes = pending_batches.pop()
                try:
                    raw_result = await self._llm_analyzer.analyze(
                        query=query, vacancies=current_batch
                    )
                    result = HhVacancyLlmBatchResult.model_validate(raw_result)
                    mapped = _map_batch_decisions(result.decisions, len(current_batch))
                except (TimeoutError, UnexpectedModelBehavior) as exc:
                    if len(current_batch) > 1:
                        middle = len(current_batch) // 2
                        pending_batches.append((current_batch[middle:], current_indexes[middle:]))
                        pending_batches.append((current_batch[:middle], current_indexes[:middle]))
                        continue
                    fallback(current_indexes, f"LLM-анализ не выполнен: {type(exc).__name__}")
                except Exception as exc:  # noqa: BLE001
                    fallback(current_indexes, f"LLM-анализ не выполнен: {type(exc).__name__}")
                else:
                    for local_index, llm_decision in mapped.items():
                        global_index = current_indexes[local_index]
                        decision = llm_decision.model_dump(exclude={"index"})
                        decision["method"] = "llm"
                        decisions[global_index] = HhVacancyRelevance(
                            vacancy=current_batch[local_index], **decision
                        )
        return [decision for decision in decisions if decision is not None]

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


def _map_batch_decisions(
    decisions: Sequence[HhVacancyLlmDecision],
    batch_length: int,
) -> dict[int, HhVacancyLlmDecision]:
    if len(decisions) != batch_length:
        raise ValueError("LLM вернула неполный пакет решений")
    indexes = [decision.index for decision in decisions]
    zero_based = set(indexes) == set(range(batch_length))
    one_based = set(indexes) == set(range(1, batch_length + 1))
    if not zero_based and not one_based:
        raise ValueError("LLM вернула некорректные индексы вакансий")
    if one_based:
        return {decision.index - 1: decision for decision in decisions}
    return {decision.index: decision for decision in decisions}


def _script_decision(*, query: str, title: str) -> dict[str, object] | None:
    query_profile = _build_profile(query)
    title_profile = _build_profile(title)
    ai_context = _is_ai_context_query(query)

    if not ai_context and _has_incompatible_role(query_profile.roles, title_profile.roles):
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

    if ai_context and not title_profile.roles.intersection(_ROLE_MATCHES):
        return None

    missing_technologies = query_profile.technologies - title_profile.technologies
    missing_roles = {
        role
        for role in query_profile.roles
        if not title_profile.roles.intersection(_ROLE_MATCHES.get(role, {role}))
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


def _has_incompatible_role(query_roles: set[str], title_roles: set[str]) -> bool:
    if not query_roles or not title_roles:
        return False
    for title_role in title_roles.intersection(_SR.split()):
        if title_role not in query_roles:
            return True
    for query_role in query_roles:
        compatible = _ROLE_COMPATIBILITY.get(query_role, {query_role})
        if title_roles.intersection(compatible):
            continue
        if title_roles.intersection(_SR.split()):
            return True
    return False
