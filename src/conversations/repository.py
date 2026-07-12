from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.common import TelegramUserData
from src.conversations.models import Conversation, TelegramUser


class ConversationRepository:
    async def upsert_user(
        self,
        session: AsyncSession,
        user_data: TelegramUserData | None,
    ) -> TelegramUser | None:
        if user_data is None:
            return None

        user = await session.get(TelegramUser, user_data.telegram_id)
        if user is None:
            user = TelegramUser(
                telegram_id=user_data.telegram_id,
                username=user_data.username,
                first_name=user_data.first_name,
                last_name=user_data.last_name,
            )
            session.add(user)
        else:
            user.username = user_data.username
            user.first_name = user_data.first_name
            user.last_name = user_data.last_name
            user.updated_at = datetime.now(UTC)

        await session.flush()
        return user

    async def get_or_create_conversation(
        self,
        session: AsyncSession,
        *,
        chat_id: int,
        user_id: int | None,
    ) -> Conversation:
        conversation = await session.get(Conversation, chat_id)
        if conversation is None:
            conversation = Conversation(
                chat_id=chat_id,
                user_id=user_id,
                history_json=[],
            )
            session.add(conversation)
        else:
            conversation.user_id = user_id
            conversation.updated_at = datetime.now(UTC)

        await session.flush()
        return conversation

    async def load_history(
        self,
        session: AsyncSession,
        *,
        chat_id: int,
        user_data: TelegramUserData | None,
    ) -> list[dict[str, Any]]:
        user = await self.upsert_user(session, user_data)
        conversation = await self.get_or_create_conversation(
            session,
            chat_id=chat_id,
            user_id=user.telegram_id if user else None,
        )
        return conversation.history_json or []

    async def save_history(
        self,
        session: AsyncSession,
        *,
        chat_id: int,
        user_data: TelegramUserData | None,
        history_json: list[dict[str, Any]],
    ) -> None:
        user = await self.upsert_user(session, user_data)
        conversation = await self.get_or_create_conversation(
            session,
            chat_id=chat_id,
            user_id=user.telegram_id if user else None,
        )
        conversation.history_json = history_json
        conversation.updated_at = datetime.now(UTC)
        await session.flush()

    async def reset_history(self, session: AsyncSession, *, chat_id: int) -> None:
        conversation = await session.get(Conversation, chat_id)
        if conversation is None:
            return
        conversation.history_json = []
        conversation.updated_at = datetime.now(UTC)
        await session.flush()
