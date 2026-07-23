from __future__ import annotations

import pytest
from src.agents.hh.response_question_controls import find_question_text_fields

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
