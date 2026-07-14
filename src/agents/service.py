from __future__ import annotations

import asyncio
import logging
from typing import Any, Protocol

from pydantic_ai import ModelHTTPError, ModelMessagesTypeAdapter
from pydantic_core import to_jsonable_python

from src.agents.exceptions import AgentReplyError, AgentReplyTimeoutError
from src.agents.schemas import AgentDependencies, AgentReply, AgentRequest
from src.common import TelegramUserData

logger = logging.getLogger(__name__)


class AgentResult(Protocol):
    output: str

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
        self._request_timeout_seconds = request_timeout_seconds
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
            )

            try:
                result = await asyncio.wait_for(
                    self._agent.run(
                        request.text,
                        deps=deps,
                        message_history=message_history,
                    ),
                    timeout=self._request_timeout_seconds,
                )
            except TimeoutError as exc:
                raise AgentReplyTimeoutError("Модель не ответила за отведённое время.") from exc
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

            history_json = self._serialize_history(result.all_messages())
            try:
                await self._conversations.save_history(request.chat_id, request.user, history_json)
            except Exception:  # noqa: BLE001
                logger.exception(
                    "Не удалось сохранить историю диалога, отправляю ответ без сохранения."
                )
                history_json = []

            reply_text = str(result.output).strip()
            if not reply_text:
                reply_text = "Модель вернула пустой ответ. Попробуйте переформулировать вопрос."
            return AgentReply(text=reply_text, history_json=history_json)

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
        jsonable = to_jsonable_python(messages)
        if not isinstance(jsonable, list):
            logger.warning("История диалога имеет неожиданный формат, она будет очищена.")
            return []
        return jsonable[-self._max_history_messages :]
