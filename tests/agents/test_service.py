from __future__ import annotations

from typing import Any

import pytest
from src.agents.schemas import AgentRequest
from src.agents.service import AgentReplyService
from src.common import TelegramUserData


class FakeResult:
    output = "Ответ агента"

    def all_messages(self) -> list[Any]:
        return []


class FakeAgent:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def run(self, user_prompt: str, *, deps: Any, message_history: Any) -> FakeResult:
        self.calls.append(
            {
                "user_prompt": user_prompt,
                "deps": deps,
                "message_history": message_history,
            }
        )
        return FakeResult()


class FakeConversationService:
    def __init__(self) -> None:
        self.history: dict[int, list[dict[str, Any]]] = {}

    async def load_history(
        self,
        chat_id: int,
        user_data: TelegramUserData | None,
    ) -> list[dict[str, Any]]:
        return self.history.get(chat_id, [])

    async def save_history(
        self,
        chat_id: int,
        user_data: TelegramUserData | None,
        history_json: list[dict[str, Any]],
    ) -> None:
        self.history[chat_id] = history_json

    async def reset(self, chat_id: int) -> None:
        self.history[chat_id] = []


@pytest.mark.asyncio
async def test_agent_reply_service_runs_agent_and_saves_history() -> None:
    agent = FakeAgent()
    conversations = FakeConversationService()
    service = AgentReplyService(agent=agent, conversations=conversations, max_history_messages=10)

    reply = await service.answer(
        AgentRequest(
            chat_id=100,
            user=TelegramUserData(telegram_id=1, username="user"),
            text="Привет",
        )
    )

    assert reply.text == "Ответ агента"
    assert agent.calls[0]["user_prompt"] == "Привет"
    assert agent.calls[0]["deps"].telegram_chat_id == 100
    assert conversations.history[100] == []


@pytest.mark.asyncio
async def test_agent_reply_service_resets_history() -> None:
    agent = FakeAgent()
    conversations = FakeConversationService()
    conversations.history[100] = [{"kind": "old"}]
    service = AgentReplyService(agent=agent, conversations=conversations, max_history_messages=10)

    await service.reset(100)

    assert conversations.history[100] == []
