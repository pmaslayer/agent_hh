from __future__ import annotations

from types import SimpleNamespace

import pytest
from src.agents import AgentReplyTimeoutError
from src.bot.router import HELP_TEXT, handle_help, handle_reset, handle_text


class FakeChat:
    id = 100


class FakeMessage:
    chat = FakeChat()

    def __init__(self) -> None:
        self.answers: list[str] = []

    async def answer(self, text: str) -> None:
        self.answers.append(text)


class FakeBot:
    async def send_chat_action(self, *, chat_id: int, action: object) -> None:
        raise RuntimeError("telegram action failed")


class FakeTextMessage(FakeMessage):
    text = "Привет"
    message_id = 10
    message_thread_id = None
    from_user = None
    bot = FakeBot()


class FakeReplyService:
    async def answer(self, request: object) -> SimpleNamespace:
        return SimpleNamespace(text="Ответ")


class TimeoutReplyService:
    async def answer(self, request: object) -> SimpleNamespace:
        raise AgentReplyTimeoutError("Модель не ответила за отведённое время.")


class FakeSettings:
    telegram_message_chunk_size = 3900


class FailingResetService:
    async def reset(self, chat_id: int) -> None:
        raise RuntimeError("database is unavailable")


@pytest.mark.asyncio
async def test_handle_help_answers_with_bot_summary() -> None:
    message = FakeMessage()

    await handle_help(message)  # type: ignore[arg-type]

    assert message.answers == [HELP_TEXT]


@pytest.mark.asyncio
async def test_handle_reset_answers_when_reset_fails() -> None:
    message = FakeMessage()

    await handle_reset(message, FailingResetService())  # type: ignore[arg-type]

    assert message.answers == ["Не смог очистить память этого чата. Попробуйте ещё раз чуть позже."]


@pytest.mark.asyncio
async def test_handle_text_answers_when_chat_action_fails() -> None:
    message = FakeTextMessage()

    await handle_text(message, FakeReplyService(), FakeSettings())  # type: ignore[arg-type]

    assert message.answers == ["Ответ"]


@pytest.mark.asyncio
async def test_handle_text_answers_clear_message_when_agent_times_out() -> None:
    message = FakeTextMessage()

    await handle_text(message, TimeoutReplyService(), FakeSettings())  # type: ignore[arg-type]

    assert message.answers == [
        "Модель не успела ответить за отведённое время. Попробуйте короче сформулировать запрос "
        "или повторите позже."
    ]
