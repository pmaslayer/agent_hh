from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class HhAnswerBankEntry:
    title: str
    phrases: tuple[str, ...]
    answer: str


def load_hh_answer_bank(path: Path) -> list[HhAnswerBankEntry]:
    if not path.exists() or not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        return []
    return _parse_hh_answer_bank(text)


def _parse_hh_answer_bank(text: str) -> list[HhAnswerBankEntry]:
    entries: list[HhAnswerBankEntry] = []
    current_title: str | None = None
    current_lines: list[str] = []

    for raw_line in text.splitlines():
        if raw_line.startswith("## "):
            _append_entry(entries, current_title, current_lines)
            current_title = raw_line.removeprefix("## ").strip()
            current_lines = []
            continue
        if current_title is not None:
            current_lines.append(raw_line)

    _append_entry(entries, current_title, current_lines)
    return entries


def _append_entry(
    entries: list[HhAnswerBankEntry],
    title: str | None,
    lines: list[str],
) -> None:
    if not title:
        return

    phrases: list[str] = []
    answer_lines: list[str] = []
    section: str | None = None

    for raw_line in lines:
        stripped = raw_line.strip()
        if stripped == "Фразы:":
            section = "phrases"
            continue
        if stripped == "Ответ:":
            section = "answer"
            continue
        if section == "phrases":
            if stripped.startswith("- "):
                phrase = stripped.removeprefix("- ").strip()
                if phrase:
                    phrases.append(phrase)
            continue
        if section == "answer":
            answer_lines.append(raw_line.rstrip())

    answer = "\n".join(answer_lines).strip()
    if not answer:
        return
    entries.append(HhAnswerBankEntry(title=title, phrases=tuple(phrases), answer=answer))
