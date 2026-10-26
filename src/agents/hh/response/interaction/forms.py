# ruff: noqa: E501
from __future__ import annotations

from pathlib import Path
from typing import Any

from src.agents.hh.reports.public import HhResponseItem
from src.agents.hh.response.interaction.checkbox import fill_checkbox_question_form
from src.agents.hh.response.interaction.helpers import (
    QUESTION_ANSWER_FAILURE_REASON,
    UNSUPPORTED_QUESTION_FORM_REASON,
    _answer_id_mismatch_reason,
    _answers_by_id,
    _answers_match_questions,
    _field_mismatch_reason,
    _first_unanswered_reason,
    _generator_answer_bank_path,
    _question_generation_failure_reason,
    _uncovered_questions,
)
from src.agents.hh.response.interaction.log import record_hh_response_questions
from src.agents.hh.response.interaction.models import HhQuestionAnswerGenerator
from src.agents.hh.response.interaction.option_forms import (
    fill_mixed_question_form as _fill_mixed_question_form,
)
from src.agents.hh.response.interaction.option_forms import (
    fill_radio_question_form as _fill_radio_question_form,
)
from src.agents.hh.response.interaction.option_forms import (
    save_question_debug as _save_question_debug,
)
from src.agents.hh.response.interaction.question_controls import (
    build_question_field_diagnostics,
    find_checkbox_question_groups,
    find_exact_question_text_fields_without_visibility,
    find_question_text_fields,
    find_radio_question_groups,
    find_unsupported_required_question_controls,
    find_visible_questions,
    has_visible_checkbox_question_controls,
    has_visible_radio_question_controls,
)
from src.agents.hh.shared.public import HhCollectionPolicy
from src.browser.human_behavior import HumanBehavior


async def fill_question_answer_form(
    *,
    page: Any,
    url: str,
    resume_text: str | None,
    vacancy_text: str | None,
    question_answer_generator: HhQuestionAnswerGenerator | None,
    debug_dir: Path | None,
    collection_policy: HhCollectionPolicy | None = None,
    timeout_ms: int = 30_000,
) -> HhResponseItem | None:
    questions = await find_visible_questions(page)
    if not questions:
        return None

    fields = await find_question_text_fields(page)
    if len(fields) != len(questions):
        exact_fields = await find_exact_question_text_fields_without_visibility(page)
        if len(exact_fields) == len(questions):
            fields = exact_fields
    radio_groups = await find_radio_question_groups(page)
    checkbox_groups = await find_checkbox_question_groups(page)
    await record_hh_response_questions(
        url=url,
        questions=questions,
        text_field_count=len(fields),
        radio_groups=radio_groups,
        checkbox_groups=checkbox_groups,
    )
    has_radio_questions = bool(radio_groups)
    has_text_questions = bool(fields)
    if not has_radio_questions and await has_visible_radio_question_controls(page):
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=UNSUPPORTED_QUESTION_FORM_REASON,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", UNSUPPORTED_QUESTION_FORM_REASON)
    if not checkbox_groups and await has_visible_checkbox_question_controls(page):
        reason = f"{UNSUPPORTED_QUESTION_FORM_REASON}: не удалось связать флажок с вопросом"
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)
    unsupported_controls = await find_unsupported_required_question_controls(page)
    if unsupported_controls:
        reason = f"{UNSUPPORTED_QUESTION_FORM_REASON}: {', '.join(unsupported_controls)}"
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)
    if (has_radio_questions or checkbox_groups) and has_text_questions:
        return await _fill_mixed_question_form(
            page=page,
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            question_answer_generator=question_answer_generator,
            debug_dir=debug_dir,
            questions=questions,
            fields=fields,
            radio_groups=radio_groups,
            checkbox_groups=checkbox_groups,
            collection_policy=collection_policy or HhCollectionPolicy(),
            timeout_ms=timeout_ms,
        )
    if checkbox_groups and not radio_groups and not has_text_questions:
        if len(checkbox_groups) != len(questions):
            reason = _field_mismatch_reason(
                len(questions), len(fields), len(radio_groups), len(checkbox_groups)
            )
            return HhResponseItem(url, "skipped", reason)
        return await fill_checkbox_question_form(
            page=page,
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            question_answer_generator=question_answer_generator,
            debug_dir=debug_dir,
            groups=checkbox_groups,
            collection_policy=collection_policy or HhCollectionPolicy(),
            timeout_ms=timeout_ms,
        )
    if has_radio_questions:
        if len(radio_groups) != len(questions):
            reason = _field_mismatch_reason(
                len(questions), len(fields), len(radio_groups), len(checkbox_groups)
            )
            await _save_question_debug(
                url=url,
                resume_text=resume_text,
                vacancy_text=vacancy_text,
                questions=questions,
                answers=None,
                reason=reason,
                debug_dir=debug_dir,
                details=await build_question_field_diagnostics(page),
            )
            return HhResponseItem(url, "skipped", reason)
        return await _fill_radio_question_form(
            page=page,
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            question_answer_generator=question_answer_generator,
            debug_dir=debug_dir,
            radio_groups=radio_groups,
            collection_policy=collection_policy or HhCollectionPolicy(),
            timeout_ms=timeout_ms,
        )
    if len(questions) != len(fields):
        reason = _field_mismatch_reason(
            len(questions), len(fields), len(radio_groups), len(checkbox_groups)
        )
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)
    if question_answer_generator is None or resume_text is None or vacancy_text is None:
        return HhResponseItem(url, "skipped", QUESTION_ANSWER_FAILURE_REASON)

    try:
        generated = await question_answer_generator.generate(
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
        )
    except Exception as exc:  # noqa: BLE001
        reason = _question_generation_failure_reason(exc)
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=None,
            reason=reason,
            debug_dir=debug_dir,
        )
        return HhResponseItem(url, "skipped", reason)

    if not _answers_match_questions(generated, questions):
        reason = _answer_id_mismatch_reason(generated, len(questions))
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
        )
        return HhResponseItem(url, "skipped", reason)

    if any(not answer.can_answer for answer in generated.answers):
        reason = _first_unanswered_reason(generated) or QUESTION_ANSWER_FAILURE_REASON
        uncovered_questions = _uncovered_questions(generated)
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
            answer_bank_path=_generator_answer_bank_path(question_answer_generator),
        )
        return HhResponseItem(
            url,
            "skipped",
            reason,
            uncovered_questions=tuple(uncovered_questions),
        )
    if not _answers_match_questions(generated, questions):
        reason = "ответы модели не совпали с порядком вопросов формы HH"
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
        )
        return HhResponseItem(url, "skipped", reason)

    try:
        answers_by_id = _answers_by_id(generated)
        for index, field in enumerate(fields, start=1):
            answer = answers_by_id[f"q{index}"]
            await HumanBehavior(collection_policy or HhCollectionPolicy()).fill_text(
                page, field, answer.answer, timeout_ms
            )
    except Exception:  # noqa: BLE001
        reason = "не удалось заполнить одно из текстовых полей формы HH"
        await _save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)
    await _save_question_debug(
        url=url,
        resume_text=resume_text,
        vacancy_text=vacancy_text,
        questions=questions,
        answers=generated,
        reason="\u043e\u0442\u0432\u0435\u0442\u044b \u043d\u0430 \u0432\u043e\u043f\u0440\u043e\u0441\u044b HH \u0441\u0433\u0435\u043d\u0435\u0440\u0438\u0440\u043e\u0432\u0430\u043d\u044b",
        debug_dir=debug_dir,
    )
    return None
