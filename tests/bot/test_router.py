from __future__ import annotations

import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from src.agents import AgentReplyTimeoutError
from src.bot.memory_bank import MemoryQuestionBank
from src.bot.router import (
    HELP_TEXT,
    handle_help,
    handle_reset,
    handle_start,
    handle_start_questions,
    handle_text,
)

bot_router = importlib.import_module("src.bot.router")


class FakeChat:
    id = 100


class FakeMessage:
    chat = FakeChat()

    def __init__(self) -> None:
        self.answers: list[str] = []
        self.documents: list[object] = []
        self.reply_to_message = None

    async def answer(self, text: str) -> SimpleNamespace:
        self.answers.append(text)
        return SimpleNamespace(message_id=len(self.answers))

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


class LongReportReplyService:
    async def answer(self, request: object) -> SimpleNamespace:
        report = "- Успешно: 13 из 77 (17%)\n" + "Проблемная вакансия\n" * 300
        return SimpleNamespace(text=report)


class ManualCheckReplyService:
    async def answer(self, request: object) -> SimpleNamespace:
        await request.manual_check_notifier("Пройдите проверку HH в Chromium")
        return SimpleNamespace(text="Отклики продолжены")


class TimeoutReplyService:
    async def answer(self, request: object) -> SimpleNamespace:
        raise AgentReplyTimeoutError("Модель не ответила за отведённое время.")


class FakeSettings:
    telegram_message_chunk_size = 3900
    hh_answers_bank_path = Path("unused.md")


@pytest.fixture(autouse=True)
def isolated_question_bank(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        bot_router,
        "memory_question_bank",
        MemoryQuestionBank(log_path=tmp_path / "missing.md", state_path=tmp_path / "state.json"),
    )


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
async def test_handle_start_shows_question_count() -> None:
    bot_router.memory_question_bank.log_path.write_text(
        "### one\n\nWhy Python?\n\n### two\n\nWhy Go?\n", encoding="utf-8"
    )
    message = FakeMessage()

    await handle_start(message)  # type: ignore[arg-type]

    assert "/start_questions" in message.answers[0]
    assert "накопилось 2 вопросов" in message.answers[0]


@pytest.mark.asyncio
async def test_start_questions_shows_combined_numbered_list() -> None:
    bot_router.memory_question_bank.log_path.write_text(
        "### one\n\nWhy Python?\n\n### two\n\nWhy Go?\n", encoding="utf-8"
    )
    message = FakeMessage()

    await handle_start_questions(message, FakeSettings())  # type: ignore[arg-type]

    assert len(message.answers) == 1
    assert "1. Why Python?" in message.answers[0]
    assert "2. Why Go?" in message.answers[0]


@pytest.mark.asyncio
async def test_handle_text_answers_when_chat_action_fails() -> None:
    message = FakeTextMessage()

    await handle_text(message, FakeReplyService(), FakeSettings())  # type: ignore[arg-type]

    assert message.answers == ["Ответ"]


@pytest.mark.asyncio
async def test_handle_text_sends_long_hh_report_in_parts() -> None:
    message = FakeTextMessage()

    await handle_text(message, LongReportReplyService(), FakeSettings())  # type: ignore[arg-type]

    assert len(message.answers) > 1
    assert message.answers[0].startswith("- Успешно: 13 из 77 (17%)")
    assert sum(chunk.count("Проблемная вакансия") for chunk in message.answers) == 300
    assert all(len(chunk) <= FakeSettings.telegram_message_chunk_size for chunk in message.answers)


@pytest.mark.asyncio
async def test_handle_text_notifies_user_during_hh_run() -> None:
    message = FakeTextMessage()

    await handle_text(message, ManualCheckReplyService(), FakeSettings())  # type: ignore[arg-type]

    assert message.answers == ["Пройдите проверку HH в Chromium", "Отклики продолжены"]


@pytest.mark.asyncio
async def test_handle_text_does_not_send_question_list_automatically() -> None:
    bot_router.memory_question_bank.log_path.write_text(
        "### Вопрос 1 · свободный ответ\n\nПочему Python?\n", encoding="utf-8"
    )
    message = FakeTextMessage()

    await handle_text(message, FakeReplyService(), FakeSettings())  # type: ignore[arg-type]

    assert message.answers == ["Ответ"]


@pytest.mark.asyncio
async def test_reply_to_reminder_saves_answer_without_calling_agent(tmp_path: Path) -> None:
    bot_router.memory_question_bank.log_path.write_text(
        "### Вопрос 1 · свободный ответ\n\nПочему Python?\n", encoding="utf-8"
    )
    reminder = FakeTextMessage()
    await handle_text(reminder, FakeReplyService(), FakeSettings())  # type: ignore[arg-type]

    reply = FakeTextMessage()
    reply.text = "1. Использую Python в работе."  # type: ignore[misc]
    reply.reply_to_message = SimpleNamespace(message_id=1)
    bank_path = tmp_path / "answers.md"
    settings = FakeSettings()
    settings.hh_answers_bank_path = bank_path

    await handle_text(reply, FakeReplyService(), settings)  # type: ignore[arg-type]

    assert reply.answers == ["Сохранил ответов: 1."]
    assert "Использую Python в работе." in bank_path.read_text(encoding="utf-8")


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
