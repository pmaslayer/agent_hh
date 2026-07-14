from __future__ import annotations

from src.agents.hh import HhSearchRequest, HhSearchWorkflow, build_vacancies_from_rows


def test_hh_package_keeps_public_facade() -> None:
    assert HhSearchRequest(query="python").query == "python"
    assert HhSearchWorkflow is not None
    assert build_vacancies_from_rows([], limit=10) == []
