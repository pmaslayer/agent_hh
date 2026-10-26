from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from time import monotonic
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_ai import UnexpectedModelBehavior

from src.agents.hh.classification.debug_log import append_description_model_log
from src.agents.hh.classification.llm import (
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
from src.agents.hh.classification.mapping import _map_batch_decisions, _map_indexed_decisions
from src.agents.hh.classification.query import normalize_ai_classification_query
from src.agents.hh.classification.rules import (
    _script_decision,
    needs_description_for_ai_assistant_or_sysadmin,
    needs_description_for_ai_product_growth,
    needs_description_for_ai_qa_or_1c,
)
from src.agents.hh.shared.public import HhVacancy
from src.agents.hh.vacancies.public import HhVacancyInspectionStopped

DecisionMethod = Literal["script", "llm", "fallback"]
DecisionStage = Literal["title", "description", "fallback"]

_DEFAULT_BATCH_SIZE = 5
_DEFAULT_TITLE_BATCH_SIZE = 10


class HhVacancyRelevanceDecision(BaseModel):
    """Решение гибридного фильтра без привязки к самой вакансии."""

    model_config = ConfigDict(extra="forbid")

    relevant: bool
    reason: str = Field(min_length=1)
    method: DecisionMethod
    decision_stage: DecisionStage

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
        script_enabled: bool = True,
        title_llm_enabled: bool = True,
        description_llm_enabled: bool = True,
        description_analyzer: HhVacancyBatchAnalyzer | None = None,
        batch_size: int = _DEFAULT_BATCH_SIZE,
        title_batch_size: int = _DEFAULT_TITLE_BATCH_SIZE,
        title_llm_max_concurrency: int = 3,
        description_batch_size: int | None = None,
        description_loader: HhVacancyDescriptionLoaderCallback | None = None,
        description_debug_directory: Path | None = None,
    ) -> None:
        if llm_analyzer is not None and description_analyzer is not None:
            raise ValueError("укажите только один анализатор описаний")
        self._description_analyzer = description_analyzer or llm_analyzer
        self._title_analyzer = title_analyzer
        self._script_enabled = script_enabled
        self._title_llm_enabled = title_llm_enabled
        self._description_llm_enabled = description_llm_enabled
        self._batch_size = batch_size if description_batch_size is None else description_batch_size
        if self._batch_size < 1 or title_batch_size < 1 or title_llm_max_concurrency < 1:
            raise ValueError("размер пачки должен быть положительным")
        self._title_batch_size = title_batch_size
        self._title_llm_max_concurrency = title_llm_max_concurrency
        self._description_loader = description_loader
        self._description_debug_directory = description_debug_directory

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
        query = normalize_ai_classification_query(query)
        decisions: list[HhVacancyRelevance | None] = [None] * len(vacancies)
        pending_indexes: list[int] = []
        for index, vacancy in enumerate(vacancies):
            scripted = (
                _script_decision(query=query, title=vacancy.title) if self._script_enabled else None
            )
            if scripted is None:
                pending_indexes.append(index)
            else:
                decisions[index] = HhVacancyRelevance(
                    vacancy=vacancy, decision_stage="title", **scripted
                )
        if self._title_analyzer is None or not self._title_llm_enabled:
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
                    if (
                        title_decision.status == "uncertain"
                        or needs_description_for_ai_assistant_or_sysadmin(
                            query=query, title=vacancies[global_index].title
                        )
                        or (
                            title_decision.status == "relevant"
                            and needs_description_for_ai_qa_or_1c(
                                query=query, title=vacancies[global_index].title
                            )
                        )
                        or (
                            title_decision.status == "irrelevant"
                            and needs_description_for_ai_product_growth(
                                query=query, title=vacancies[global_index].title
                            )
                        )
                    ):
                        description_indexes.append(global_index)
                        continue
                    decisions[global_index] = HhVacancyRelevance(
                        vacancy=vacancies[global_index],
                        relevant=title_decision.status == "relevant",
                        reason=title_decision.reason,
                        method="llm",
                        decision_stage="title",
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

            if self._description_analyzer is None or not self._description_llm_enabled:
                fallback(batch_indexes, "Классификация отключена или анализатор не настроен")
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
                started = monotonic()
                error: Exception | None = None
                try:
                    raw_result = await self._description_analyzer.analyze(
                        query=query, vacancies=current_batch
                    )
                    finished = monotonic()
                    result = HhVacancyLlmBatchResult.model_validate(raw_result)
                    mapped = _map_batch_decisions(result.decisions, len(current_batch))
                except (TimeoutError, UnexpectedModelBehavior) as exc:
                    finished = monotonic()
                    error = exc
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
                    finished = monotonic()
                    error = exc
                    fallback(current_indexes, f"LLM-анализ не выполнен: {type(exc).__name__}")
                else:
                    for local_index, llm_decision in mapped.items():
                        global_index = current_indexes[local_index]
                        decisions[global_index] = HhVacancyRelevance(
                            vacancy=current_batch[local_index],
                            relevant=llm_decision.relevant,
                            reason=llm_decision.reason,
                            method="llm",
                            decision_stage="description",
                        )
                finally:
                    if self._description_debug_directory is not None:
                        await append_description_model_log(
                            self._description_debug_directory,
                            {
                                "timestamp": datetime.now().astimezone().isoformat(),
                                "duration_seconds": finished - started,
                                "status": "error" if error is not None else "success",
                                "error_type": type(error).__name__ if error is not None else None,
                                "error": str(error) if error is not None else None,
                                "indexes": current_indexes,
                                "urls": [vacancy.url for vacancy in current_batch],
                            },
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
                decision_stage="fallback",
            )


HybridHhVacancyRelevanceClassifier = HhHybridVacancyRelevanceClassifier
HhVacancyRelevanceClassifier = HhHybridVacancyRelevanceClassifier
HhClassifiedVacancy = HhVacancyRelevance
