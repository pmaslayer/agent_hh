from __future__ import annotations

import asyncio
import logging
from typing import Any, Protocol

from pydantic_ai import ModelHTTPError, ModelMessagesTypeAdapter
from pydantic_core import to_jsonable_python

from src.agents.artifacts import (
    begin_attachment_collection,
    end_attachment_collection,
    get_current_attachments,
)
from src.agents.exceptions import AgentReplyError
from src.agents.schemas import AgentDependencies, AgentReply, AgentRequest
from src.common import TelegramUserData

logger = logging.getLogger(__name__)

HH_VACANCY_TOOL_NAMES = {"search_hh_vacancies", "respond_hh_vacancies_from_file"}


def _find_latest_hh_vacancy_tool_result(messages_json: list[dict[str, Any]]) -> str | None:
    for message in reversed(messages_json):
        if not isinstance(message, dict):
            continue
        parts = message.get("parts")
        if not isinstance(parts, list):
            continue
        for part in reversed(parts):
            result = _extract_hh_vacancy_tool_content(part)
            if result is not None:
                return result
    return None


def _extract_hh_vacancy_tool_content(part: object) -> str | None:
    if not isinstance(part, dict):
        return None
    if part.get("part_kind") != "tool-return":
        return None
    if part.get("tool_name") not in HH_VACANCY_TOOL_NAMES:
        return None
    if part.get("outcome", "success") != "success":
        return None

    content = part.get("content")
    if content is None:
        return None
    if isinstance(content, str):
        text = content.strip()
    elif isinstance(content, list):
        text = "\n".join(str(item).strip() for item in content if str(item).strip())
    else:
        text = str(content).strip()

    if text == "Final result processed.":
        return None
    return text or None


class AgentResult(Protocol):
    output: str

    def new_messages(self) -> Any: ...

    def all_messages(self) -> Any: ...


class AgentRunner(Protocol):
    async def run(
        self,
        user_prompt: str,
        *,
        deps: AgentDependencies,
        message_history: Any,
    ) -> AgentResult: ...


class ConversationStore(Protocol):
    async def load_history(
        self,
        chat_id: int,
        user_data: TelegramUserData | None,
    ) -> list[dict[str, Any]]: ...

    async def save_history(
        self,
        chat_id: int,
        user_data: TelegramUserData | None,
        history_json: list[dict[str, Any]],
    ) -> None: ...

    async def reset(self, chat_id: int) -> None: ...


class AgentReplyService:
    def __init__(
        self,
        *,
        agent: AgentRunner,
        conversations: ConversationStore,
        max_history_messages: int,
        request_timeout_seconds: float = 60,
    ) -> None:
        self._agent = agent
        self._conversations = conversations
        self._max_history_messages = max_history_messages
        self._locks: dict[int, asyncio.Lock] = {}

    async def answer(self, request: AgentRequest) -> AgentReply:
        lock = self._lock_for(request.chat_id)
        if lock.locked():
            return AgentReply(
                text=(
                    "Я ещё обрабатываю предыдущее сообщение в этом чате. "
                    "Дождитесь ответа и отправьте новый запрос после него."
                ),
                history_json=[],
            )

        async with lock:
            try:
                raw_history = await self._conversations.load_history(request.chat_id, request.user)
            except Exception:  # noqa: BLE001
                logger.exception("Не удалось загрузить историю диалога, отвечаю без истории.")
                raw_history = []
            message_history = self._deserialize_history(raw_history)
            deps = AgentDependencies(
                telegram_chat_id=request.chat_id,
                telegram_user_id=request.user.telegram_id if request.user else None,
                username=request.user.username if request.user else None,
                first_name=request.user.first_name if request.user else None,
                manual_check_notifier=request.manual_check_notifier,
            )

            attachment_token = begin_attachment_collection()
            try:
                result = await self._agent.run(
                    request.text,
                    deps=deps,
                    message_history=message_history,
                )
                attachments = get_current_attachments()
            except ModelHTTPError as exc:
                logger.error(
                    "Ошибка API провайдера модели: status_code=%s model_name=%s body=%r",
                    exc.status_code,
                    exc.model_name,
                    exc.body,
                    exc_info=True,
                )
                raise AgentReplyError("Не удалось получить ответ от модели.") from exc
            except Exception as exc:  # noqa: BLE001
                raise AgentReplyError("Не удалось получить ответ от модели.") from exc
            finally:
                end_attachment_collection(attachment_token)

            new_messages_json = self._serialize_messages(result.new_messages())
            history_json = self._serialize_history(result.all_messages())
            hh_tool_reply = _find_latest_hh_vacancy_tool_result(new_messages_json)
            try:
                await self._conversations.save_history(request.chat_id, request.user, history_json)
            except Exception:  # noqa: BLE001
                logger.exception(
                    "Не удалось сохранить историю диалога, отправляю ответ без сохранения."
                )
                history_json = []

            reply_text = hh_tool_reply or str(result.output).strip()
            if not reply_text:
                reply_text = "Модель вернула пустой ответ. Попробуйте переформулировать вопрос."
            return AgentReply(text=reply_text, attachments=attachments, history_json=history_json)

    async def reset(self, chat_id: int) -> None:
        lock = self._lock_for(chat_id)
        async with lock:
            await self._conversations.reset(chat_id)

    def _lock_for(self, chat_id: int) -> asyncio.Lock:
        lock = self._locks.get(chat_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[chat_id] = lock
        return lock

    def _deserialize_history(self, raw_history: list[dict[str, Any]]) -> Any:
        if not raw_history:
            return []
        try:
            return ModelMessagesTypeAdapter.validate_python(raw_history)
        except Exception:  # noqa: BLE001
            logger.warning("Не удалось прочитать историю диалога, она будет начата заново.")
            return []

    def _serialize_history(self, messages: Any) -> list[dict[str, Any]]:
        jsonable = self._serialize_messages(messages)
        return jsonable[-self._max_history_messages :]

    def _serialize_messages(self, messages: Any) -> list[dict[str, Any]]:
        jsonable = to_jsonable_python(messages)
        if not isinstance(jsonable, list):
            logger.warning("История диалога имеет неожиданный формат, она будет очищена.")
            return []
        return jsonable
