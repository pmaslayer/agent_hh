from __future__ import annotations

import pytest
from src.agents.hh.response_question_controls import (
    HhRadioQuestionGroup,
    _format_radio_question,
    _matching_option_locator,
    find_question_text_fields,
    set_checkbox_group_selection,
)

TASK_NAME_FIELD_SELECTOR = 'textarea[name^="task_"][name$="_text"]'


class PlaywrightLikeQuestionFieldLocator:
    def __init__(
        self, page: PlaywrightLikeQuestionFieldPage, selector: str, index: int | None = None
    ) -> None:
        self.page = page
        self.selector = selector
        self.index = index

    async def count(self) -> int:
        return self.page.selector_counts.get(self.selector, 0)

    def nth(self, index: int) -> PlaywrightLikeQuestionFieldLocator:
        return PlaywrightLikeQuestionFieldLocator(self.page, self.selector, index)

    async def is_visible(self) -> bool:
        return self.selector in self.page.visible_selectors


class PlaywrightLikeQuestionFieldPage:
    def __init__(self) -> None:
        self.selector_counts = {TASK_NAME_FIELD_SELECTOR: 5}
        self.visible_selectors = {TASK_NAME_FIELD_SELECTOR}

    def locator(self, selector: str) -> PlaywrightLikeQuestionFieldLocator:
        return PlaywrightLikeQuestionFieldLocator(self, selector)


@pytest.mark.asyncio
async def test_find_question_text_fields_keeps_multiple_playwright_locators() -> None:
    page = PlaywrightLikeQuestionFieldPage()

    fields = await find_question_text_fields(page)

    assert len(fields) == 5
    assert [field.index for field in fields] == [0, 1, 2, 3, 4]


@pytest.mark.asyncio
async def test_checkbox_selection_uses_one_option_label() -> None:
    class Input:
        def __init__(self, checked: bool) -> None:
            self.checked = checked

        async def is_checked(self) -> bool:
            return self.checked

    class Label:
        def __init__(self, name: str, input_control: Input) -> None:
            self.name = name
            self.input_control = input_control

    class Behavior:
        async def click(self, page: object, locator: Label, timeout_ms: int) -> None:
            locator.input_control.checked = not locator.input_control.checked

    first_input, second_input = Input(checked=True), Input(checked=False)
    first_label = Label("Office", first_input)
    second_label = Label("Remote", second_input)
    group = HhRadioQuestionGroup(
        question="Work format?",
        options=["Office", "Remote"],
        option_locators=[first_label, second_label],
        input_locators=[first_input, second_input],
    )

    await set_checkbox_group_selection(
        page=object(),
        group=group,
        selected_ids={id(second_label)},
        behavior=Behavior(),
        timeout_ms=1_000,
    )

    assert first_input.checked is False
    assert second_input.checked is True
    formatted = _format_radio_question(group)
    assert (
        "\u043e\u0434\u043d\u043e\u0433\u043e \u0432\u0430\u0440\u0438\u0430\u043d\u0442\u0430"
        in formatted
    )
    assert (
        "\u0432\u0441\u0435 \u043f\u043e\u0434\u0445\u043e\u0434\u044f\u0449\u0438\u0435"
        not in formatted
    )


def test_duplicate_option_labels_are_treated_as_ambiguous() -> None:
    first_option, second_option = object(), object()
    group = HhRadioQuestionGroup(
        question="Select a format",
        options=["Other", "Other"],
        option_locators=[first_option, second_option],
    )

    assert _matching_option_locator(group, "Other") is None
