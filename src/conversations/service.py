from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.common import TelegramUserData
from src.conversations.repository import ConversationRepository


class ConversationService:
    def __init__(
        self,
        session_maker: async_sessionmaker[AsyncSession],
        repository: ConversationRepository | None = None,
    ) -> None:
        self._session_maker = session_maker
        self._repository = repository or ConversationRepository()

    async def load_history(
        self,
        chat_id: int,
        user_data: TelegramUserData | None,
    ) -> list[dict[str, Any]]:
        async with self._session_maker() as session:
            async with session.begin():
                return await self._repository.load_history(
                    session,
                    chat_id=chat_id,
                    user_data=user_data,
                )

    async def save_history(
        self,
        chat_id: int,
        user_data: TelegramUserData | None,
        history_json: list[dict[str, Any]],
    ) -> None:
        async with self._session_maker() as session:
            async with session.begin():
                await self._repository.save_history(
                    session,
                    chat_id=chat_id,
                    user_data=user_data,
                    history_json=history_json,
                )

    async def reset(self, chat_id: int) -> None:
        async with self._session_maker() as session:
            async with session.begin():
                await self._repository.reset_history(session, chat_id=chat_id)
