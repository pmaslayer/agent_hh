from __future__ import annotations

import html
import logging
from collections.abc import AsyncIterator

from aiogram import types as aiogram_types
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message

logger = logging.getLogger(__name__)


def split_text(text: str, chunk_size: int) -> list[str]:
    if len(text) <= chunk_size:
        return [text]

    chunks: list[str] = []
    rest = text
    while len(rest) > chunk_size:
        split_at = rest.rfind("\n", 0, chunk_size)
        if split_at <= 0:
            split_at = rest.rfind(" ", 0, chunk_size)
        if split_at <= 0:
            split_at = chunk_size
        chunks.append(rest[:split_at].strip())
        rest = rest[split_at:].strip()

    if rest:
        chunks.append(rest)
    return chunks


async def iter_text_chunks(text: str, chunk_size: int) -> AsyncIterator[str]:
    for chunk in split_text(text, chunk_size):
        yield chunk


async def answer_long_message(message: Message, text: str, *, chunk_size: int) -> None:
    async for chunk in iter_text_chunks(text, chunk_size):
        await message.answer(chunk)


async def answer_long_rich_message(message: Message, text: str, *, chunk_size: int) -> None:
    input_rich_message = getattr(aiogram_types, "InputRichMessage", None)
    async for chunk in iter_text_chunks(text, chunk_size):
        rich_message = {"html": text_to_rich_html(chunk)}
        if input_rich_message is not None:
            rich_message = input_rich_message(html=rich_message["html"])
        try:
            await message.bot.send_rich_message(
                chat_id=message.chat.id,
                rich_message=rich_message,
                message_thread_id=message.message_thread_id,
            )
        except (AttributeError, TelegramAPIError):
            logger.info("Telegram rich message unavailable, fallback to plain message.")
            await message.answer(chunk)


def text_to_rich_html(text: str) -> str:
    paragraphs = [part.strip() for part in text.split("\n\n") if part.strip()]
    if not paragraphs:
        return "<p></p>"
    return "".join(
        f"<p>{html.escape(paragraph).replace(chr(10), '<br>')}</p>" for paragraph in paragraphs
    )
