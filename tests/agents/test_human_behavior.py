from __future__ import annotations

from unittest.mock import AsyncMock, Mock

import pytest
from playwright.async_api import async_playwright
from pydantic import ValidationError
from src.agents.hh.shared.models import HhCollectionPolicy
from src.browser.human_behavior import HumanBehavior, HumanBehaviorPolicy


@pytest.mark.parametrize(
    "prefix",
    [
        "delay",
        "results_first_scroll_delay",
        "mid_page_delay",
        "page_dwell_delay",
        "vacancy_dwell_delay",
        "typing_delay",
    ],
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
    await behavior.wait_for_vacancy_dwell(page, 0)
    await behavior.type_text(locator, "Python")

    assert [call.args[0] for call in page.wait_for_timeout.await_args_list] == (
        [5_000, 2_000, 4_000] if enabled else []
    )
    locator.type.assert_awaited_once_with("Python", delay=140)
    assert randint.call_args_list[-1].args == (45, 140)
    assert randint.call_count == (5 if enabled else 1)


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

    async def scroll(**kwargs: int) -> None:
        actions.append(("scroll",))

    async def click(**kwargs: int) -> None:
        if legacy_click and kwargs:
            raise TypeError("timeout is not supported")
        actions.append(("click", kwargs))

    page = Mock(wait_for_timeout=wait)
    locator = Mock(
        spec=["scroll_into_view_if_needed", "click", "fill"],
        scroll_into_view_if_needed=scroll,
        click=click,
    )
    behavior = HumanBehavior(
        HumanBehaviorPolicy(human_scroll_enabled=enabled, delay_min_ms=10, delay_max_ms=10)
    )
    await behavior.click(page, locator, 123)
    expected = [("scroll",), ("click", {} if legacy_click else {"timeout": 123})]
    assert actions == ([("wait", 10), *expected, ("wait", 10)] if enabled else expected)


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [True, False])
async def test_fill_order_and_clear_without_waits(enabled: bool) -> None:
    actions = []

    async def wait(delay: int) -> None:
        actions.append(("wait", delay))

    async def scroll(**kwargs: int) -> None:
        actions.append(("scroll",))

    async def fill(text: str, **kwargs: int) -> None:
        actions.append(("fill", text, kwargs["timeout"]))

    page = Mock(wait_for_timeout=wait)
    locator = Mock(
        spec=["scroll_into_view_if_needed", "click", "fill"],
        scroll_into_view_if_needed=scroll,
        fill=fill,
    )
    behavior = HumanBehavior(
        HumanBehaviorPolicy(human_scroll_enabled=enabled, delay_min_ms=10, delay_max_ms=10)
    )
    await behavior.scroll_into_view(page, locator, 123)
    assert actions == [("scroll",)]
    actions.clear()
    await behavior.fill_text(page, locator, "Ответ\nна вопрос", 123)
    expected = [("scroll",), ("fill", "Ответ\nна вопрос", 123)]
    assert actions == ([("wait", 10), *expected, ("wait", 10)] if enabled else expected)
    actions.clear()
    await behavior.clear_text(locator, 456)
    assert actions == [("fill", "", 456)]
    await behavior.scroll_into_view(page, object(), 123)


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
@pytest.mark.parametrize("distance", [255, -255, 15, 0])
async def test_wheel_steps_and_remainder(monkeypatch: pytest.MonkeyPatch, distance: int) -> None:
    monkeypatch.setattr("src.browser.human_behavior.random.randint", lambda low, high: high)
    current = [0, 1000, 3000]
    moves = []
    waits = []

    async def evaluate(script: str) -> list[int]:
        return [800, 600] if "innerWidth" in script else current.copy()

    async def wheel(x: float, y: float) -> None:
        moves.append((x, y))
        current[1] += y

    async def wait(delay: int) -> None:
        waits.append(delay)

    page = Mock(evaluate=evaluate, mouse=Mock(move=AsyncMock(), wheel=wheel), wait_for_timeout=wait)
    await HumanBehavior(HumanBehaviorPolicy()).scroll_by(page, distance)
    assert sum(y for _, y in moves) == distance
    assert all(x == 0 and abs(y) <= 100 and y * distance > 0 for x, y in moves)
    if abs(distance) == 255:
        assert [abs(y) for _, y in moves] == [100, 100, 55]
    assert waits == [40] * len(moves) + ([20, 20, 20] if moves else [])


@pytest.mark.asyncio
async def test_boundary_and_delayed_motion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.browser.human_behavior.random.randint", lambda low, high: high)
    page = Mock(mouse=Mock(wheel=AsyncMock()), wait_for_timeout=AsyncMock())
    position = AsyncMock(side_effect=[0, 0, 50, 80, 80, 80, 80, 80, 80])
    behavior = HumanBehavior(HumanBehaviorPolicy())
    assert await behavior._wheel_series(page, 100, "y", position)
    assert position.await_count == 6
    # Заблокированная серия не считается продвижением.
    page.mouse.wheel.reset_mock()
    position = AsyncMock(return_value=0)
    assert not await behavior._wheel_series(page, 900, "y", position)
    assert page.mouse.wheel.await_count == 9
    assert all(call.args == (0, 100) for call in page.mouse.wheel.await_args_list)


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["stable", "target", "limit", "middle_pause", "reverse"])
@pytest.mark.parametrize("enabled", [True, False])
async def test_results_control_flow(
    monkeypatch: pytest.MonkeyPatch, scenario: str, enabled: bool
) -> None:
    monkeypatch.setattr(
        "src.browser.human_behavior.random.randint", lambda low, high: (low + high) // 2
    )
    monkeypatch.setattr("src.browser.human_behavior.random.random", lambda: 0.5)
    count = 1
    moves = []
    waits = []
    scripts = []

    async def move(distance: int) -> None:
        nonlocal count
        moves.append(distance)
        if scenario != "stable":
            count += 49 if scenario == "target" else 1

    async def evaluate(script: str) -> int:
        scripts.append(script)
        if "window.scrollTo(0, document.body.scrollHeight)" in script:
            await move(999)
        return count

    async def wait(delay: int) -> None:
        waits.append(delay)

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
    monkeypatch.setattr(behavior, "scroll_by", lambda page, distance: move(distance))
    result = await behavior.scroll_results(
        Mock(evaluate=evaluate, wait_for_timeout=wait), card_selectors=(".result", ".alternate")
    )
    iterations = 2 if scenario == "stable" else 1 if scenario == "target" else 11 if enabled else 12
    assert result == (
        1
        if scenario == "stable"
        else 50
        if scenario == "target"
        else 1 + iterations + int(enabled and scenario == "reverse")
    )
    if enabled:
        assert moves == [-150 if scenario == "reverse" else 150] * (
            iterations + int(scenario == "reverse")
        )
        assert waits == (
            [750] * 5 + [35] + [750] * 5 if scenario == "middle_pause" else [750] * iterations
        )
    else:
        assert len(moves) == iterations
        assert waits == [700] * iterations
        assert "() => window.scrollTo(0, 0)" not in scripts
    assert ".result, .alternate" in scripts[0]


@pytest.mark.asyncio
async def test_real_wheel_nested_fill_click_and_reverse() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 800, "height": 600})
            await page.set_content(
                '<div style="height:800px"></div>'
                '<div id="outer" style="width:500px;height:300px;overflow:auto">'
                '<div style="height:350px"></div>'
                '<div id="inner" style="width:400px;height:180px;overflow:auto">'
                '<div style="height:350px;width:750px"></div>'
                '<textarea style="margin-left:500px"></textarea>'
                '<button style="margin-left:500px" onclick="this.textContent=123">Кнопка</button>'
                '</div><div style="height:300px"></div></div>'
                '<div style="height:1000px"></div>'
            )
            await page.evaluate("""() => {
                window.wheels = [];
                window.positions = [];
                document.addEventListener('wheel', e =>
                    wheels.push([e.deltaX, e.deltaY, e.isTrusted]));
                document.addEventListener('scroll', () => positions.push(scrollY), true);
            }""")
            behavior = HumanBehavior(HumanBehaviorPolicy(delay_min_ms=0, delay_max_ms=0))
            field = page.locator("textarea")
            fallback = AsyncMock(wraps=field.scroll_into_view_if_needed)
            field.scroll_into_view_if_needed = fallback
            await behavior.fill_text(page, field, "Ответ", 10_000)
            fallback.assert_not_awaited()
            assert await field.input_value() == "Ответ"
            assert await page.evaluate("scrollY") > 0
            assert await page.locator("#outer").evaluate("e => e.scrollTop") > 0
            assert await page.locator("#inner").evaluate("e => e.scrollTop > 0 && e.scrollLeft > 0")
            wheels = await page.evaluate("wheels")
            assert len(wheels) > 10
            assert all(trusted and abs(x) <= 100 and abs(y) <= 100 for x, y, trusted in wheels)
            count = len(wheels)
            await behavior.scroll_into_view(page, field, 10_000)
            assert len(await page.evaluate("wheels")) == count
            await behavior.click(page, page.locator("button"), 10_000)
            assert await page.locator("button").inner_text() == "123"
            before = await page.evaluate("scrollY")
            await behavior.scroll_by(page, -255)
            assert await page.evaluate("scrollY") == before - 255
            positions = await page.evaluate("positions")
            assert len(set(positions)) > 5
        finally:
            await browser.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario_timeout_ms", [10_000, 100])
async def test_blocked_wheel_falls_back_with_scenario_timeout(scenario_timeout_ms: int) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content('<div style="height:1500px"></div><input>')
            await page.evaluate("""() => {
                window.wheels = 0;
                document.addEventListener('wheel', e => { wheels++; e.preventDefault(); },
                    {passive:false});
            }""")
            locator = page.locator("input")
            original = locator.scroll_into_view_if_needed
            fallback = AsyncMock(wraps=original)
            locator.scroll_into_view_if_needed = fallback
            await HumanBehavior(HumanBehaviorPolicy()).scroll_into_view(
                page, locator, scenario_timeout_ms
            )
            fallback.assert_awaited_once_with(timeout=scenario_timeout_ms)
            wheels = await page.evaluate("wheels")
            assert 9 <= wheels <= 24 if scenario_timeout_ms == 10_000 else 0 <= wheels <= 3
            assert await page.evaluate("scrollY") > 0
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_real_lazy_loading_and_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await browser.new_page(viewport={"width": 800, "height": 600})
            await page.set_content('<article style="height:1500px"></article>')
            await page.evaluate("""() => {
                window.wheels = [];
                document.addEventListener('wheel', e => wheels.push(e.deltaY));
                document.addEventListener('scroll', () => {
                    if (scrollY > 250 && document.querySelectorAll('article').length === 1) {
                        const card = document.createElement('article');
                        card.style.height = '300px';
                        document.body.append(card);
                    }
                });
            }""")
            behavior = HumanBehavior(
                HumanBehaviorPolicy(
                    delay_min_ms=0,
                    delay_max_ms=0,
                    reverse_scroll_chance=0,
                    mid_page_pause_chance=0,
                    scroll_step_min_px=450,
                    scroll_step_max_px=450,
                )
            )
            assert (
                await behavior.scroll_results(page, card_selectors=("article",), target_count=2)
                == 2
            )
            fallback = AsyncMock(wraps=page.locator("article").first.scroll_into_view_if_needed)
            locator = page.locator("article").first
            locator.scroll_into_view_if_needed = fallback
            await behavior.scroll_into_view(page, locator, 10_000)
            fallback.assert_not_awaited()
            assert await page.evaluate("scrollY") == 8
            await behavior.scroll_by(page, 3000)
            assert await page.evaluate("scrollY") == await page.evaluate(
                "document.scrollingElement.scrollHeight - innerHeight"
            )
            count = len(await page.evaluate("wheels"))
            await behavior.scroll_by(page, 450)
            assert len(await page.evaluate("wheels")) == count
        finally:
            await browser.close()
