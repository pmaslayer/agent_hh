from __future__ import annotations

from pathlib import Path
from typing import Any

from src.agents.hh.reports.public import HhResponseItem
from src.agents.hh.response.cover_letter import HhCoverLetterGenerator
from src.agents.hh.response.interaction.debug import save_hh_cover_letter_debug_artifact
from src.agents.hh.response.interaction.question_controls import find_visible_questions
from src.agents.hh.shared.public import HhCollectionPolicy, find_visible_locator_by_selectors
from src.browser.human_behavior import HumanBehavior

COVER_LETTER_FAILURE_REASON = (
    "\u043d\u0435 \u0443\u0434\u0430\u043b\u043e\u0441\u044c "
    "\u0441\u0433\u0435\u043d\u0435\u0440\u0438\u0440\u043e\u0432\u0430\u0442\u044c "
    "\u0441\u043e\u043f\u0440\u043e\u0432\u043e"
    "\u0434\u0438\u0442\u0435\u043b\u044c\u043d\u043e\u0435 "
    "\u043f\u0438\u0441\u044c\u043c\u043e"
)
COVER_LETTER_MARKERS = (
    "\u0441\u043e\u043f\u0440\u043e\u0432\u043e"
    "\u0434\u0438\u0442\u0435\u043b\u044c\u043d\u043e\u0435 "
    "\u043f\u0438\u0441\u044c\u043c\u043e",
)
_COVER_LETTER_SELECTORS = (
    'textarea[data-qa*="vacancy-response"]',
    'textarea[data-qa*="letter"]',
    'textarea[name*="letter"]',
)


async def fill_cover_letter_form(
    *,
    page: Any,
    locator: Any,
    url: str,
    resume_text: str | None,
    vacancy_text: str | None,
    cover_letter_generator: HhCoverLetterGenerator | None,
    debug_dir: Path | None,
    collection_policy: HhCollectionPolicy | None = None,
    timeout_ms: int = 30_000,
) -> HhResponseItem | None:
    if cover_letter_generator is None or resume_text is None or vacancy_text is None:
        return HhResponseItem(url, "skipped", COVER_LETTER_FAILURE_REASON)
    form_questions = await find_visible_questions(page)
    last_error: Exception | None = None
    cover_letter = None
    for attempt in range(2):
        try:
            cover_letter = await cover_letter_generator.generate(
                resume_text=resume_text,
                vacancy_text=vacancy_text,
                form_questions=form_questions,
            )
            break
        except TimeoutError as exc:
            last_error = exc
            if attempt == 0:
                continue
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            break
    else:
        cover_letter = None

    if last_error is not None and cover_letter is None:
        detail = (
            "тайм-аут генерации"
            if isinstance(last_error, TimeoutError)
            else f"ошибка генерации ({type(last_error).__name__})"
        )
        if debug_dir is not None:
            await save_hh_cover_letter_debug_artifact(
                url=url,
                resume_text=resume_text,
                vacancy_text=vacancy_text,
                cover_letter_text="",
                reason=f"{COVER_LETTER_FAILURE_REASON}: {detail}",
                root_dir=debug_dir,
            )
        return HhResponseItem(url, "skipped", f"{COVER_LETTER_FAILURE_REASON}: {detail}")

    if cover_letter is None:
        return HhResponseItem(url, "skipped", COVER_LETTER_FAILURE_REASON)

    if cover_letter.unanswered_questions:
        return HhResponseItem(
            url,
            "skipped",
            "в описании есть обязательный вопрос без подтверждённого ответа",
            uncovered_questions=tuple(cover_letter.unanswered_questions),
        )

    await HumanBehavior(collection_policy or HhCollectionPolicy()).fill_text(
        page, locator, cover_letter.text, timeout_ms
    )
    if debug_dir is not None:
        await save_hh_cover_letter_debug_artifact(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            cover_letter_text=cover_letter.text,
            root_dir=debug_dir,
        )
    return None


async def find_cover_letter_locator(page: Any, page_text: str) -> Any | None:
    locator, _ = await find_visible_locator_by_selectors(page, _COVER_LETTER_SELECTORS)
    if locator is not None:
        return locator
    if not contains_cover_letter_marker(page_text):
        return None
    locator, _ = await find_visible_locator_by_selectors(page, ("textarea",))
    return locator


def contains_cover_letter_marker(text: str) -> bool:
    return any(marker.lower() in text for marker in COVER_LETTER_MARKERS)
