from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.agents.hh.policy import find_visible_locator_by_selectors, is_visible

_QUESTION_SELECTORS = ('[data-qa="task-question"]',)
_TASK_BODY_SELECTOR = '[data-qa="task-body"]'
_RADIO_INPUT_SELECTOR = 'input[type="radio"]'
_UNSUPPORTED_RADIO_SELECTORS = ('[data-qa*="task"] input[type="radio"]',)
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
    '[data-qa*="task"] input[type="checkbox"]',
    '[data-qa*="task"] select',
    'input[type="checkbox"][required]',
    "select[required]",
)


@dataclass(frozen=True)
class HhRadioQuestionGroup:
    question: str
    options: list[str]
    option_locators: list[Any]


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
        radio_options = await _radio_options_for_body(body)
        if radio_options:
            groups.append(
                HhRadioQuestionGroup(
                    question=question,
                    options=[option for option, _ in radio_options],
                    option_locators=[locator for _, locator in radio_options],
                )
            )
    return groups


async def _radio_options_for_body(body: Any) -> list[tuple[str, Any]]:
    try:
        inputs = body.locator(_RADIO_INPUT_SELECTOR)
        option_texts = body.locator(_RADIO_OPTION_TEXT_SELECTOR)
    except Exception:  # noqa: BLE001
        return []
    input_count = await _locator_count(inputs)
    text_count = await _locator_count(option_texts)
    count = min(input_count, text_count)
    options: list[tuple[str, Any]] = []
    for index in range(count):
        option_locator = option_texts.nth(index) if hasattr(option_texts, "nth") else option_texts
        if not await is_visible(option_locator):
            continue
        option_text = await _inner_text(option_locator)
        if option_text:
            options.append((option_text, option_locator))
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


def _format_radio_question(group: HhRadioQuestionGroup) -> str:
    return f"{group.question}\n???????? ??????: {', '.join(group.options)}"


def _matching_option_locator(group: HhRadioQuestionGroup, answer: str) -> Any | None:
    normalized_answer = _normalize_option_text(answer)
    for option, locator in zip(group.options, group.option_locators, strict=True):
        if _normalize_option_text(option) == normalized_answer:
            return locator
    return None


def _normalize_option_text(value: str) -> str:
    return " ".join(value.strip().casefold().split())


async def has_visible_radio_question_controls(page: Any) -> bool:
    locator, _ = await find_visible_locator_by_selectors(page, _UNSUPPORTED_RADIO_SELECTORS)
    return locator is not None


async def has_unsupported_required_question_controls(page: Any) -> bool:
    locator, _ = await find_visible_locator_by_selectors(page, _UNSUPPORTED_REQUIRED_SELECTORS)
    return locator is not None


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
