from __future__ import annotations

from collections.abc import Sequence

from src.agents.hh.classification.llm import HhVacancyLlmDecision


def _map_batch_decisions(
    decisions: Sequence[HhVacancyLlmDecision],
    batch_length: int,
) -> dict[int, HhVacancyLlmDecision]:
    return _map_indexed_decisions(decisions, batch_length)


def _map_indexed_decisions[T](
    decisions: Sequence[T],
    batch_length: int,
    *,
    context: str = "",
) -> dict[int, T]:
    if len(decisions) != batch_length:
        raise ValueError(f"LLM вернула неполный пакет решений{context}")
    indexes = [decision.index for decision in decisions]
    zero_based = set(indexes) == set(range(batch_length))
    one_based = set(indexes) == set(range(1, batch_length + 1))
    if not zero_based and not one_based:
        raise ValueError(f"LLM вернула некорректные индексы вакансий{context}")
    if one_based:
        return {decision.index - 1: decision for decision in decisions}
    return {decision.index: decision for decision in decisions}
