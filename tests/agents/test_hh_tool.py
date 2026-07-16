from __future__ import annotations

from typing import Any

import pytest
from src.agents.hh import HhSearchRequest, search_hh_vacancies

from tests.agents.hh_helpers import FakePage, make_settings


@pytest.mark.asyncio
async def test_search_hh_vacancies_uses_workflow_defaults() -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.request: HhSearchRequest | None = None

        async def run(self, request: HhSearchRequest) -> str:
            self.request = request
            return "готово"

    workflow = FakeWorkflow()

    result = await search_hh_vacancies(
        "python",
        only_remote=True,
        workflow=workflow,  # type: ignore[arg-type]
    )

    assert result == "готово"
    assert workflow.request == HhSearchRequest(query="python", only_remote=True)


@pytest.mark.asyncio
async def test_search_hh_vacancies_creates_default_workflow_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: dict[str, Any] = {}

    class FakeBrowserService:
        hh_timeout_ms = 31_000

        def __init__(self, config: Any) -> None:
            created["config"] = config
            self.page = FakePage()

        async def run_with_hh_page(self, callback: Any) -> str:
            return await callback(self.page)

    monkeypatch.setattr("src.agents.hh.tool.PlaywrightBrowserService", FakeBrowserService)

    result = await search_hh_vacancies(
        "python",
        settings=make_settings(
            BROWSER_HEADLESS="true",
            BROWSER_TIMEOUT_MS="31000",
            HH_BROWSER_PROFILE_DIR=".browser/custom-hh",
            HH_VACANCY_LIMIT="1",
        ),
    )

    assert "Найдено вакансий: 2" in result
    assert created["config"].headless is True
    assert created["config"].hh_timeout_ms == 31_000
    assert str(created["config"].hh_profile_dir).endswith(".browser\\custom-hh") or str(
        created["config"].hh_profile_dir
    ).endswith(".browser/custom-hh")


@pytest.mark.asyncio
async def test_search_hh_vacancies_accepts_all_limit() -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.request: HhSearchRequest | None = None

        async def run(self, request: HhSearchRequest) -> str:
            self.request = request
            return "готово"

    workflow = FakeWorkflow()

    result = await search_hh_vacancies(
        "python",
        limit="all",
        workflow=workflow,  # type: ignore[arg-type]
    )

    assert result == "готово"
    assert workflow.request == HhSearchRequest(query="python", limit="all")
    assert workflow.request.limit is None


@pytest.mark.asyncio
async def test_search_hh_vacancies_uses_settings_default_limit_when_omitted() -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.request: HhSearchRequest | None = None

        async def run(self, request: HhSearchRequest) -> str:
            self.request = request
            return "готово"

    workflow = FakeWorkflow()

    await search_hh_vacancies(
        "python",
        workflow=workflow,  # type: ignore[arg-type]
        settings=make_settings(HH_VACANCY_LIMIT="25"),
    )

    assert workflow.request == HhSearchRequest(query="python", limit=25)


@pytest.mark.asyncio
async def test_search_hh_vacancies_passes_published_period() -> None:
    class FakeWorkflow:
        def __init__(self) -> None:
            self.request: HhSearchRequest | None = None

        async def run(self, request: HhSearchRequest) -> str:
            self.request = request
            return "done"

    workflow = FakeWorkflow()

    result = await search_hh_vacancies(
        "python",
        published_period="day",
        workflow=workflow,  # type: ignore[arg-type]
    )

    assert result == "done"
    assert workflow.request == HhSearchRequest(query="python", published_period="day")
