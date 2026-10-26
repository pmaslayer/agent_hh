# ruff: noqa: E501
from __future__ import annotations

from pathlib import Path

import pytest
from src.agents.hh.response.cover_letter import HhCoverLetter
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow
from src.agents.hh.shared.models import HhCollectionPolicy

from tests.agents.hh_cover_letter_helpers import FakeCoverLetterGenerator
from tests.agents.test_hh_response import FakeResponsePage, FakeResponseRunner

COVER_LETTER_FORM_TEXT = (
    "\u0421\u043e\u043f\u0440\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u044c\u043d\u043e\u0435 "
    "\u043f\u0438\u0441\u044c\u043c\u043e "
    "\u041e\u0442\u043f\u0440\u0430\u0432\u0438\u0442\u044c \u043e\u0442\u043a\u043b\u0438\u043a"
)
COVER_LETTER_LABEL = (
    "\u0421\u043e\u043f\u0440\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u044c\u043d\u043e\u0435 "
    "\u043f\u0438\u0441\u044c\u043c\u043e"
)
RESPONSE_SENT_TEXT = (
    "\u041e\u0442\u043a\u043b\u0438\u043a \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d"
)
MANUAL_RESPONSE_FORM_MARKERS = (
    "\u0412\u044b\u0431\u0435\u0440\u0438\u0442\u0435 \u0440\u0435\u0437\u044e\u043c\u0435",
    "\u041f\u0440\u043e\u0439\u0442\u0438 \u0442\u0435\u0441\u0442",
    "\u0422\u0435\u0441\u0442\u043e\u0432\u043e\u0435 \u0437\u0430\u0434\u0430\u043d\u0438\u0435",
)
COVER_LETTER_FAILURE_TEXT = (
    "\u043d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c "
    "\u0441\u0433\u0435\u043d\u0435\u0440\u0438\u0440\u043e\u0432\u0430\u0442\u044c "
    "\u0441\u043e\u043f\u0440\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u044c\u043d\u043e\u0435 "
    "\u043f\u0438\u0441\u044c\u043c\u043e"
)


class TimeoutThenSuccessCoverLetterGenerator:
    def __init__(self) -> None:
        self.calls = 0

    async def generate(
        self, *, resume_text: str, vacancy_text: str, form_questions: list[str] | None = None
    ) -> HhCoverLetter:
        self.calls += 1
        if self.calls == 1:
            raise TimeoutError
        return HhCoverLetter(text="A concise cover letter.")


@pytest.mark.asyncio
async def test_hh_response_workflow_fills_cover_letter_form_after_click(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    page = FakeResponsePage(
        after_click_text=COVER_LETTER_FORM_TEXT,
        after_confirm_text=RESPONSE_SENT_TEXT,
        clean_vacancy_text="Python backend developer",
    )
    page.visible_selectors.update(
        {
            'textarea[data-qa*="letter"]',
            'button[data-qa="vacancy-response-submit-popup"]',
        }
    )
    generator = FakeCoverLetterGenerator("Cover letter with Python.")
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        cover_letter_generator=generator,
        resume_path=resume,
        collection_policy=HhCollectionPolicy(delay_min_ms=10, delay_max_ms=10),
    )

    result = await workflow.run(str(report))

    assert ("fill", 'textarea[data-qa*="letter"]', "Cover letter with Python.") in page.actions
    assert (
        "click",
        'button[data-qa="vacancy-response-submit-popup"]',
        {"timeout": 12_000},
    ) in page.actions
    assert generator.calls == [("Python developer", "Python backend developer")]
    assert page.actions.count(("wait_for_timeout", 10)) == 8
    assert "- Успешно: 1" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_finds_cover_letter_by_visible_textarea_fallback(
    tmp_path: Path,
) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    page = FakeResponsePage(
        after_click_text=COVER_LETTER_FORM_TEXT,
        after_confirm_text=RESPONSE_SENT_TEXT,
        clean_vacancy_text="Python backend developer",
    )
    page.visible_selectors.update({"textarea", 'button[data-qa="vacancy-response-submit-popup"]'})
    generator = FakeCoverLetterGenerator("Short cover letter")
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        cover_letter_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert ("fill", "textarea", "Short cover letter") in page.actions
    assert "- Успешно: 1" in result


@pytest.mark.asyncio
@pytest.mark.parametrize("marker", MANUAL_RESPONSE_FORM_MARKERS)
async def test_hh_response_workflow_skips_manual_forms_after_click(
    tmp_path: Path,
    marker: str,
) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    page = FakeResponsePage(after_click_text=f"{marker} {COVER_LETTER_LABEL}")
    page.visible_selectors.add('textarea[data-qa*="letter"]')
    generator = FakeCoverLetterGenerator("Cover letter should not be generated")
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        cover_letter_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert "- Пропущено: 1" in result
    assert generator.calls == []
    assert not any(action[0] == "fill" for action in page.actions)


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_when_cover_letter_generation_fails(
    tmp_path: Path,
) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    page = FakeResponsePage(
        after_click_text=COVER_LETTER_FORM_TEXT,
        clean_vacancy_text="Python backend developer",
    )
    page.visible_selectors.update(
        {
            'textarea[data-qa*="letter"]',
            'button[data-qa="vacancy-response-submit-popup"]',
        }
    )
    generator = FakeCoverLetterGenerator(RuntimeError("bad llm"))
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        cover_letter_generator=generator,
        resume_path=resume,
        response_debug_enabled=True,
        response_debug_dir=tmp_path / "hh-debug",
    )

    result = await workflow.run(str(report))

    assert COVER_LETTER_FAILURE_TEXT in result
    assert not any(
        action == ("click", 'button[data-qa="vacancy-response-submit-popup"]', {"timeout": 12_000})
        for action in page.actions
    )
    debug_reports = list((tmp_path / "hh-debug" / "responses").glob("*/hh-cover-letter-input.txt"))
    assert len(debug_reports) == 1
    debug_text = debug_reports[0].read_text(encoding="utf-8")
    assert "ошибка генерации (RuntimeError)" in debug_text
    assert "cover_letter_text:" in debug_text


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_unanswered_required_description_question(
    tmp_path: Path,
) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    page = FakeResponsePage(
        after_click_text=COVER_LETTER_FORM_TEXT,
        clean_vacancy_text="Укажите желаемый уровень дохода.",
    )
    page.visible_selectors.update(
        {
            'textarea[data-qa*="letter"]',
            'button[data-qa="vacancy-response-submit-popup"]',
        }
    )
    generator = FakeCoverLetterGenerator(
        HhCoverLetter(
            text="Здравствуйте.",
            unanswered_questions=["Укажите желаемый уровень дохода."],
        )
    )
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        cover_letter_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert "Укажите желаемый уровень дохода." in result
    assert not any(action[0] == "fill" for action in page.actions)
    assert not any(action[0] == "click" and "submit" in action[1] for action in page.actions)


@pytest.mark.asyncio
async def test_hh_response_workflow_retries_cover_letter_once_after_timeout(
    tmp_path: Path,
) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    resume = tmp_path / "resume.md"
    resume.write_text("Python developer", encoding="utf-8")
    page = FakeResponsePage(
        after_click_text=COVER_LETTER_FORM_TEXT,
        after_confirm_text=RESPONSE_SENT_TEXT,
        clean_vacancy_text="Python backend developer",
    )
    page.visible_selectors.update(
        {
            'textarea[data-qa*="letter"]',
            'button[data-qa="vacancy-response-submit-popup"]',
        }
    )
    generator = TimeoutThenSuccessCoverLetterGenerator()
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        cover_letter_generator=generator,
        resume_path=resume,
    )

    result = await workflow.run(str(report))

    assert generator.calls == 2
    assert (
        "fill",
        'textarea[data-qa*="letter"]',
        "A concise cover letter.",
    ) in page.actions
    assert "- \u0423\u0441\u043f\u0435\u0448\u043d\u043e: 1" in result
