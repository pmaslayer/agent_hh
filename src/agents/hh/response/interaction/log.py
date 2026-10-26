from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from pathlib import Path

from src.agents.hh.response.interaction.question_controls import HhRadioQuestionGroup

logger = logging.getLogger(__name__)
QUESTION_LOG_PATH = Path(__file__).resolve().parents[4] / "logs" / "hh-response-questions.md"


async def record_hh_response_questions(
    *,
    url: str,
    questions: list[str],
    text_field_count: int,
    radio_groups: list[HhRadioQuestionGroup],
    checkbox_groups: list[HhRadioQuestionGroup] | None = None,
) -> None:
    if not questions:
        return

    radio_questions = [group.question for group in radio_groups]
    checkbox_questions = [group.question for group in checkbox_groups or []]
    text_only = text_field_count == len(questions) and not radio_groups and not checkbox_questions
    typed_questions: list[tuple[str, str]] = []
    for question in questions:
        if question in radio_questions:
            question_type = "выбор варианта"
            radio_questions.remove(question)
        elif question in checkbox_questions:
            question_type = "множественный выбор"
            checkbox_questions.remove(question)
        elif text_only:
            question_type = "свободный ответ"
        else:
            question_type = "неопределённый тип"
        normalized_question = " ".join(question.split())
        typed_questions.append((question_type, normalized_question))
    entry = render_hh_response_questions_entry(
        timestamp=datetime.now().astimezone(),
        url=url,
        questions=typed_questions,
    )

    try:
        await asyncio.to_thread(_append_entry, QUESTION_LOG_PATH, entry)
    except OSError:
        logger.exception("Не удалось записать вопросы формы отклика HH в %s", QUESTION_LOG_PATH)


def _append_entry(path: Path, entry: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as log_file:
        prefix = (
            "# Вопросы работодателей при отклике на HH\n\n" if log_file.tell() == 0 else "---\n\n"
        )
        log_file.write(prefix + entry)


def render_hh_response_questions_entry(
    *,
    timestamp: datetime,
    url: str,
    questions: list[tuple[str, str]],
) -> str:
    offset = timestamp.strftime("%z")
    timezone_label = f"UTC{offset[:3]}:{offset[3:]}" if offset else "местное время"
    lines = [
        f"## Форма от {timestamp.strftime('%d.%m.%Y, %H:%M:%S')} ({timezone_label})",
        "",
        f"**Вакансия:** [Открыть на HH]({url})",
        "",
    ]
    for index, (question_type, question) in enumerate(questions, start=1):
        lines.extend([f"### Вопрос {index} · {question_type}", "", question, ""])
    return "\n".join([*lines, ""])
