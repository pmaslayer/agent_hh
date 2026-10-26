from __future__ import annotations

from pathlib import Path

import pytest
from src.agents.hh.response.answer_bank import load_hh_answer_bank
from src.bot.memory_bank import MemoryQuestionBank


@pytest.mark.asyncio
async def test_questions_are_deduplicated_and_answer_persisted(tmp_path: Path) -> None:
    log_path = tmp_path / "questions.md"
    log_path.write_text(
        "### question one\n\nWhy Python?\n\n### another form\n\n why   python? \n\n"
        "### third\n\nWhy Go?\n",
        encoding="utf-8",
    )
    state_path = tmp_path / "state.json"
    bank_path = tmp_path / "hh-answers.md"
    bank = MemoryQuestionBank(log_path=log_path, state_path=state_path)

    pending = await bank.pending()
    assert [question.text for question in pending] == ["Why Python?", "Why Go?"]
    await bank.register_prompt(chat_id=1, message_id=10, questions=pending)

    saved = await bank.answer_prompt(
        chat_id=1,
        message_id=10,
        text="1. I use Python daily.\nFor automation too.",
        answer_bank_path=bank_path,
    )

    assert saved == 1
    entries = load_hh_answer_bank(bank_path)
    assert [(entry.title, entry.answer) for entry in entries] == [
        ("Why Python?", "I use Python daily.\nFor automation too.")
    ]
    assert [question.text for question in await bank.pending()] == ["Why Go?"]


@pytest.mark.asyncio
async def test_invalid_answer_does_not_close_question(tmp_path: Path) -> None:
    log_path = tmp_path / "questions.md"
    log_path.write_text("### question\n\nWhy Python?\n", encoding="utf-8")
    bank = MemoryQuestionBank(log_path=log_path, state_path=tmp_path / "state.json")
    pending = await bank.pending()
    await bank.register_prompt(chat_id=1, message_id=11, questions=pending)

    result = await bank.answer_prompt(
        chat_id=1,
        message_id=11,
        text="my answer without a number",
        answer_bank_path=tmp_path / "answers.md",
    )

    assert result == 0
    assert await bank.pending() == pending


@pytest.mark.asyncio
async def test_prompted_questions_are_not_sent_again_to_same_chat(tmp_path: Path) -> None:
    log_path = tmp_path / "questions.md"
    log_path.write_text("### question one\n\nWhy Python?\n", encoding="utf-8")
    bank = MemoryQuestionBank(log_path=log_path, state_path=tmp_path / "state.json")

    pending = await bank.pending(chat_id=7)
    await bank.register_prompt(chat_id=7, message_id=10, questions=pending)

    assert await bank.pending(chat_id=7) == []
    assert await bank.pending(chat_id=8) == pending


@pytest.mark.asyncio
async def test_new_questions_are_combined_with_older_unanswered_ones(tmp_path: Path) -> None:
    log_path = tmp_path / "questions.md"
    log_path.write_text("### first\n\nWhy Python?\n", encoding="utf-8")
    bank = MemoryQuestionBank(log_path=log_path, state_path=tmp_path / "state.json")

    pending = await bank.pending(chat_id=7)
    await bank.register_prompt(chat_id=7, message_id=10, questions=pending)
    log_path.write_text("### first\n\nWhy Python?\n\n### second\n\nWhy Go?\n", encoding="utf-8")

    assert [question.text for question in await bank.pending(chat_id=7)] == [
        "Why Python?",
        "Why Go?",
    ]
