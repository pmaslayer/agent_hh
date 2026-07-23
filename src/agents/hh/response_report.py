from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class HhResponseItem:
    url: str
    status: Literal["success", "skipped", "error"]
    reason: str
    debug_path: str | None = None
    uncovered_questions: tuple[str, ...] = ()


@dataclass
class HhResponseRunResult:
    found_count: int
    items: list[HhResponseItem] = field(default_factory=list)
    stop_reason: str | None = None

    @property
    def success_count(self) -> int:
        return sum(1 for item in self.items if item.status == "success")

    @property
    def skipped_count(self) -> int:
        return sum(1 for item in self.items if item.status == "skipped")

    @property
    def error_count(self) -> int:
        return sum(1 for item in self.items if item.status == "error")


def render_hh_response_report(result: HhResponseRunResult) -> str:
    lines = [
        "Готово: обработка откликов HH.ru завершена.",
        f"- Найдено ссылок: {result.found_count}",
        f"- Успешно: {result.success_count}",
        f"- Пропущено: {result.skipped_count}",
        f"- Ошибок: {result.error_count}",
    ]
    if result.stop_reason is not None:
        lines.append(f"- Остановка: {result.stop_reason}")

    problem_items = [item for item in result.items if item.status != "success"]
    if problem_items:
        lines.extend(["", "Проблемные URL:"])
        for item in problem_items:
            line = f"- {item.url}: {item.reason}"
            if item.debug_path is not None:
                line += f". Debug: {item.debug_path}"
            lines.append(line)
            if item.uncovered_questions:
                questions = "; ".join(item.uncovered_questions)
                lines.append(
                    f"  Не найден ответ ни в резюме, ни в hh-answers.md для вопросов: {questions}"
                )
    return "\n".join(lines)
