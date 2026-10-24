from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.types import BotCommand

from src.agents import AgentReplyService, build_agent
from src.bot import router as bot_router
from src.config import load_settings
from src.conversations import ConversationService
from src.database import create_database_engine, create_session_maker, dispose_database_engine
from src.observability import configure_langfuse


async def run_bot() -> None:
    settings = load_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    configure_langfuse(settings)

    engine = create_database_engine(settings)
    session_maker = create_session_maker(engine)
    conversation_service = ConversationService(session_maker)
    agent = build_agent(settings)
    reply_service = AgentReplyService(
        agent=agent,
        conversations=conversation_service,
        max_history_messages=settings.max_history_messages,
        request_timeout_seconds=settings.agent_request_timeout_seconds,
    )
    session = (
        AiohttpSession(proxy=settings.telegram_proxy_url) if settings.telegram_proxy_url else None
    )
    bot = Bot(token=settings.telegram_bot_token.get_secret_value(), session=session)
    dispatcher = Dispatcher(reply_service=reply_service, settings=settings)
    dispatcher.include_router(bot_router)

    try:
        async with agent:
            await bot.delete_webhook(drop_pending_updates=True)
            try:
                await bot.set_my_commands(
                    [
                        BotCommand(command="start", description="Начать работу"),
                        BotCommand(
                            command="start_questions",
                            description="Показать вопросы для банка ответов",
                        ),
                        BotCommand(command="help", description="Помощь"),
                        BotCommand(command="reset", description="Очистить память чата"),
                        BotCommand(
                            command="clear_questions",
                            description="Очистить журнал вопросов HH",
                        ),
                    ]
                )
            except Exception:  # noqa: BLE001
                logging.getLogger(__name__).exception(
                    "Не удалось обновить меню команд Telegram; запускаю бота без обновления меню."
                )
            await dispatcher.start_polling(bot)
    finally:
        await dispose_database_engine(engine)


def main() -> None:
    asyncio.run(run_bot())


if __name__ == "__main__":
    main()
