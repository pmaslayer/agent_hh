from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from src.agents import QUESTION_LOG_PATH, load_hh_answer_bank
from src.config import PROJECT_ROOT

logger = logging.getLogger(__name__)
STATE_PATH = PROJECT_ROOT / "logs" / "hh-response-questions-state.json"
_NUMBERED_ANSWER = re.compile(r"^\s*(\d+)[.)]\s*(.*)$")


@dataclass(frozen=True)
class PendingQuestion:
    key: str
    text: str


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def _key(text: str) -> str:
    return hashlib.sha256(_normalize(text).encode("utf-8")).hexdigest()


class MemoryQuestionBank:
    """Связывает вопросы из журнала HH, ответы Telegram и банк ответов."""

    def __init__(
        self, *, log_path: Path = QUESTION_LOG_PATH, state_path: Path = STATE_PATH
    ) -> None:
        self.log_path = log_path
        self.state_path = state_path
        self._lock = asyncio.Lock()

    async def pending(self, *, chat_id: int | None = None) -> list[PendingQuestion]:
        async with self._lock:
            questions = await asyncio.to_thread(_read_questions, self.log_path)
            state = await asyncio.to_thread(_read_state, self.state_path)
            answered = set(state.get("answered", []))
            prompted: set[str] = set()
            if chat_id is not None:
                prompt_prefix = f"{chat_id}:"
                prompts = state.get("prompts", {})
                if isinstance(prompts, dict):
                    for prompt_key, question_keys in prompts.items():
                        if prompt_key.startswith(prompt_prefix) and isinstance(question_keys, list):
                            prompted.update(question_keys)
            pending = [item for item in questions if item.key not in answered]
            # Если появились новые вопросы, повторно предлагаем весь открытый список,
            # чтобы прежние вопросы и новые шли вместе в одной нумерации.
            if chat_id is not None and not any(item.key not in prompted for item in pending):
                return []
            return pending

    async def clear_log(self) -> None:
        """Удаляет журнал вопросов и отменяет связи со старыми напоминаниями."""
        async with self._lock:
            await asyncio.to_thread(self.log_path.unlink, missing_ok=True)
            state = await asyncio.to_thread(_read_state, self.state_path)
            state["prompts"] = {}
            await asyncio.to_thread(_write_state, self.state_path, state)

    async def register_prompt(
        self, *, chat_id: int, message_id: int, questions: list[PendingQuestion]
    ) -> None:
        async with self._lock:
            state = await asyncio.to_thread(_read_state, self.state_path)
            state.setdefault("prompts", {})[f"{chat_id}:{message_id}"] = [
                item.key for item in questions
            ]
            await asyncio.to_thread(_write_state, self.state_path, state)

    async def answer_prompt(
        self, *, chat_id: int, message_id: int, text: str, answer_bank_path: Path
    ) -> int | None:
        parsed = _parse_answers(text)
        async with self._lock:
            state = await asyncio.to_thread(_read_state, self.state_path)
            prompt_key = f"{chat_id}:{message_id}"
            question_keys = state.get("prompts", {}).get(prompt_key)
            if not question_keys:
                return None
            if (
                parsed is None
                or any(
                    not answer.strip() or number < 1 or number > len(question_keys)
                    for number, answer in parsed
                )
                or len({number for number, _ in parsed}) != len(parsed)
            ):
                return 0
            questions = {
                question.key: question
                for question in await asyncio.to_thread(_read_questions, self.log_path)
            }
            entries: list[tuple[str, str]] = []
            answered = set(state.get("answered", []))
            newly_answered: list[str] = []
            for number, answer in parsed:
                question_key = question_keys[number - 1]
                question = questions.get(question_key)
                if question is None or question_key in answered:
                    continue
                entries.append((question.text, answer))
                newly_answered.append(question_key)
            if not entries:
                return -1
            await asyncio.to_thread(_append_answers, answer_bank_path, entries)
            answered.update(newly_answered)
            state["answered"] = sorted(answered)
            await asyncio.to_thread(_write_state, self.state_path, state)
            return len(entries)


def _read_questions(path: Path) -> list[PendingQuestion]:
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    found: dict[str, PendingQuestion] = {}
    active = False
    for line in text.splitlines():
        if line.startswith("### "):
            active = True
            continue
        if line.startswith("## ") or line.startswith("# "):
            active = False
            continue
        question = line.strip()
        if active and question:
            normalized = " ".join(question.split())
            key = _key(normalized)
            found.setdefault(key, PendingQuestion(key, normalized))
            active = False
    return list(found.values())


def _read_state(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"answered": [], "prompts": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.exception("Не удалось прочитать состояние вопросов памяти: %s", path)
        return {"answered": [], "prompts": {}}
    if not isinstance(data, dict):
        return {"answered": [], "prompts": {}}
    data.setdefault("answered", [])
    data.setdefault("prompts", {})
    return data


def _write_state(path: Path, state: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _parse_answers(text: str) -> list[tuple[int, str]] | None:
    matches: list[tuple[int, str]] = []
    current_number: int | None = None
    current_lines: list[str] = []
    for line in text.splitlines():
        match = _NUMBERED_ANSWER.match(line)
        if match:
            if current_number is not None:
                matches.append((current_number, "\n".join(current_lines).strip()))
            current_number = int(match.group(1))
            current_lines = [match.group(2)] if match.group(2) else []
        elif current_number is not None:
            current_lines.append(line)
        elif line.strip():
            return None
    if current_number is not None:
        matches.append((current_number, "\n".join(current_lines).strip()))
    return matches or None


def _append_answers(path: Path, entries: list[tuple[str, str]]) -> None:
    existing = load_hh_answer_bank(path)
    existing_titles = {_normalize(entry.title) for entry in existing}
    new_entries = [
        (question, answer)
        for question, answer in entries
        if _normalize(question) not in existing_titles
    ]
    if not new_entries:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as bank:
        if bank.tell():
            bank.write("\n")
        for question, answer in new_entries:
            title = question.replace("\n", " ").strip()
            bank.write(
                f"\n## {title}\n\n\u0424\u0440\u0430\u0437\u044b:\n- {title}\n\n"
                f"\u041e\u0442\u0432\u0435\u0442:\n{answer.strip()}\n"
            )
