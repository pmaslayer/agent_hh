from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from pydantic_ai.models.test import TestModel
from src.agents.hh.classification.llm import (
    HhVacancyLlmBatchResult,
    HhVacancyTitleLlmBatchResult,
    LlmHhVacancyBatchAnalyzer,
    LlmHhVacancyTitleBatchAnalyzer,
)
from src.agents.hh.shared.models import HhVacancy

from tests.agents.hh_helpers import make_settings


def _find_object_schema_with_required_fields(
    schema: dict[str, Any],
    expected_fields: set[str],
) -> dict[str, Any]:
    if expected_fields <= set(schema.get("required", [])):
        return schema

    for value in schema.values():
        if isinstance(value, dict):
            try:
                return _find_object_schema_with_required_fields(value, expected_fields)
            except AssertionError:
                pass
        elif isinstance(value, list):
            for item in value:
                if not isinstance(item, dict):
                    continue
                try:
                    return _find_object_schema_with_required_fields(item, expected_fields)
                except AssertionError:
                    pass

    raise AssertionError(f"В JSON Schema нет обязательных полей: {sorted(expected_fields)}")


@pytest.mark.parametrize(
    ("analyzer_factory", "response", "result_type", "schema_name", "required_fields"),
    [
        (
            LlmHhVacancyTitleBatchAnalyzer,
            {"decisions": [{"index": 0, "status": "relevant", "reason": "Название подходит"}]},
            HhVacancyTitleLlmBatchResult,
            "hh_vacancy_title_relevance_batch",
            {"index", "status", "reason"},
        ),
        (
            LlmHhVacancyBatchAnalyzer,
            {"decisions": [{"index": 0, "relevant": True, "reason": "Описание подходит"}]},
            HhVacancyLlmBatchResult,
            "hh_vacancy_relevance_batch",
            {"index", "relevant", "reason"},
        ),
    ],
)
async def test_relevance_analyzer_uses_strict_native_output(
    monkeypatch: pytest.MonkeyPatch,
    analyzer_factory: Callable[[Any], Any],
    response: dict[str, Any],
    result_type: type[HhVacancyTitleLlmBatchResult | HhVacancyLlmBatchResult],
    schema_name: str,
    required_fields: set[str],
) -> None:
    test_model = TestModel(
        custom_output_text=json.dumps(response, ensure_ascii=False),
        profile={"supports_json_schema_output": True},
    )
    monkeypatch.setattr(
        "src.agents.hh.classification.llm.build_openrouter_model",
        lambda settings: test_model,
    )
    analyzer = analyzer_factory(make_settings())

    result = await analyzer.analyze(
        query="AI инженер",
        vacancies=[
            HhVacancy(
                title="AI Engineer",
                url="https://hh.ru/vacancy/1",
                description="Разработка LLM-сервисов",
            )
        ],
    )

    assert isinstance(result, result_type)
    assert result.decisions[0].index == 0
    assert result.decisions[0].reason

    request_parameters = test_model.last_model_request_parameters
    assert request_parameters is not None
    assert request_parameters.output_mode == "native"
    assert request_parameters.output_tools == []

    output_object = request_parameters.output_object
    assert output_object is not None
    assert output_object.name == schema_name
    assert output_object.strict is True

    decision_schema = _find_object_schema_with_required_fields(
        output_object.json_schema,
        required_fields,
    )
    assert required_fields <= set(decision_schema["properties"])
