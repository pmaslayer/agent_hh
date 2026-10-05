from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from pydantic_ai.models.fallback import FallbackModel
from src.agents.agent import build_agent
from src.agents.browser import BrowserAgentDeps, click_element, fill_element, inspect_page, open_url
from src.browser.human_behavior import HumanBehaviorPolicy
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


def test_agent_does_not_register_browser_tools_by_default() -> None:
    agent = build_agent(make_settings())

    tools = agent._function_toolset.tools  # noqa: SLF001

    assert "use_browser" not in tools
    assert "search_hh_vacancies" not in tools
    assert "respond_hh_vacancies_from_file" not in tools


def test_agent_registers_browser_tool_and_hh_output_when_enabled() -> None:
    agent = build_agent(make_settings(BROWSER_AGENT_ENABLED="true"))

    tools = agent._function_toolset.tools  # noqa: SLF001
    output_toolset = agent._output_schema.toolset  # noqa: SLF001
    output_tools = {tool_def.name for tool_def in output_toolset._tool_defs}  # noqa: SLF001

    assert "use_browser" in tools
    assert "search_hh_vacancies" not in tools
    assert "respond_hh_vacancies_from_file" not in tools
    assert "search_hh_vacancies" in output_tools
    assert "respond_hh_vacancies_from_file" in output_tools


class FakeBodyLocator:
    async def inner_text(self, **kwargs: int) -> str:
        return f"Текст страницы timeout={kwargs['timeout']}"


class FakeElementLocator:
    def __init__(self) -> None:
        self.clicked = False
        self.filled_with: str | None = None

    @property
    def first(self) -> FakeElementLocator:
        return self

    async def click(self, **kwargs: int) -> None:
        self.clicked = kwargs["timeout"] == 12_000

    async def fill(self, value: str, **kwargs: int) -> None:
        self.filled_with = f"{value}:{kwargs['timeout']}"


class FakePage:
    def __init__(self) -> None:
        self.url = "about:blank"
        self.element_locator = FakeElementLocator()
        self.goto_calls: list[str] = []
        self.waited = False

    async def goto(self, url: str, *, wait_until: str, **kwargs: int) -> None:
        self.goto_calls.append(f"{url}:{wait_until}:{kwargs['timeout']}")
        self.url = url

    async def title(self) -> str:
        return "Заголовок"

    def locator(self, selector: str) -> FakeBodyLocator | FakeElementLocator:
        if selector == "body":
            return FakeBodyLocator()
        return self.element_locator

    async def content(self) -> str:
        return "<html></html>"

    async def evaluate(self, script: str) -> list[dict[str, Any]]:
        assert "data-agent-ref" in script
        return [
            {
                "ref": 0,
                "selector": '[data-agent-ref-0="true"]',
                "kind": "button",
                "label": "Найти",
            }
        ]

    async def wait_for_load_state(self, state: str, **kwargs: int) -> None:
        self.waited = state == "domcontentloaded" and kwargs["timeout"] == 12_000


def test_agent_uses_configured_fallback_model() -> None:
    agent = build_agent(make_settings())

    model = agent.model

    assert isinstance(model, FallbackModel)
    assert [item.model_name for item in model.models] == [
        "openai/gpt-4o-mini",
        "qwen3.6-35b-a3b",
    ]


def test_agent_uses_one_model_when_fallback_matches_primary() -> None:
    from pydantic_ai.models.openai import OpenAIChatModel

    agent = build_agent(make_settings(LLM_MODEL="qwen3.6-35b-a3b"))

    assert isinstance(agent.model, OpenAIChatModel)
    assert agent.model.model_name == "qwen3.6-35b-a3b"


@pytest.mark.asyncio
async def test_browser_actions_use_page_refs_timeouts_and_step_limit() -> None:
    page = FakePage()
    deps = BrowserAgentDeps(page=page, allowed_domains=[], max_steps=4, timeout_ms=12_000)
    ctx = SimpleNamespace(deps=deps)

    assert "Страница открыта" in await open_url(ctx, "example.com")  # type: ignore[arg-type]
    assert page.goto_calls == ["https://example.com:domcontentloaded:12000"]

    inspected = await inspect_page(ctx)  # type: ignore[arg-type]
    assert "Найти" in inspected
    assert deps.element_refs[0] == '[data-agent-ref-0="true"]'

    assert "Клик выполнен" in await click_element(ctx, 0)  # type: ignore[arg-type]
    assert page.element_locator.clicked is True
    assert page.waited is True

    assert "заполнено" in await fill_element(ctx, 0, "Python")  # type: ignore[arg-type]
    assert page.element_locator.filled_with == "Python:12000"

    limited = await inspect_page(ctx)  # type: ignore[arg-type]
    assert "Достигнут лимит" in limited


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [True, False])
async def test_browser_actions_use_independent_human_policy(enabled: bool) -> None:
    from unittest.mock import AsyncMock

    page = FakePage()
    page.wait_for_timeout = AsyncMock()  # type: ignore[attr-defined]
    deps = BrowserAgentDeps(page=page, allowed_domains=[], max_steps=2, timeout_ms=12_000)
    other = BrowserAgentDeps(page=page, allowed_domains=[], max_steps=2, timeout_ms=12_000)
    assert type(deps.human_behavior_policy) is HumanBehaviorPolicy
    assert deps.human_behavior_policy is not other.human_behavior_policy
    assert (deps.human_behavior_policy.delay_min_ms, deps.human_behavior_policy.delay_max_ms) == (
        2_000,
        5_000,
    )
    deps.human_behavior_policy = HumanBehaviorPolicy(
        human_scroll_enabled=enabled, delay_min_ms=10, delay_max_ms=10
    )
    deps.element_refs = {0: "input"}
    ctx = SimpleNamespace(deps=deps)
    await click_element(ctx, 0)  # type: ignore[arg-type]
    await fill_element(ctx, 0, "Ответ")  # type: ignore[arg-type]
    assert page.wait_for_timeout.await_count == (4 if enabled else 0)
    assert all(call.args == (10,) for call in page.wait_for_timeout.await_args_list)
    assert page.element_locator.filled_with == "Ответ:12000"


@pytest.mark.asyncio
async def test_open_url_respects_allowed_domains() -> None:
    page = FakePage()
    deps = BrowserAgentDeps(
        page=page,
        allowed_domains=["example.com"],
        max_steps=2,
        timeout_ms=12_000,
    )
    ctx = SimpleNamespace(deps=deps)

    result = await open_url(ctx, "https://blocked.test")  # type: ignore[arg-type]

    assert "URL запрещен" in result
    assert page.goto_calls == []
