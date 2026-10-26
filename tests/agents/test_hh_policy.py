from __future__ import annotations

from typing import Any

import pytest
from src.agents.hh.shared.policy import find_visible_locator_by_selectors
from src.browser.human_behavior import HumanBehavior, HumanBehaviorPolicy


class FakePolicyLocator:
    def __init__(
        self,
        selector: str,
        *,
        visible: bool = True,
        supports_multi: bool = False,
        children: list[FakePolicyLocator] | None = None,
    ) -> None:
        self.selector = selector
        self.visible = visible
        self.supports_multi = supports_multi
        self.children = children or []
        self.actions: list[tuple[Any, ...]] = []

    async def count(self) -> int:
        if not self.supports_multi:
            raise AttributeError("count is not supported")
        return len(self.children)

    def nth(self, index: int) -> FakePolicyLocator:
        return self.children[index]

    def first(self) -> FakePolicyLocator:
        return self

    async def is_visible(self) -> bool:
        self.actions.append(("is_visible", self.selector))
        return self.visible

    async def scroll_into_view_if_needed(self, **kwargs: int) -> None:
        self.actions.append(("scroll_into_view_if_needed", self.selector))

    async def click(self, **kwargs: int) -> None:
        self.actions.append(("click", self.selector, kwargs))


class FakePolicyPage:
    def __init__(self, locators: dict[str, FakePolicyLocator]) -> None:
        self.locators = locators

    def locator(self, selector: str) -> FakePolicyLocator:
        return self.locators[selector]


@pytest.mark.asyncio
async def test_policy_selects_second_visible_locator_and_reports_counts() -> None:
    hidden = FakePolicyLocator("button#hidden", visible=False)
    visible = FakePolicyLocator("button#visible", visible=True)
    root = FakePolicyLocator(
        "button",
        supports_multi=True,
        children=[hidden, visible],
    )
    page = FakePolicyPage({"button": root})

    locator, diagnostics = await find_visible_locator_by_selectors(page, ("button",))

    assert locator is visible
    assert diagnostics[0].candidates_found == 2
    assert diagnostics[0].visible_found == 1
    assert ("scroll_into_view_if_needed", "button#visible") not in visible.actions


@pytest.mark.asyncio
async def test_policy_handles_locator_without_count_and_nth() -> None:
    locator = FakePolicyLocator("a", visible=True)
    page = FakePolicyPage({"a": locator})

    found, diagnostics = await find_visible_locator_by_selectors(page, ("a",))

    assert found is locator
    assert diagnostics[0].candidates_found == 1
    assert diagnostics[0].visible_found == 1


@pytest.mark.asyncio
async def test_policy_scrolls_before_click_when_supported() -> None:
    locator = FakePolicyLocator("a", visible=True)

    await HumanBehavior(HumanBehaviorPolicy(human_scroll_enabled=False)).click(
        object(), locator, 12_000
    )

    assert locator.actions == [
        ("scroll_into_view_if_needed", "a"),
        ("click", "a", {"timeout": 12_000}),
    ]
