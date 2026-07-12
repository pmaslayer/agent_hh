from __future__ import annotations

from src.bot.utils import split_text


def test_split_text_keeps_short_text_as_single_chunk() -> None:
    assert split_text("hello", 10) == ["hello"]


def test_split_text_splits_long_text() -> None:
    chunks = split_text("one two three four", 7)

    assert chunks == ["one", "two", "three", "four"]
    assert all(len(chunk) <= 7 for chunk in chunks)
