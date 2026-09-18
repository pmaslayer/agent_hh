from __future__ import annotations

from unittest.mock import AsyncMock, Mock

import pytest
from playwright.async_api import async_playwright
from pydantic import ValidationError
from src.agents.hh.models import HhCollectionPolicy
from src.browser.human_behavior import HumanBehavior, HumanBehaviorPolicy


@pytest.mark.parametrize(
    "prefix",
    ["delay", "results_first_scroll_delay", "mid_page_delay", "page_dwell_delay", "typing_delay"],
)
@pytest.mark.parametrize("policy_class", [HumanBehaviorPolicy, HhCollectionPolicy])
def test_delay_ranges(policy_class: type[HumanBehaviorPolicy], prefix: str) -> None:
    with pytest.raises(ValidationError):
        policy_class(**{f"{prefix}_min_ms": 2, f"{prefix}_max_ms": 1})
    with pytest.raises(ValidationError):
        policy_class(**{f"{prefix}_min_ms": -1})
    policy_class(**{f"{prefix}_min_ms": 0, f"{prefix}_max_ms": 0})


@pytest.mark.parametrize(
    "field", ["mid_page_pause_chance", "page_dwell_chance", "reverse_scroll_chance"]
)
@pytest.mark.parametrize("value", [-0.1, 1.1])
def test_probability_ranges(field: str, value: float) -> None:
    with pytest.raises(ValidationError):
        HumanBehaviorPolicy(**{field: value})


def test_scroll_step_range() -> None:
    with pytest.raises(ValidationError):
        HumanBehaviorPolicy(scroll_step_min_px=0)
    with pytest.raises(ValidationError):
        HumanBehaviorPolicy(scroll_step_min_px=100, scroll_step_max_px=99)


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [True, False])
async def test_waits_and_typing(monkeypatch: pytest.MonkeyPatch, enabled: bool) -> None:
    randint = Mock(side_effect=lambda minimum, maximum: maximum)
    monkeypatch.setattr("src.browser.human_behavior.random.randint", randint)
    monkeypatch.setattr("src.browser.human_behavior.random.random", lambda: 0)
    page = Mock(wait_for_timeout=AsyncMock())
    locator = Mock(spec=["type"], type=AsyncMock())
    behavior = HumanBehavior(HumanBehaviorPolicy(human_scroll_enabled=enabled))

    await behavior.wait_like_user(page)
    await behavior.wait_before_first_scroll(page)
    await behavior.maybe_wait_page_dwell(page)
    await behavior.type_text(locator, "Python")

    assert [call.args[0] for call in page.wait_for_timeout.await_args_list] == (
        [5_000, 8_000, 18_000] if enabled else []
    )
    locator.type.assert_awaited_once_with("Python", delay=140)
    assert randint.call_args_list[-1].args == (45, 140)
    assert randint.call_count == (4 if enabled else 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("sample, expected", [(0.349, 1), (0.35, 0), (0.9, 0)])
async def test_dwell_probability(
    monkeypatch: pytest.MonkeyPatch, sample: float, expected: int
) -> None:
    monkeypatch.setattr("src.browser.human_behavior.random.random", lambda: sample)
    page = Mock(wait_for_timeout=AsyncMock())
    await HumanBehavior(HumanBehaviorPolicy()).maybe_wait_page_dwell(page)
    assert page.wait_for_timeout.await_count == expected


@pytest.mark.asyncio
async def test_zero_waits_and_page_without_wait() -> None:
    page = Mock(wait_for_timeout=AsyncMock())
    behavior = HumanBehavior(HumanBehaviorPolicy(delay_min_ms=0, delay_max_ms=0))
    await behavior.wait_like_user(page)
    page.wait_for_timeout.assert_not_awaited()
    await behavior.wait_like_user(object())


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("legacy_click", [True, False])
async def test_click_order(enabled: bool, legacy_click: bool) -> None:
    actions = []

    async def wait(delay: int) -> None:
        actions.append(("wait", delay))

    async def scroll() -> None:
        actions.append(("scroll",))

    async def click(**kwargs: int) -> None:
        if legacy_click and kwargs:
            raise TypeError("timeout is not supported")
        actions.append(("click", kwargs))

    page = Mock(wait_for_timeout=wait)
    locator = Mock(scroll_into_view_if_needed=scroll, click=click)
    behavior = HumanBehavior(
        HumanBehaviorPolicy(human_scroll_enabled=enabled, delay_min_ms=10, delay_max_ms=10)
    )
    await behavior.click(page, locator, 123)
    expected = [("scroll",), ("click", {} if legacy_click else {"timeout": 123})]
    assert actions == ([("wait", 10), *expected, ("wait", 10)] if enabled else expected)


@pytest.mark.asyncio
async def test_scroll_passes_custom_selectors_and_count() -> None:
    page = Mock(evaluate=AsyncMock(return_value=17))
    result = await HumanBehavior(HhCollectionPolicy()).scroll_results(
        page, card_selectors=(".article", '[data-item="example"]'), target_count=17
    )
    assert result == 17
    script = page.evaluate.await_args.args[0]
    assert '"card_selectors": [".article", "[data-item=\\"example\\"]"]' in script
    assert '"target_count": 17' in script
    assert "vacancy" not in script
    assert "manual_check" not in script


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [True, False])
async def test_fill_order_and_clear_without_waits(enabled: bool) -> None:
    actions = []

    async def wait(delay: int) -> None:
        actions.append(("wait", delay))

    async def scroll() -> None:
        actions.append(("scroll",))

    async def fill(text: str, **kwargs: int) -> None:
        actions.append(("fill", text, kwargs["timeout"]))

    page = Mock(wait_for_timeout=wait)
    locator = Mock(scroll_into_view_if_needed=scroll, fill=fill)
    behavior = HumanBehavior(
        HumanBehaviorPolicy(human_scroll_enabled=enabled, delay_min_ms=10, delay_max_ms=10)
    )
    await behavior.scroll_into_view(locator)
    assert actions == [("scroll",)]
    actions.clear()
    await behavior.fill_text(page, locator, "Ответ\nна вопрос", 123)
    expected = [("scroll",), ("fill", "Ответ\nна вопрос", 123)]
    assert actions == ([("wait", 10), *expected, ("wait", 10)] if enabled else expected)
    actions.clear()
    await behavior.clear_text(locator, 456)
    assert actions == [("fill", "", 456)]
    await behavior.scroll_into_view(object())


@pytest.mark.asyncio
async def test_fill_type_and_click_on_local_page() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content(
                '<div style="height:2000px"></div><textarea></textarea>'
                "<button onclick=\"this.textContent='Готово'\">Отправить</button>"
            )
            behavior = HumanBehavior(
                HumanBehaviorPolicy(
                    human_scroll_enabled=False, typing_delay_min_ms=0, typing_delay_max_ms=0
                )
            )
            field = page.locator("textarea")
            await behavior.fill_text(page, field, "Первый ответ\nВторая строка", 1_000)
            assert await field.input_value() == "Первый ответ\nВторая строка"
            await behavior.fill_text(page, field, "Новый ответ", 1_000)
            assert await field.input_value() == "Новый ответ"
            await behavior.clear_text(field, 1_000)
            await page.evaluate(
                "window.typed = []; document.querySelector('textarea').addEventListener("
                "'input', event => typed.push(event.target.value))"
            )
            await behavior.type_text(field, "Python")
            assert await field.input_value() == "Python"
            assert await page.evaluate("typed") == ["P", "Py", "Pyt", "Pyth", "Pytho", "Python"]
            await behavior.click(page, page.locator("button"), 1_000)
            assert await page.locator("button").inner_text() == "Готово"
        finally:
            await browser.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("scenario", ["stable", "target", "limit", "middle_pause", "reverse"])
async def test_scroll_javascript_on_local_page(enabled: bool, scenario: str) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content('<main><article class="result"></article></main>')
            await page.evaluate(
                """(scenario) => {
                    window.moves = [];
                    window.delays = [];
                    Math.random = () => 0.5;
                    window.setTimeout = (callback, delay) => {
                        delays.push(delay);
                        callback();
                    };
                    const move = (kind, y) => {
                        moves.push([kind, y]);
                        if (kind === 'to' && y === 0) return;
                        const count = document.querySelectorAll('.result').length;
                        if (scenario !== 'stable' && (scenario !== 'target' || count < 50)) {
                            const added = scenario === 'target' ? 49 : 1;
                            for (let i = 0; i < added; i++) {
                                const card = document.createElement('article');
                                card.className = 'result alternate';
                                document.querySelector('main').append(card);
                            }
                        }
                    };
                    window.scrollBy = (x, y) => move('by', y);
                    window.scrollTo = (x, y) => move('to', y);
                }""",
                scenario,
            )
            behavior = HumanBehavior(
                HumanBehaviorPolicy(
                    human_scroll_enabled=enabled,
                    delay_min_ms=10,
                    delay_max_ms=20,
                    mid_page_pause_chance=1 if scenario == "middle_pause" else 0,
                    mid_page_delay_min_ms=30,
                    mid_page_delay_max_ms=40,
                    reverse_scroll_chance=1 if scenario == "reverse" else 0,
                    scroll_step_min_px=100,
                    scroll_step_max_px=200,
                )
            )
            result = await behavior.scroll_results(page, card_selectors=(".result", ".alternate"))
            moves = await page.evaluate("moves")
            delays = await page.evaluate("delays")
            iterations = (
                2
                if scenario == "stable"
                else 1
                if scenario == "target"
                else (11 if enabled else 12)
            )
            assert result == (
                1
                if scenario == "stable"
                else 50
                if scenario == "target"
                else (1 + iterations + (enabled and scenario == "reverse"))
            )
            assert len(delays) == iterations
            if enabled:
                assert moves == [["by", -150 if scenario == "reverse" else 150]] * (
                    iterations + (scenario == "reverse")
                )
                assert delays == (
                    [15] * 5 + [35] + [15] * 5 if scenario == "middle_pause" else [15] * iterations
                )
            else:
                assert all(move[0] == "to" for move in moves)
                assert len(moves) == iterations + 1
                assert moves[-1] == ["to", 0]
                assert delays == [700] * iterations
        finally:
            await browser.close()
