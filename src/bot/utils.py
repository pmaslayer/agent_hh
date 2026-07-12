from __future__ import annotations

from collections.abc import AsyncIterator

from aiogram.types import Message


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
