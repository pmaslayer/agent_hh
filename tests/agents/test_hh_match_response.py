from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from src.agents.hh.response.match import HhVacancyMatchDecision
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow
from src.agents.hh.tool import respond_hh_vacancies_from_file
from src.config import PROJECT_ROOT

from tests.agents.hh_cover_letter_helpers import FakeCoverLetterGenerator
from tests.agents.hh_helpers import make_settings
from tests.agents.test_hh_response import (
    FakeResponsePage,
    FakeResponseRunner,
)


class FakeAnalyzer:
    def __init__(self, decision: HhVacancyMatchDecision | Exception) -> None:
        self.decision = decision
        self.calls: list[tuple[str, str]] = []

    async def analyze(self, *, resume_text: str, vacancy_text: str) -> HhVacancyMatchDecision:
        self.calls.append((resume_text, vacancy_text))
        if isinstance(self.decision, Exception):
            raise self.decision
        return self.decision


def test_settings_reads_hh_resume_path() -> None:
    settings = make_settings(HH_RESUME_PATH="resume.md")

    assert settings.hh_resume_path_value == "resume.md"
    assert settings.hh_resume_path == PROJECT_ROOT / "resume.md"


@pytest.mark.asyncio
async def test_respond_hh_vacancies_requires_resume_before_browser(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")

    class FailingBrowserService:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            raise AssertionError("browser should not be opened")

    monkeypatch.setattr(
        "src.agents.hh.response.tool.PlaywrightBrowserService", FailingBrowserService
    )

    result = await respond_hh_vacancies_from_file(
        str(report),
        settings=make_settings(HH_RESUME_PATH=str(tmp_path / "missing.md")),
    )

    assert "HH_RESUME_PATH" in result
    assert "не найден" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_when_llm_rejects(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    page = FakeResponsePage(text="Sales manager")
    analyzer = FakeAnalyzer(
        HhVacancyMatchDecision(
            respond=False,
            reason="вакансия про продажи, не про разработку",
            confidence=0.9,
        )
    )
    generator = FakeCoverLetterGenerator("Cover letter should not be generated")
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        vacancy_analyzer=analyzer,
        cover_letter_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert generator.calls == []
    assert "- Пропущено: 1" in result
    assert "LLM-анализ: вакансия про продажи, не про разработку" in result
    assert not any(action[0] == "click" for action in page.actions)
    assert analyzer.calls == [("Python developer", "Sales manager")]


@pytest.mark.asyncio
async def test_hh_response_workflow_clicks_when_llm_accepts(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    page = FakeResponsePage(text="Python backend developer")
    analyzer = FakeAnalyzer(
        HhVacancyMatchDecision(respond=True, reason="стек потенциально подходит")
    )
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        vacancy_analyzer=analyzer,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert "- Успешно: 1" in result
    assert ("click", 'a[data-qa="vacancy-response-link-top"]', {"timeout": 12_000}) in page.actions


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_when_llm_fails(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    page = FakeResponsePage(text="Python backend developer")
    analyzer = FakeAnalyzer(RuntimeError("bad llm"))
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        vacancy_analyzer=analyzer,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert "- Пропущено: 1" in result
    assert "не удалось выполнить LLM-анализ" in result
    assert not any(action[0] == "click" for action in page.actions)


@pytest.mark.asyncio
async def test_hh_response_workflow_sends_clean_dom_vacancy_text_to_llm(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    clean_text = (
        "Название: Python backend developer\nКомпания: Example\n\nPython, FastAPI, PostgreSQL"
    )
    page = FakeResponsePage(
        text="Меню HH Откликнуться Python backend developer Похожие вакансии Футер",
        clean_vacancy_text=clean_text,
    )
    analyzer = FakeAnalyzer(HhVacancyMatchDecision(respond=True, reason="подходит"))
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        vacancy_analyzer=analyzer,
        resume_path=resume,
    )

    await workflow.run(str(report))

    assert analyzer.calls == [("Python developer", clean_text)]
    assert "Похожие вакансии" not in analyzer.calls[0][1]
    assert "Футер" not in analyzer.calls[0][1]


@pytest.mark.asyncio
async def test_hh_response_workflow_trims_body_fallback_by_hh_markers(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    body_text = "\n".join(
        [
            "Главное меню HH",
            "Откликнуться",
            "Описание",
            "Python backend developer",
            "FastAPI и PostgreSQL",
            "Задайте вопрос работодателю",
            "Адрес",
            "Похожие вакансии",
            "HeadHunter footer",
        ]
    )
    page = FakeResponsePage(text=body_text)
    analyzer = FakeAnalyzer(HhVacancyMatchDecision(respond=False, reason="test"))
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        vacancy_analyzer=analyzer,
        resume_path=resume,
    )

    await workflow.run(str(report))

    vacancy_text = analyzer.calls[0][1]
    assert vacancy_text == "Описание\nPython backend developer\nFastAPI и PostgreSQL"
    assert "Главное меню HH" not in vacancy_text
    assert "Похожие вакансии" not in vacancy_text
    assert "HeadHunter footer" not in vacancy_text


@pytest.mark.asyncio
async def test_hh_response_workflow_saves_match_debug_only_when_enabled(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer full resume", encoding="utf-8")

    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(FakeResponsePage(text="Sales manager full vacancy")),
        vacancy_analyzer=FakeAnalyzer(
            HhVacancyMatchDecision(respond=False, reason="явно другая роль")
        ),
        resume_path=resume,
    )
    await workflow.run(str(report))
    disabled_debug_files = await asyncio.to_thread(
        lambda: list(tmp_path.glob("hh-debug/responses/*/hh-match-input.txt"))
    )
    assert not disabled_debug_files

    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(
            FakeResponsePage(
                text="Sales manager full vacancy Похожие вакансии HeadHunter footer",
                clean_vacancy_text="Sales manager full vacancy",
            )
        ),
        response_debug_enabled=True,
        response_debug_dir=tmp_path / "hh-debug",
        vacancy_analyzer=FakeAnalyzer(
            HhVacancyMatchDecision(respond=False, reason="явно другая роль")
        ),
        resume_path=resume,
    )
    result = await workflow.run(str(report))

    debug_files = await asyncio.to_thread(
        lambda: list((tmp_path / "hh-debug" / "responses").glob("*/hh-match-input.txt"))
    )
    assert len(debug_files) == 1
    debug_text = debug_files[0].read_text(encoding="utf-8")
    assert "Python developer full resume" in debug_text
    assert "Sales manager full vacancy" in debug_text
    assert "Похожие вакансии" not in debug_text
    assert "HeadHunter footer" not in debug_text
    assert "Debug:" in result
