from __future__ import annotations

from pathlib import Path
from typing import Any

from src.agents.hh.response.interaction.question_controls import (
    HhRadioQuestionGroup,
    _matching_option_locator,
    set_checkbox_group_selection,
)
from src.agents.hh.shared.public import HhCollectionPolicy
from src.browser.human_behavior import HumanBehavior


async def fill_checkbox_question_form(
    *,
    page: Any,
    url: str,
    resume_text: str | None,
    vacancy_text: str | None,
    question_answer_generator: Any,
    debug_dir: Path | None,
    groups: list[HhRadioQuestionGroup],
    collection_policy: HhCollectionPolicy,
    timeout_ms: int,
) -> Any:
    from src.agents.hh.response.interaction.helpers import (
        QUESTION_ANSWER_FAILURE_REASON,
        QUESTION_OPTION_MISMATCH_REASON,
        HhResponseItem,
        _answer_id_mismatch_reason,
        _answers_match_questions,
        _first_unanswered_reason,
        _option_mismatch_item,
        _save_question_debug,
        _uncovered_questions,
    )

    if question_answer_generator is None or resume_text is None or vacancy_text is None:
        return HhResponseItem(url, "skipped", QUESTION_ANSWER_FAILURE_REASON)
    from src.agents.hh.response.interaction.question_controls import _format_radio_question

    prompts = [
        _format_radio_question(group, question_id=f"q{index}", field_type="checkbox")
        for index, group in enumerate(groups, 1)
    ]
    try:
        generated = await question_answer_generator.generate(
            resume_text=resume_text, vacancy_text=vacancy_text, questions=prompts
        )
    except Exception as exc:  # noqa: BLE001
        from src.agents.hh.response.interaction.helpers import _question_generation_failure_reason

        return HhResponseItem(url, "skipped", _question_generation_failure_reason(exc))
    if not _answers_match_questions(generated, prompts):
        return HhResponseItem(url, "skipped", _answer_id_mismatch_reason(generated, len(groups)))
    if any(not a.can_answer for a in generated.answers):
        return HhResponseItem(
            url,
            "skipped",
            _first_unanswered_reason(generated) or QUESTION_ANSWER_FAILURE_REASON,
            uncovered_questions=tuple(_uncovered_questions(generated)),
        )
    if not _answers_match_questions(generated, prompts):
        return HhResponseItem(
            url,
            "skipped",
            "ответы модели не совпали с порядком вопросов формы HH",
        )
    selections: list[set[int]] = []
    answers_by_id = {answer.question_id: answer for answer in generated.answers}
    for index, group in enumerate(groups, 1):
        answer = answers_by_id[f"q{index}"]
        locator = _matching_option_locator(group, answer.answer)
        if locator is None:
            return HhResponseItem(
                url,
                "skipped",
                _option_mismatch_item(url, group).reason,
            )
        selections.append({id(locator)})
    behavior = HumanBehavior(collection_policy)
    try:
        for group, selected in zip(groups, selections, strict=True):
            await set_checkbox_group_selection(
                page=page,
                group=group,
                selected_ids=selected,
                behavior=behavior,
                timeout_ms=timeout_ms,
            )
    except Exception:  # noqa: BLE001
        return HhResponseItem(url, "skipped", QUESTION_OPTION_MISMATCH_REASON)
    await _save_question_debug(
        url=url,
        resume_text=resume_text,
        vacancy_text=vacancy_text,
        questions=prompts,
        answers=generated,
        reason="ответы на вопросы HH с флажками выбраны",
        debug_dir=debug_dir,
    )
    return None
