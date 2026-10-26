# ruff: noqa: E501
from __future__ import annotations

from collections.abc import Awaitable, Callable

from src.agents.hh.reports.public import resolve_hh_report_path
from src.agents.hh.response.answer_bank import load_hh_answer_bank
from src.agents.hh.response.cover_letter import build_hh_cover_letter_generator
from src.agents.hh.response.interaction.models import build_hh_question_answer_generator
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow
from src.agents.hh.shared.public import collection_policy_from_settings
from src.browser import BrowserRuntimeConfig, PlaywrightBrowserService
from src.config import Settings


async def respond_hh_vacancies_from_file(
    report_path: str,
    *,
    workflow: HhVacancyResponseWorkflow | None = None,
    settings: Settings | None = None,
    on_manual_check: Callable[[str], Awaitable[None]] | None = None,
) -> str:
    """\u041e\u0442\u043a\u043b\u0438\u043a\u043d\u0443\u0442\u044c\u0441\u044f \u043d\u0430 \u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0438 HH.ru \u0438\u0437 \u0441\u043e\u0445\u0440\u0430\u043d\u0451\u043d\u043d\u043e\u0433\u043e markdown-\u043e\u0442\u0447\u0451\u0442\u0430."""
    if settings is not None:
        try:
            report_path = str(
                resolve_hh_report_path(
                    report_path,
                    storage_path=settings.hh_vacancy_storage_path,
                )
            )
        except ValueError as exc:
            return str(exc)
    if workflow is None:
        if settings is None:
            raise RuntimeError(
                "\u0414\u043b\u044f \u0437\u0430\u043f\u0443\u0441\u043a\u0430 HH workflow \u043d\u0443\u0436\u043d\u044b \u043d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0438 \u043f\u0440\u0438\u043b\u043e\u0436\u0435\u043d\u0438\u044f."
            )
        resume_path = settings.hh_resume_path
        if resume_path is None:
            return "\u0414\u043b\u044f \u043f\u043e\u0434\u0433\u043e\u0442\u043e\u0432\u043a\u0438 \u043e\u0442\u043a\u043b\u0438\u043a\u043e\u0432 \u0437\u0430\u0434\u0430\u0439\u0442\u0435 HH_RESUME_PATH \u0438 \u0443\u043a\u0430\u0436\u0438\u0442\u0435 \u043f\u0443\u0442\u044c \u043a \u0444\u0430\u0439\u043b\u0443 \u0440\u0435\u0437\u044e\u043c\u0435."
        if not resume_path.exists():
            return f"\u0424\u0430\u0439\u043b \u0440\u0435\u0437\u044e\u043c\u0435 \u0438\u0437 HH_RESUME_PATH \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d: {resume_path}"
        if not resume_path.is_file():
            return f"\u041f\u0443\u0442\u044c HH_RESUME_PATH \u043d\u0435 \u044f\u0432\u043b\u044f\u0435\u0442\u0441\u044f \u0444\u0430\u0439\u043b\u043e\u043c: {resume_path}"
        if not resume_path.read_text(encoding="utf-8").strip():
            return "\u0414\u043b\u044f \u043f\u043e\u0434\u0433\u043e\u0442\u043e\u0432\u043a\u0438 \u043e\u0442\u043a\u043b\u0438\u043a\u043e\u0432 \u0437\u0430\u0434\u0430\u0439\u0442\u0435 HH_RESUME_PATH \u0438 \u0443\u043a\u0430\u0436\u0438\u0442\u0435 \u043f\u0443\u0442\u044c \u043a \u0444\u0430\u0439\u043b\u0443 \u0440\u0435\u0437\u044e\u043c\u0435."

        browser_service = PlaywrightBrowserService(BrowserRuntimeConfig.from_settings(settings))
        workflow = HhVacancyResponseWorkflow(
            browser_runner=browser_service,
            response_debug_enabled=settings.hh_parse_debug_enabled,
            response_debug_dir=settings.hh_parse_debug_path,
            collection_policy=collection_policy_from_settings(settings),
            cover_letter_generator=build_hh_cover_letter_generator(settings),
            question_answer_generator=build_hh_question_answer_generator(
                settings,
                answer_bank=load_hh_answer_bank(settings.hh_answers_bank_path),
            ),
            resume_path=resume_path,
            on_manual_check=on_manual_check,
        )
    return await workflow.run(report_path)
