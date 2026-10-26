from __future__ import annotations

from pathlib import Path

from src.agents.hh.response.answer_bank import load_hh_answer_bank


def test_load_hh_answer_bank_parses_cards_and_multiline_answers(tmp_path: Path) -> None:
    bank_path = tmp_path / "hh-answers.md"
    bank_path.write_text(
        "\n".join(
            [
                "# Банк ответов",
                "",
                "## GitHub закрытый",
                "",
                "Фразы:",
                "- github",
                "- гитхаб",
                "- ссылка на github",
                "",
                "Ответ:",
                "GitHub закрытый, публичной ссылки нет.",
                "При необходимости могу показать релевантные фрагменты кода.",
                "",
                "## Telegram",
                "",
                "Фразы:",
                "- telegram",
                "",
                "Ответ:",
                "@example",
            ]
        ),
        encoding="utf-8",
    )

    entries = load_hh_answer_bank(bank_path)

    assert len(entries) == 2
    assert entries[0].title == "GitHub закрытый"
    assert entries[0].phrases == ("github", "гитхаб", "ссылка на github")
    assert entries[0].answer == (
        "GitHub закрытый, публичной ссылки нет.\n"
        "При необходимости могу показать релевантные фрагменты кода."
    )
    assert entries[1].title == "Telegram"
    assert entries[1].answer == "@example"


def test_load_hh_answer_bank_returns_empty_for_missing_or_empty_file(tmp_path: Path) -> None:
    assert load_hh_answer_bank(tmp_path / "missing.md") == []

    bank_path = tmp_path / "hh-answers.md"
    bank_path.write_text("", encoding="utf-8")

    assert load_hh_answer_bank(bank_path) == []
