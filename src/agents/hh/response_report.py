from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class HhResponseItem:
    url: str
    status: Literal["success", "already_responded", "skipped", "error"]
    reason: str
    debug_path: str | None = None
    uncovered_questions: tuple[str, ...] = ()
    debug_details: tuple[str, ...] = ()


@dataclass
class HhResponseRunResult:
    found_count: int
    items: list[HhResponseItem] = field(default_factory=list)
    stop_reason: str | None = None

    @property
    def processed_count(self) -> int:
        return len(self.items)

    @property
    def success_count(self) -> int:
        return sum(1 for item in self.items if item.status == "success")

    @property
    def skipped_count(self) -> int:
        return sum(1 for item in self.items if item.status == "skipped")

    @property
    def already_responded_count(self) -> int:
        return sum(1 for item in self.items if item.status == "already_responded")

    @property
    def error_count(self) -> int:
        return sum(1 for item in self.items if item.status == "error")


def render_hh_response_report(result: HhResponseRunResult) -> str:
    percentage = result.success_count / result.found_count * 100 if result.found_count else 0
    stop_reason = result.stop_reason or "Обработаны все ссылки из отчёта."
    lines = [
        "Готово: обработка откликов HH.ru завершена.",
        f"- Успешно: {result.success_count} из {result.found_count} ({percentage:.0f}%)",
        f"- Обработано: {result.processed_count} из {result.found_count}",
        f"- Отклик уже был отправлен: {result.already_responded_count}",
        f"- Пропущено: {result.skipped_count}",
        f"- Ошибок: {result.error_count}",
        f"- Причина завершения: {stop_reason}",
    ]
    problem_items = [
        item for item in result.items if item.status not in {"success", "already_responded"}
    ]
    if problem_items:
        lines.extend(["", "Проблемные URL:"])
        for item in problem_items:
            line = f"- {item.url}: {item.reason}"
            if item.debug_path is not None:
                line += f". Debug: {item.debug_path}"
            lines.append(line)
            if item.uncovered_questions:
                questions = "; ".join(
                    question or "вопрос без текста" for question in item.uncovered_questions
                )
                lines.append(
                    f"  Не найден ответ ни в резюме, ни в hh-answers.md для вопросов: {questions}"
                )
    return "\n".join(lines)
