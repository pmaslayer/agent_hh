from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
from pydantic_ai import ModelHTTPError
from src.agents.exceptions import AgentReplyError
from src.agents.schemas import AgentRequest
from src.agents.service import AgentReplyService
from src.common import TelegramUserData


class FakeResult:
    def __init__(
        self,
        output: str = "Ответ агента",
        messages: list[Any] | None = None,
        new_messages: list[Any] | None = None,
    ) -> None:
        self.output = output
        self._messages = messages or []
        self._new_messages = self._messages if new_messages is None else new_messages

    def new_messages(self) -> list[Any]:
        return self._new_messages

    def all_messages(self) -> list[Any]:
        return self._messages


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


class HhToolResultAgent:
    def __init__(
        self,
        *,
        tool_name: str = "search_hh_vacancies",
        content: str | None = None,
        output: str = "",
    ) -> None:
        self.tool_name = tool_name
        self.content = content or (
            "Найдено вакансий: 2\n"
            "1. Python Developer\n"
            "https://hh.ru/vacancy/1\n"
            "2. Backend Developer\n"
            "https://hh.ru/vacancy/2"
        )
        self.output = output

    async def run(self, user_prompt: str, *, deps: Any, message_history: Any) -> FakeResult:
        return FakeResult(
            output=self.output,
            messages=[
                {
                    "kind": "request",
                    "parts": [
                        {
                            "part_kind": "tool-return",
                            "tool_name": self.tool_name,
                            "content": self.content,
                            "outcome": "success",
                        }
                    ],
                }
            ],
        )


class LongHhOutputAgent:
    async def run(self, user_prompt: str, *, deps: Any, message_history: Any) -> FakeResult:
        vacancies = [
            f"{index}. Python Developer {index}\nhttps://hh.ru/vacancy/{index}"
            for index in range(1, 101)
        ]
        return FakeResult(output="Найдено вакансий: 100\n" + "\n".join(vacancies))


class SlowAgent:
    async def run(self, user_prompt: str, *, deps: Any, message_history: Any) -> FakeResult:
        await asyncio.sleep(10)
        return FakeResult()


class ProviderFailingAgent:
    async def run(self, user_prompt: str, *, deps: Any, message_history: Any) -> FakeResult:
        raise ModelHTTPError(status_code=502, model_name="gpt-oss-120b", body="Bad Gateway")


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


class FailingLoadConversationService(FakeConversationService):
    async def load_history(
        self,
        chat_id: int,
        user_data: TelegramUserData | None,
    ) -> list[dict[str, Any]]:
        raise RuntimeError("database is unavailable")


class FailingSaveConversationService(FakeConversationService):
    async def save_history(
        self,
        chat_id: int,
        user_data: TelegramUserData | None,
        history_json: list[dict[str, Any]],
    ) -> None:
        raise RuntimeError("database is unavailable")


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
async def test_agent_reply_service_passes_manual_check_notifier_to_agent() -> None:
    agent = FakeAgent()

    async def notify(text: str) -> None:
        pass

    service = AgentReplyService(
        agent=agent, conversations=FakeConversationService(), max_history_messages=10
    )

    await service.answer(
        AgentRequest(chat_id=100, user=None, text="Откликнись", manual_check_notifier=notify)
    )

    assert agent.calls[0]["deps"].manual_check_notifier is notify


@pytest.mark.asyncio
async def test_agent_reply_service_falls_back_to_hh_tool_result_when_output_is_empty() -> None:
    service = AgentReplyService(
        agent=HhToolResultAgent(),
        conversations=FakeConversationService(),
        max_history_messages=10,
    )

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Найди 100 вакансий"))

    assert reply.text == (
        "Найдено вакансий: 2\n"
        "1. Python Developer\n"
        "https://hh.ru/vacancy/1\n"
        "2. Backend Developer\n"
        "https://hh.ru/vacancy/2"
    )


@pytest.mark.asyncio
async def test_agent_reply_service_prefers_hh_tool_result_over_model_output() -> None:
    service = AgentReplyService(
        agent=HhToolResultAgent(output="Дополнительный текст модели"),
        conversations=FakeConversationService(),
        max_history_messages=10,
    )

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Найди вакансии"))

    assert reply.text.startswith("Найдено вакансий: 2")
    assert "Дополнительный текст модели" not in reply.text


@pytest.mark.asyncio
async def test_agent_reply_service_uses_hh_output_instead_of_tool_status() -> None:
    report = "Готово: обработка откликов HH.ru завершена.\n- Успешно: 3 из 10 (30%)"
    service = AgentReplyService(
        agent=HhToolResultAgent(
            tool_name="respond_hh_vacancies_from_file",
            content="Final result processed.",
            output=report,
        ),
        conversations=FakeConversationService(),
        max_history_messages=10,
    )

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Откликнись"))

    assert reply.text == report


@pytest.mark.asyncio
async def test_agent_reply_service_does_not_use_hh_result_from_previous_run() -> None:
    old_hh_message = {
        "kind": "request",
        "parts": [
            {
                "part_kind": "tool-return",
                "tool_name": "search_hh_vacancies",
                "content": "Старый отчёт HH",
                "outcome": "success",
            }
        ],
    }

    class OldHhResultAgent:
        async def run(self, user_prompt: str, *, deps: Any, message_history: Any) -> FakeResult:
            return FakeResult(
                output="Обычный ответ",
                messages=[old_hh_message],
                new_messages=[],
            )

    conversations = FakeConversationService()
    service = AgentReplyService(
        agent=OldHhResultAgent(),
        conversations=conversations,
        max_history_messages=10,
    )

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Привет"))

    assert reply.text == "Обычный ответ"
    assert conversations.history[100] == [old_hh_message]


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", ["search_hh_vacancies", "respond_hh_vacancies_from_file"])
async def test_agent_reply_service_returns_any_non_empty_hh_tool_result(tool_name: str) -> None:
    hh_result = "Вакансии не найдены: проверьте параметры запроса."
    service = AgentReplyService(
        agent=HhToolResultAgent(tool_name=tool_name, content=hh_result, output="Текст модели"),
        conversations=FakeConversationService(),
        max_history_messages=10,
    )

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Найди вакансии"))

    assert reply.text == hh_result


@pytest.mark.asyncio
async def test_agent_reply_service_returns_long_hh_output_without_truncation() -> None:
    service = AgentReplyService(
        agent=LongHhOutputAgent(),
        conversations=FakeConversationService(),
        max_history_messages=10,
    )

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Найди 100 вакансий"))

    assert reply.text.startswith("Найдено вакансий: 100")
    assert "https://hh.ru/vacancy/1" in reply.text
    assert "https://hh.ru/vacancy/100" in reply.text
    assert reply.text.count("https://hh.ru/vacancy/") == 100


@pytest.mark.asyncio
async def test_agent_reply_service_resets_history() -> None:
    agent = FakeAgent()
    conversations = FakeConversationService()
    conversations.history[100] = [{"kind": "old"}]
    service = AgentReplyService(agent=agent, conversations=conversations, max_history_messages=10)

    await service.reset(100)

    assert conversations.history[100] == []


@pytest.mark.asyncio
async def test_agent_reply_service_answers_without_loaded_history() -> None:
    agent = FakeAgent()
    service = AgentReplyService(
        agent=agent,
        conversations=FailingLoadConversationService(),
        max_history_messages=10,
    )

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Привет"))

    assert reply.text == "Ответ агента"
    assert agent.calls[0]["message_history"] == []


@pytest.mark.asyncio
async def test_agent_reply_service_answers_when_history_save_fails() -> None:
    agent = FakeAgent()
    service = AgentReplyService(
        agent=agent,
        conversations=FailingSaveConversationService(),
        max_history_messages=10,
    )

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Привет"))

    assert reply.text == "Ответ агента"
    assert reply.history_json == []


@pytest.mark.asyncio
async def test_agent_reply_service_logs_model_provider_http_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = AgentReplyService(
        agent=ProviderFailingAgent(),
        conversations=FakeConversationService(),
        max_history_messages=10,
    )

    with caplog.at_level(logging.ERROR, logger="src.agents.service"):
        with pytest.raises(AgentReplyError):
            await service.answer(AgentRequest(chat_id=100, user=None, text="Найди вакансии"))

    assert "Ошибка API провайдера модели" in caplog.text
    assert "status_code=502" in caplog.text
    assert "model_name=gpt-oss-120b" in caplog.text
    assert "Bad Gateway" in caplog.text


@pytest.mark.asyncio
async def test_agent_reply_service_does_not_apply_request_timeout() -> None:
    class DelayedAgent:
        async def run(self, user_prompt: str, *, deps: Any, message_history: Any) -> FakeResult:
            await asyncio.sleep(0.02)
            return FakeResult("Delayed answer")

    service = AgentReplyService(
        agent=DelayedAgent(),
        conversations=FakeConversationService(),
        max_history_messages=10,
        request_timeout_seconds=0.01,
    )

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Hello"))

    assert reply.text == "Delayed answer"


@pytest.mark.asyncio
async def test_agent_reply_service_answers_busy_when_chat_is_locked() -> None:
    service = AgentReplyService(
        agent=SlowAgent(),
        conversations=FakeConversationService(),
        max_history_messages=10,
        request_timeout_seconds=1,
    )

    first = asyncio.create_task(service.answer(AgentRequest(chat_id=100, user=None, text="Первый")))
    await asyncio.sleep(0)

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Второй"))

    assert reply.history_json == []
    assert "предыдущее сообщение" in reply.text
    first.cancel()
    await asyncio.gather(first, return_exceptions=True)


class AttachmentAgent:
    async def run(self, user_prompt: str, *, deps: Any, message_history: Any) -> FakeResult:
        from pathlib import Path

        from src.agents.artifacts import add_attachment

        add_attachment(Path("vacancy/report.md"), filename="report.md")
        return FakeResult(output="Ответ с файлом")


@pytest.mark.asyncio
async def test_agent_reply_service_returns_collected_attachments() -> None:
    service = AgentReplyService(
        agent=AttachmentAgent(),
        conversations=FakeConversationService(),
        max_history_messages=10,
    )

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Найди вакансии"))

    assert reply.text == "Ответ с файлом"
    assert len(reply.attachments) == 1
    assert str(reply.attachments[0].path).endswith("vacancy\\report.md") or str(
        reply.attachments[0].path
    ).endswith("vacancy/report.md")
    assert reply.attachments[0].filename == "report.md"


@pytest.mark.asyncio
async def test_agent_reply_service_regular_answer_has_no_attachments() -> None:
    service = AgentReplyService(
        agent=FakeAgent(),
        conversations=FakeConversationService(),
        max_history_messages=10,
    )

    reply = await service.answer(AgentRequest(chat_id=100, user=None, text="Привет"))

    assert reply.attachments == []
