# ruff: noqa: E501
from __future__ import annotations

from pathlib import Path
from typing import Any

from src.agents.hh.reports.public import HhResponseItem
from src.agents.hh.response.interaction.debug import save_hh_question_answer_debug_artifact
from src.agents.hh.response.interaction.helpers import (
    question_debug_details as _question_debug_details,
)
from src.agents.hh.response.interaction.question_controls import (
    HhRadioQuestionGroup,
    _format_radio_question,
    _matching_option_locator,
    build_question_field_diagnostics,
    find_question_text_field_groups,
    set_checkbox_group_selection,
)
from src.agents.hh.shared.public import HhCollectionPolicy
from src.browser.human_behavior import HumanBehavior


async def fill_mixed_question_form(
    *,
    page: Any,
    url: str,
    resume_text: str | None,
    vacancy_text: str | None,
    question_answer_generator: Any,
    debug_dir: Path | None,
    questions: list[str],
    fields: list[Any],
    radio_groups: list[HhRadioQuestionGroup],
    checkbox_groups: list[HhRadioQuestionGroup],
    collection_policy: HhCollectionPolicy,
    timeout_ms: int,
) -> HhResponseItem | None:
    text_fields_by_question = await find_question_text_field_groups(page)
    from src.agents.hh.response.interaction.helpers import (
        QUESTION_ANSWER_FAILURE_REASON,
        QUESTION_OPTION_MISMATCH_REASON,
        QUESTION_TEXT_FIELD_MISMATCH_REASON,
        _answer_id_mismatch_reason,
        _answers_match_questions,
        _field_mismatch_reason,
        _first_unanswered_reason,
        _generator_answer_bank_path,
        _normalize_question,
        _option_mismatch_item,
        _question_generation_failure_reason,
        _uncovered_questions,
    )

    groups_by_question: dict[str, tuple[str, HhRadioQuestionGroup]] = {}
    ambiguous_questions: set[str] = set()
    for kind, groups in (("radio", radio_groups), ("checkbox", checkbox_groups)):
        for group in groups:
            key = _normalize_question(group.question)
            if key in groups_by_question:
                ambiguous_questions.add(key)
            else:
                groups_by_question[key] = (kind, group)

    question_keys = [_normalize_question(question) for question in questions]
    option_question_keys = [key for key in question_keys if key in groups_by_question]
    text_question_keys = [key for key in question_keys if key not in groups_by_question]
    if (
        ambiguous_questions
        or len(set(question_keys)) != len(question_keys)
        or len(option_question_keys) != len(groups_by_question)
        or any(len(text_fields_by_question.get(key, [])) != 1 for key in text_question_keys)
        or any(key not in text_question_keys for key in text_fields_by_question)
    ):
        reason = _field_mismatch_reason(
            len(questions), len(fields), len(radio_groups), len(checkbox_groups)
        )
        await save_question_debug(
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

    prompt_questions = []
    for index, (key, question) in enumerate(zip(question_keys, questions, strict=True), 1):
        question_id = f"q{index}"
        if key in groups_by_question:
            kind, group = groups_by_question[key]
            prompt_questions.append(
                _format_radio_question(group, question_id=question_id, field_type=kind)
            )
        else:
            prompt_questions.append(
                {
                    "question_id": question_id,
                    "question": question,
                    "field_type": "text",
                    "options": [],
                }
            )
    try:
        generated = await question_answer_generator.generate(
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
        )
    except Exception as exc:  # noqa: BLE001
        reason = _question_generation_failure_reason(exc)
        await save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=None,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)

    if not _answers_match_questions(generated, prompt_questions):
        reason = _answer_id_mismatch_reason(generated, len(questions))
        await save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
        )
        return HhResponseItem(url, "skipped", reason)
    if any(not answer.can_answer for answer in generated.answers):
        reason = _first_unanswered_reason(generated) or QUESTION_ANSWER_FAILURE_REASON
        uncovered_questions = _uncovered_questions(generated)
        await save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
            answer_bank_path=_generator_answer_bank_path(question_answer_generator),
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(
            url, "skipped", reason, uncovered_questions=tuple(uncovered_questions)
        )
    if not _answers_match_questions(generated, prompt_questions):
        reason = "ответы модели не совпали с порядком вопросов формы HH"
        await save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)

    radio_selections: list[tuple[str, Any]] = []
    checkbox_selections: list[tuple[HhRadioQuestionGroup, set[int]]] = []
    text_answers: list[tuple[Any, str]] = []
    answers_by_id = {answer.question_id: answer for answer in generated.answers}
    for index, key in enumerate(question_keys, 1):
        answer = answers_by_id[f"q{index}"]
        if key not in groups_by_question:
            field = text_fields_by_question[key][0]
            text_answers.append((field, answer.answer))
            continue

        kind, group = groups_by_question[key]
        if kind == "radio":
            locator = _matching_option_locator(group, answer.answer)
            if locator is None:
                await save_question_debug(
                    url=url,
                    resume_text=resume_text,
                    vacancy_text=vacancy_text,
                    questions=prompt_questions,
                    answers=generated,
                    reason=QUESTION_OPTION_MISMATCH_REASON,
                    debug_dir=debug_dir,
                    details=[group.question, f"Доступные варианты: {'; '.join(group.options)}"],
                )
                return _option_mismatch_item(url, group)
            radio_selections.append((group.question, locator))
            continue

        locator = _matching_option_locator(group, answer.answer)
        if locator is None:
            await save_question_debug(
                url=url,
                resume_text=resume_text,
                vacancy_text=vacancy_text,
                questions=prompt_questions,
                answers=generated,
                reason=QUESTION_OPTION_MISMATCH_REASON,
                debug_dir=debug_dir,
                details=[group.question, f"Доступные варианты: {'; '.join(group.options)}"],
            )
            return _option_mismatch_item(url, group)
        selected_ids = {id(locator)}
        checkbox_selections.append((group, selected_ids))

    behavior = HumanBehavior(collection_policy)
    try:
        for field, answer in text_answers:
            await behavior.fill_text(page, field, answer, timeout_ms)
        for _, locator in radio_selections:
            await behavior.click(page, locator, timeout_ms)
        for group, selected_ids in checkbox_selections:
            await set_checkbox_group_selection(
                page=page,
                group=group,
                selected_ids=selected_ids,
                behavior=behavior,
                timeout_ms=timeout_ms,
            )
    except Exception:  # noqa: BLE001
        await save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=generated,
            reason=QUESTION_TEXT_FIELD_MISMATCH_REASON,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", QUESTION_TEXT_FIELD_MISMATCH_REASON)

    visible_fields_after_selection = await find_question_text_field_groups(page)
    if any(key in visible_fields_after_selection for key in option_question_keys):
        reason = "Выбранный вариант требует дополнительного текстового ответа; отклик не отправлен"
        await save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
            answer_bank_path=_generator_answer_bank_path(question_answer_generator),
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)

    await save_question_debug(
        url=url,
        resume_text=resume_text,
        vacancy_text=vacancy_text,
        questions=prompt_questions,
        answers=generated,
        reason="ответы на смешанную форму HH заполнены",
        debug_dir=debug_dir,
    )
    return None


async def fill_radio_question_form(
    *,
    page: Any,
    url: str,
    resume_text: str | None,
    vacancy_text: str | None,
    question_answer_generator: Any,
    debug_dir: Path | None,
    radio_groups: list[HhRadioQuestionGroup],
    collection_policy: HhCollectionPolicy,
    timeout_ms: int,
) -> HhResponseItem | None:
    from src.agents.hh.response.interaction.helpers import (
        QUESTION_ANSWER_FAILURE_REASON,
        QUESTION_OPTION_MISMATCH_REASON,
        _answer_id_mismatch_reason,
        _answers_match_questions,
        _first_unanswered_reason,
        _generator_answer_bank_path,
        _option_mismatch_item,
        _question_generation_failure_reason,
        _uncovered_questions,
    )

    if question_answer_generator is None or resume_text is None or vacancy_text is None:
        return HhResponseItem(url, "skipped", QUESTION_ANSWER_FAILURE_REASON)

    prompt_questions = [
        _format_radio_question(group, question_id=f"q{index}")
        for index, group in enumerate(radio_groups, 1)
    ]
    try:
        generated = await question_answer_generator.generate(
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
        )
    except Exception as exc:  # noqa: BLE001
        reason = _question_generation_failure_reason(exc)
        await save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=None,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)

    if not _answers_match_questions(generated, prompt_questions):
        reason = _answer_id_mismatch_reason(generated, len(radio_groups))
        await save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)
    if any(not answer.can_answer for answer in generated.answers):
        reason = _first_unanswered_reason(generated) or QUESTION_ANSWER_FAILURE_REASON
        uncovered_questions = _uncovered_questions(generated)
        await save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
            answer_bank_path=_generator_answer_bank_path(question_answer_generator),
        )
        return HhResponseItem(
            url,
            "skipped",
            reason,
            uncovered_questions=tuple(uncovered_questions),
        )
    if not _answers_match_questions(generated, prompt_questions):
        reason = "ответы модели не совпали с порядком вопросов формы HH"
        await save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=generated,
            reason=reason,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", reason)

    selected_locators: list[Any] = []
    answers_by_id = {answer.question_id: answer for answer in generated.answers}
    for index, group in enumerate(radio_groups, 1):
        answer = answers_by_id[f"q{index}"]
        locator = _matching_option_locator(group, answer.answer)
        if locator is None:
            await save_question_debug(
                url=url,
                resume_text=resume_text,
                vacancy_text=vacancy_text,
                questions=prompt_questions,
                answers=generated,
                reason=QUESTION_OPTION_MISMATCH_REASON,
                debug_dir=debug_dir,
                details=await build_question_field_diagnostics(page),
            )
            return _option_mismatch_item(url, group)
        selected_locators.append(locator)

    try:
        for locator in selected_locators:
            await HumanBehavior(collection_policy).click(page, locator, timeout_ms)
    except Exception:  # noqa: BLE001
        await save_question_debug(
            url=url,
            resume_text=resume_text,
            vacancy_text=vacancy_text,
            questions=prompt_questions,
            answers=generated,
            reason=QUESTION_OPTION_MISMATCH_REASON,
            debug_dir=debug_dir,
            details=await build_question_field_diagnostics(page),
        )
        return HhResponseItem(url, "skipped", QUESTION_OPTION_MISMATCH_REASON)

    await save_question_debug(
        url=url,
        resume_text=resume_text,
        vacancy_text=vacancy_text,
        questions=prompt_questions,
        answers=generated,
        reason="\u043e\u0442\u0432\u0435\u0442\u044b \u043d\u0430 radio-\u0432\u043e\u043f\u0440\u043e\u0441\u044b HH \u0432\u044b\u0431\u0440\u0430\u043d\u044b",
        debug_dir=debug_dir,
        details=await build_question_field_diagnostics(page),
    )
    return None


async def save_question_debug(
    *,
    url: str,
    resume_text: str | None,
    vacancy_text: str | None,
    questions: list[str],
    answers: Any | None,
    reason: str,
    debug_dir: Path | None,
    details: list[str] | None = None,
    answer_bank_path: Path | str | None = None,
) -> None:
    if debug_dir is None:
        return
    await save_hh_question_answer_debug_artifact(
        url=url,
        resume_text=resume_text or "",
        vacancy_text=vacancy_text or "",
        questions=questions,
        answers=[answer.answer for answer in answers.answers] if answers is not None else [],
        reason=reason,
        root_dir=debug_dir,
        details=_question_debug_details(answers, details, answer_bank_path),
    )
