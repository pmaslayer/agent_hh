from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from src.common import TelegramUserData
from src.conversations.service import ConversationService
from src.models import Base


@pytest.mark.asyncio
async def test_conversation_service_saves_loads_and_resets_history() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    service = ConversationService(session_maker)
    user = TelegramUserData(telegram_id=1, username="user")
    history = [{"kind": "request", "parts": []}]

    await service.save_history(chat_id=100, user_data=user, history_json=history)

    assert await service.load_history(chat_id=100, user_data=user) == history

    await service.reset(chat_id=100)

    assert await service.load_history(chat_id=100, user_data=user) == []
    await engine.dispose()
