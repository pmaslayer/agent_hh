from __future__ import annotations

from pathlib import Path

import pytest
from src.agents.hh.reports.response_report import (
    HhResponseItem,
    HhResponseRunResult,
    render_hh_response_report,
)
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow


def test_hh_response_report_counts_all_source_links_after_early_stop() -> None:
    result = HhResponseRunResult(
        found_count=10,
        items=[
            HhResponseItem("https://hh.ru/vacancy/1", "success", "отклик отправлен"),
            HhResponseItem("https://hh.ru/vacancy/4", "already_responded", "Уже отправлен"),
            HhResponseItem("https://hh.ru/vacancy/2", "skipped", "HH требует ручной шаг"),
            HhResponseItem("https://hh.ru/vacancy/3", "error", "ошибка страницы"),
        ],
        stop_reason="HH просит ручную проверку.",
    )

    report = render_hh_response_report(result)

    assert "- Успешно: 1 из 10 (10%)" in report
    assert "- Обработано: 4 из 10" in report
    assert "- Отклик уже был отправлен: 1" in report
    assert "- Пропущено: 1" in report
    assert "- Ошибок: 1" in report
    assert "- Причина завершения: HH просит ручную проверку." in report
    assert "https://hh.ru/vacancy/2: HH требует ручной шаг" in report
    assert "https://hh.ru/vacancy/3: ошибка страницы" in report
    assert "https://hh.ru/vacancy/4" not in report


def test_hh_response_report_handles_empty_source() -> None:
    report = render_hh_response_report(
        HhResponseRunResult(found_count=0, stop_reason="В отчёте нет ссылок на вакансии.")
    )

    assert "- Успешно: 0 из 0 (0%)" in report
    assert "- Обработано: 0 из 0" in report
    assert "- Причина завершения: В отчёте нет ссылок на вакансии." in report


def test_hh_response_report_handles_missing_question_text() -> None:
    item = HhResponseItem(
        "https://hh.ru/vacancy/1",
        "skipped",
        "Нет подтверждённого ответа.",
        uncovered_questions=(None,),  # type: ignore[arg-type]
    )

    report = render_hh_response_report(HhResponseRunResult(found_count=1, items=[item]))

    assert "вопрос без текста" in report


@pytest.mark.asyncio
async def test_hh_response_workflow_reports_empty_file_without_opening_browser(
    tmp_path: Path,
) -> None:
    report_path = tmp_path / "empty.md"
    report_path.write_text("Нет вакансий", encoding="utf-8")

    class BrowserRunner:
        async def run_with_hh_page(self, callback: object) -> str:
            raise AssertionError("Браузер не нужен для пустого отчёта")

    workflow = HhVacancyResponseWorkflow(browser_runner=BrowserRunner())  # type: ignore[arg-type]

    report = await workflow.run(str(report_path))

    assert "- Успешно: 0 из 0 (0%)" in report
    assert "- Причина завершения: В отчёте нет ссылок на вакансии." in report
