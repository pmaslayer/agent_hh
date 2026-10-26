# ruff: noqa: E501
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.agents.hh.shared.public import find_visible_locator_by_selectors, is_visible

_QUESTION_SELECTORS = ('[data-qa="task-question"]',)
_TASK_BODY_SELECTOR = '[data-qa="task-body"]'
_RADIO_INPUT_SELECTOR = 'input[type="radio"]'
_CHECKBOX_INPUT_SELECTOR = 'input[type="checkbox"]'
_UNSUPPORTED_RADIO_SELECTORS = ('[data-qa*="task"] input[type="radio"]',)
_UNSUPPORTED_CHECKBOX_SELECTORS = (
    '[data-qa*="task"] input[type="checkbox"]',
    'input[type="checkbox"][required]',
)
_RADIO_OPTION_TEXT_SELECTOR = '[data-qa="cell-text-content"]'
_TEXT_FIELD_SELECTORS = (
    'textarea[name^="task_"][name$="_text"]',
    'input[name^="task_"][name$="_text"][type="text"]',
    'input[name^="task_"][name$="_text"]:not([type])',
)
_FALLBACK_TEXT_FIELD_SELECTORS = (
    '[data-qa*="task"] textarea',
    '[data-qa*="task"] input[type="text"]',
    'textarea[data-qa*="task"]',
    'input[data-qa*="task"][type="text"]',
)
_UNSUPPORTED_REQUIRED_SELECTORS = (
    'input[type="file"]',
    '[data-qa*="task"] select',
    "select[required]",
)


@dataclass(frozen=True)
class HhRadioQuestionGroup:
    question: str
    options: list[str]
    option_locators: list[Any]
    input_locators: list[Any] | None = None


HhCheckboxQuestionGroup = HhRadioQuestionGroup


async def find_visible_questions(page: Any) -> list[str]:
    questions: list[str] = []
    for locator in await _visible_locators(page, _QUESTION_SELECTORS):
        text = await _inner_text(locator)
        if text:
            questions.append(text)
    return questions


async def find_question_text_fields(page: Any) -> list[Any]:
    fields = await _find_question_text_fields(
        page,
        _TEXT_FIELD_SELECTORS,
        require_visible=True,
    )
    if fields:
        return fields

    return await _find_question_text_fields(
        page,
        _FALLBACK_TEXT_FIELD_SELECTORS,
        require_visible=True,
    )


async def find_exact_question_text_fields_without_visibility(page: Any) -> list[Any]:
    for selector in _TEXT_FIELD_SELECTORS:
        fields = await _find_question_text_fields(
            page,
            (selector,),
            require_visible=False,
        )
        if fields:
            return fields
    return []


async def find_visible_question_text_fields(page: Any) -> list[Any]:
    return await find_question_text_fields(page)


async def find_question_text_field_groups(page: Any) -> dict[str, list[Any]]:
    groups: dict[str, list[Any]] = {}
    try:
        bodies = page.locator(_TASK_BODY_SELECTOR)
    except Exception:  # noqa: BLE001
        return groups
    for index in range(await _locator_count(bodies)):
        body = bodies.nth(index) if hasattr(bodies, "nth") else bodies
        if not await is_visible(body):
            continue
        question = await _first_inner_text(body, _QUESTION_SELECTORS)
        if not question:
            continue
        fields = await find_question_text_fields(body)
        if fields:
            key = " ".join(question.casefold().split())
            groups.setdefault(key, []).extend(fields)
    return groups


async def _find_question_text_fields(
    page: Any,
    selectors: tuple[str, ...],
    *,
    require_visible: bool,
) -> list[Any]:
    fields: list[Any] = []
    seen: set[str] = set()
    for selector in selectors:
        try:
            locator = page.locator(selector)
        except Exception:  # noqa: BLE001
            continue
        count = await _locator_count(locator)
        for index in range(count):
            candidate = locator.nth(index) if hasattr(locator, "nth") else locator
            if require_visible and not await is_visible(candidate):
                continue
            key = str(getattr(candidate, "action_selector", f"{selector}::{index}"))
            if key in seen:
                continue
            seen.add(key)
            fields.append(candidate)
    return fields


async def find_radio_question_groups(page: Any) -> list[HhRadioQuestionGroup]:
    return await _find_option_question_groups(page, _RADIO_INPUT_SELECTOR)


async def find_checkbox_question_groups(page: Any) -> list[HhCheckboxQuestionGroup]:
    return await _find_option_question_groups(page, _CHECKBOX_INPUT_SELECTOR)


async def _find_option_question_groups(page: Any, selector: str) -> list[HhRadioQuestionGroup]:
    groups: list[HhRadioQuestionGroup] = []
    try:
        bodies = page.locator(_TASK_BODY_SELECTOR)
    except Exception:  # noqa: BLE001
        return groups
    body_count = await _locator_count(bodies)
    for index in range(body_count):
        body = bodies.nth(index) if hasattr(bodies, "nth") else bodies
        if not await is_visible(body):
            continue
        question = await _first_inner_text(body, _QUESTION_SELECTORS)
        if not question:
            continue
        options = await _options_for_body(body, selector)
        if options:
            groups.append(
                HhRadioQuestionGroup(
                    question=question,
                    options=[option for option, _, _ in options],
                    option_locators=[locator for _, locator, _ in options],
                    input_locators=[input_locator for _, _, input_locator in options],
                )
            )
    return groups


async def _radio_options_for_body(body: Any) -> list[tuple[str, Any, Any]]:
    return await _options_for_body(body, _RADIO_INPUT_SELECTOR)


async def _options_for_body(body: Any, input_selector: str) -> list[tuple[str, Any, Any]]:
    try:
        inputs = body.locator(input_selector)
        option_texts = body.locator(_RADIO_OPTION_TEXT_SELECTOR)
    except Exception:  # noqa: BLE001
        return []
    input_count = await _locator_count(inputs)
    text_count = await _locator_count(option_texts)
    count = min(input_count, text_count)
    options: list[tuple[str, Any, Any]] = []
    for index in range(count):
        option_locator = option_texts.nth(index) if hasattr(option_texts, "nth") else option_texts
        input_locator = inputs.nth(index) if hasattr(inputs, "nth") else inputs
        if not await is_visible(option_locator):
            continue
        option_text = await _inner_text(option_locator)
        if option_text:
            options.append((option_text, option_locator, input_locator))
    return options


async def _first_inner_text(locator: Any, selectors: tuple[str, ...]) -> str:
    child_locator_method = getattr(locator, "locator", None)
    if child_locator_method is None:
        return ""
    for selector in selectors:
        try:
            child = child_locator_method(selector)
        except Exception:  # noqa: BLE001
            continue
        count = await _locator_count(child)
        for index in range(count):
            candidate = child.nth(index) if hasattr(child, "nth") else child
            if await is_visible(candidate):
                text = await _inner_text(candidate)
                if text:
                    return text
    return ""


def _format_radio_question(
    group: HhRadioQuestionGroup, *, question_id: str = "", field_type: str = "radio"
) -> dict[str, Any]:
    return {
        "question_id": question_id,
        "question": group.question,
        "field_type": field_type,
        "options": list(group.options),
    }


async def set_checkbox_group_selection(
    *,
    page: Any,
    group: HhRadioQuestionGroup,
    selected_ids: set[int],
    behavior: Any,
    timeout_ms: int,
) -> None:
    input_locators = group.input_locators
    if input_locators is None or len(input_locators) != len(group.option_locators):
        raise ValueError("checkbox option controls could not be paired")
    for option_locator, input_locator in zip(group.option_locators, input_locators, strict=True):
        is_checked = getattr(input_locator, "is_checked", None)
        if is_checked is None:
            raise ValueError("checkbox state could not be read")
        current = bool(await is_checked())
        if current != (id(option_locator) in selected_ids):
            await behavior.click(page, option_locator, timeout_ms)


def _matching_option_locator(group: HhRadioQuestionGroup, answer: str) -> Any | None:
    normalized_answer = _normalize_option_text(answer)
    matches = [
        locator
        for option, locator in zip(group.options, group.option_locators, strict=True)
        if _normalize_option_text(option) == normalized_answer
    ]
    return matches[0] if len(matches) == 1 else None


def _normalize_option_text(value: str) -> str:
    return " ".join(value.strip().casefold().split())


async def has_visible_radio_question_controls(page: Any) -> bool:
    locator, _ = await find_visible_locator_by_selectors(page, _UNSUPPORTED_RADIO_SELECTORS)
    return locator is not None


async def has_visible_checkbox_question_controls(page: Any) -> bool:
    locator, _ = await find_visible_locator_by_selectors(page, _UNSUPPORTED_CHECKBOX_SELECTORS)
    return locator is not None


async def has_unsupported_required_question_controls(page: Any) -> bool:
    return bool(await find_unsupported_required_question_controls(page))


async def find_unsupported_required_question_controls(page: Any) -> list[str]:
    found: list[str] = []
    locator, _ = await find_visible_locator_by_selectors(page, _UNSUPPORTED_REQUIRED_SELECTORS)
    if locator is not None:
        for selector in _UNSUPPORTED_REQUIRED_SELECTORS:
            count, visible_count = await _selector_counts(page, selector)
            if count and visible_count:
                label = "загрузка файла" if selector == 'input[type="file"]' else "список выбора"
                if label not in found:
                    found.append(label)
    return found


async def _visible_locators(page: Any, selectors: tuple[str, ...]) -> list[Any]:
    result: list[Any] = []
    for selector in selectors:
        try:
            locator = page.locator(selector)
        except Exception:  # noqa: BLE001
            continue
        count = await _locator_count(locator)
        for index in range(count):
            candidate = locator.nth(index) if hasattr(locator, "nth") else locator
            if await is_visible(candidate):
                result.append(candidate)
    return result


async def build_question_field_diagnostics(page: Any) -> list[str]:
    details: list[str] = []
    for group_name, selectors in (
        ("questions", _QUESTION_SELECTORS),
        ("exact_text_fields", _TEXT_FIELD_SELECTORS),
        ("fallback_text_fields", _FALLBACK_TEXT_FIELD_SELECTORS),
        (
            "radio_questions",
            (_TASK_BODY_SELECTOR, _RADIO_INPUT_SELECTOR, _RADIO_OPTION_TEXT_SELECTOR),
        ),
        ("orphan_radio_controls", _UNSUPPORTED_RADIO_SELECTORS),
        ("orphan_checkbox_controls", _UNSUPPORTED_CHECKBOX_SELECTORS),
        ("unsupported_controls", _UNSUPPORTED_REQUIRED_SELECTORS),
    ):
        for selector in selectors:
            count, visible_count = await _selector_counts(page, selector)
            details.append(
                f"{group_name}: selector={selector}; count={count}; visible={visible_count}"
            )
    return details


async def _selector_counts(page: Any, selector: str) -> tuple[int, int]:
    try:
        locator = page.locator(selector)
    except Exception:  # noqa: BLE001
        return 0, 0
    count = await _locator_count(locator)
    visible_count = 0
    for index in range(count):
        candidate = locator.nth(index) if hasattr(locator, "nth") else locator
        if await is_visible(candidate):
            visible_count += 1
    return count, visible_count


async def _locator_count(locator: Any) -> int:
    count_method = getattr(locator, "count", None)
    if count_method is None:
        return 1
    try:
        count = await count_method()
    except Exception:  # noqa: BLE001
        return 1
    return count if isinstance(count, int) and count > 0 else 0


async def _inner_text(locator: Any) -> str:
    inner_text = getattr(locator, "inner_text", None)
    if inner_text is None:
        return ""
    try:
        text = await inner_text(timeout=5_000)
    except TypeError:
        text = await inner_text()
    except Exception:  # noqa: BLE001
        return ""
    return " ".join(text.split())
