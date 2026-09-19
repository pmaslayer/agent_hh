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
        self.documents: list[object] = []

    async def answer(self, text: str) -> None:
        self.answers.append(text)

    async def answer_document(self, document: object) -> None:
        self.documents.append(document)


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
    assert "respond_hh_vacancies_from_file" in HELP_TEXT
    assert "2026.07.18_00-18_python_разработчик_relevant.md" in HELP_TEXT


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


class AttachmentReplyService:
    async def answer(self, request: object) -> SimpleNamespace:
        from pathlib import Path

        from src.agents.schemas import AgentAttachment

        return SimpleNamespace(
            text="Ответ",
            attachments=[AgentAttachment(path=Path("vacancy/report.md"), filename="report.md")],
        )


class FailingDocumentMessage(FakeTextMessage):
    async def answer_document(self, document: object) -> None:
        raise RuntimeError("telegram document failed")


@pytest.mark.asyncio
async def test_handle_text_sends_attachment_after_text() -> None:
    message = FakeTextMessage()

    await handle_text(message, AttachmentReplyService(), FakeSettings())  # type: ignore[arg-type]

    assert message.answers == ["Ответ"]
    assert len(message.documents) == 1


@pytest.mark.asyncio
async def test_handle_text_logs_document_send_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    message = FailingDocumentMessage()

    with caplog.at_level("ERROR", logger="src.bot.router"):
        await handle_text(message, AttachmentReplyService(), FakeSettings())  # type: ignore[arg-type]

    assert message.answers == ["Ответ"]
    assert "Не удалось отправить Telegram-документ" in caplog.text
