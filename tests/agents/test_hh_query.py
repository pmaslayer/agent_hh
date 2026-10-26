from __future__ import annotations

import pytest
from src.agents.hh.classification.query import normalize_ai_classification_query
from src.agents.hh.search.query import normalize_hh_search_query
from src.agents.hh.tool import search_hh_vacancies


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("python разработчик", "python"),
        ("Python Developer", "python"),
        ("python-программист", "python"),
        ("разработчик Python", "python"),
        ("Senior Python Backend Engineer", "python"),
        ("python прогромист", "python"),
        ("middle python", "middle python"),
        ("python data analyst", "python data analyst"),
        ("AI engineer", "AI"),
        ("Ai developer", "AI"),
        ("AI-разработчик", "AI"),
        ("AI analyst", "AI"),
        ("AI product manager", "AI"),
        ("engineer AI", "AI"),
        ("AI Python engineer", "AI"),
        ("AI tools", "AI tools"),
        ("ИИ инженер", "AI"),
        ("AI автоматизатор", "AI"),
        ("автоматизатор-ИИ", "AI"),
    ],
)
def test_normalize_hh_search_query(query: str, expected: str) -> None:
    assert normalize_hh_search_query(query) == expected


@pytest.mark.parametrize(
    "query",
    [
        "AI инженер",
        "ИИ инженер",
        "AI разработчик",
        "AI автоматизатор",
        "Инженер-AI",
        "РАЗРАБОТЧИК-ИИ",
        "автоматизатор AI",
    ],
)
def test_equivalent_ai_roles_have_one_classification_query(query: str) -> None:
    assert normalize_ai_classification_query(query) == "AI разработчик"


@pytest.mark.asyncio
async def test_search_hh_vacancies_uses_wide_python_query_for_python_role() -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.request = None

        async def run(self, request):
            self.request = request
            return "готово"

    workflow = FakeWorkflow()

    result = await search_hh_vacancies("Python разработчик", workflow=workflow)

    assert result == "готово"
    assert workflow.request is not None
    assert workflow.request.query == "python"
