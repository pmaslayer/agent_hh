from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from src.agents import AgentReplyError, AgentReplyService, AgentRequest
from src.bot.utils import answer_long_message
from src.common import TelegramUserData
from src.config import Settings

logger = logging.getLogger(__name__)
router = Router(name=__name__)


@router.message(CommandStart())
async def handle_start(message: Message) -> None:
    await message.answer(
        "Привет. Я AI-ассистент. Напишите вопрос обычным сообщением.\n\n"
        "Команда /reset очистит память этого чата."
    )


@router.message(Command("reset"))
async def handle_reset(message: Message, reply_service: AgentReplyService) -> None:
    await reply_service.reset(message.chat.id)
    await message.answer("Память этого чата очищена.")


@router.message(F.text)
async def handle_text(
    message: Message,
    reply_service: AgentReplyService,
    settings: Settings,
) -> None:
    text = (message.text or "").strip()
    if not text:
        await message.answer("Пришлите текстовое сообщение.")
        return

    await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)

    try:
        reply = await reply_service.answer(
            AgentRequest(
                chat_id=message.chat.id,
                user=_build_user_data(message),
                text=text,
            )
        )
    except AgentReplyError:
        logger.exception("Ошибка при генерации ответа агента.")
        await message.answer("Не смог получить ответ от модели. Попробуйте ещё раз.")
        return

    await answer_long_message(
        message,
        reply.text,
        chunk_size=settings.telegram_message_chunk_size,
    )


@router.message()
async def handle_unsupported_message(message: Message) -> None:
    await message.answer("Пока я понимаю только текстовые сообщения.")


def _build_user_data(message: Message) -> TelegramUserData | None:
    if message.from_user is None:
        return None
    return TelegramUserData(
        telegram_id=message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
        last_name=message.from_user.last_name,
    )
