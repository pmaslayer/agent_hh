from __future__ import annotations

from typing import Any

import pytest
from src.agents.agent import build_agent
from src.agents.hh import HhSearchRequest, HhSearchWorkflow, search_hh_vacancies
from src.config import Settings


def make_settings(**extra: Any) -> Settings:
    values = {
        "TELEGRAM_BOT_TOKEN": "telegram-token",
        "DATABASE_URL": "postgresql://user:password@localhost/db",
        "LLM_API_KEY": "llm-key",
        "LLM_MODEL": "openai/gpt-4o-mini",
        "_env_file": None,
    }
    values.update(extra)
    return Settings(**values)


def test_agent_registers_hh_tool_when_browser_enabled() -> None:
    agent = build_agent(make_settings(BROWSER_AGENT_ENABLED="true"))

    tools = agent._function_toolset.tools  # noqa: SLF001

    assert "search_hh_vacancies" in tools


class FakePage:
    def __init__(self, *, text: str = "Найдено 2 вакансии") -> None:
        self.url = "about:blank"
        self.goto_calls: list[str] = []
        self.text = text
        self.evaluate_calls = 0

    async def goto(self, url: str, *, wait_until: str, **kwargs: int) -> None:
        self.goto_calls.append(f"{url}:{wait_until}:{kwargs['timeout']}")
        self.url = url

    def locator(self, selector: str) -> FakePage:
        assert selector == "body"
        return self

    async def inner_text(self, **kwargs: int) -> str:
        assert kwargs["timeout"] == 5_000
        return self.text

    async def evaluate(self, script: str) -> list[dict[str, str]]:
        assert "vacancy-serp__vacancy" in script
        self.evaluate_calls += 1
        return [
            {
                "title": "Python Developer",
                "company": "ООО Рога",
                "salary": "200 000 ₽",
                "location": "Москва",
                "url": "https://hh.ru/vacancy/1",
            },
            {
                "title": "Backend Engineer",
                "company": "ООО Копыта",
                "salary": "",
                "location": "Удаленно",
                "url": "https://hh.ru/vacancy/2",
            },
        ]


@pytest.mark.asyncio
async def test_hh_workflow_parses_vacancies_from_page() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(profile_dir=".browser/hh", vacancy_limit=10)

    report = await workflow.run_on_page(
        page,
        HhSearchRequest(query="python", area="Москва", only_remote=True, limit=10),
    )

    assert "Python Developer" in report
    assert "ООО Рога" in report
    assert "https://hh.ru/vacancy/1" in report
    assert "schedule=remote" in page.goto_calls[0]
    assert "area=1" in page.goto_calls[0]


@pytest.mark.asyncio
async def test_hh_workflow_limit_cuts_result_count() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(profile_dir=".browser/hh", vacancy_limit=10)

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=1))

    assert "Найдено вакансий: 1" in report
    assert "Backend Engineer" not in report


@pytest.mark.asyncio
async def test_hh_workflow_unauthorized_session_returns_login_hint() -> None:
    page = FakePage(text="Войдите в аккаунт, чтобы продолжить")
    workflow = HhSearchWorkflow(profile_dir=".browser/hh", vacancy_limit=10)

    report = await workflow.run_on_page(page, HhSearchRequest(query="python"))

    assert "python -m scripts.hh_login" in report
    assert page.evaluate_calls == 0


@pytest.mark.asyncio
async def test_hh_workflow_unsupported_filter_does_not_break_search() -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(profile_dir=".browser/hh", vacancy_limit=10)

    report = await workflow.run_on_page(
        page,
        HhSearchRequest(query="python", area="Неизвестный регион", experience="unknown"),
    )

    assert "Python Developer" in report
    assert "Регион не применен" in report
    assert "Опыт не применен" in report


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
