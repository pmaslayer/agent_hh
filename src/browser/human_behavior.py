"""Общие паузы, печать, клики и прокрутка без привязки к сайту.

Пример в асинхронном сценарии:
    behavior = HumanBehavior(HumanBehaviorPolicy())
    await behavior.type_text(page.locator("input"), "Python")
    await behavior.click(page, page.locator("button"), timeout_ms=5_000)
    await behavior.scroll_results(page, card_selectors=(".result-card",))
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from typing import Any

from pydantic import BaseModel, Field, model_validator


class HumanBehaviorPolicy(BaseModel):
    human_scroll_enabled: bool = True
    delay_min_ms: int = Field(default=2_000, ge=0)
    delay_max_ms: int = Field(default=5_000, ge=0)
    results_first_scroll_delay_min_ms: int = Field(default=1_000, ge=0)
    results_first_scroll_delay_max_ms: int = Field(default=2_000, ge=0)
    mid_page_pause_chance: float = Field(default=0.45, ge=0, le=1)
    mid_page_delay_min_ms: int = Field(default=1_000, ge=0)
    mid_page_delay_max_ms: int = Field(default=2_000, ge=0)
    page_dwell_chance: float = Field(default=0.35, ge=0, le=1)
    page_dwell_delay_min_ms: int = Field(default=2_000, ge=0)
    page_dwell_delay_max_ms: int = Field(default=4_000, ge=0)
    vacancy_dwell_delay_min_ms: int = Field(default=2_000, ge=0)
    vacancy_dwell_delay_max_ms: int = Field(default=2_000, ge=0)
    reverse_scroll_chance: float = Field(default=0.18, ge=0, le=1)
    scroll_step_min_px: int = Field(default=600, ge=1)
    scroll_step_max_px: int = Field(default=1_000, ge=1)

    typing_delay_min_ms: int = Field(default=45, ge=0)
    typing_delay_max_ms: int = Field(default=140, ge=0)

    @model_validator(mode="after")
    def validate_ranges(self) -> HumanBehaviorPolicy:
        if self.delay_max_ms < self.delay_min_ms:
            raise ValueError("delay_max_ms must be greater than or equal to delay_min_ms")
        if self.results_first_scroll_delay_max_ms < self.results_first_scroll_delay_min_ms:
            raise ValueError(
                "results_first_scroll_delay_max_ms must be greater than or equal to "
                "results_first_scroll_delay_min_ms"
            )
        if self.mid_page_delay_max_ms < self.mid_page_delay_min_ms:
            raise ValueError(
                "mid_page_delay_max_ms must be greater than or equal to mid_page_delay_min_ms"
            )
        if self.page_dwell_delay_max_ms < self.page_dwell_delay_min_ms:
            raise ValueError(
                "page_dwell_delay_max_ms must be greater than or equal to page_dwell_delay_min_ms"
            )
        if self.vacancy_dwell_delay_max_ms < self.vacancy_dwell_delay_min_ms:
            raise ValueError(
                "vacancy_dwell_delay_max_ms must be greater than or equal to "
                "vacancy_dwell_delay_min_ms"
            )
        if self.scroll_step_max_px < self.scroll_step_min_px:
            raise ValueError(
                "scroll_step_max_px must be greater than or equal to scroll_step_min_px"
            )
        if self.typing_delay_max_ms < self.typing_delay_min_ms:
            raise ValueError(
                "typing_delay_max_ms must be greater than or equal to typing_delay_min_ms"
            )
        return self


class HumanBehavior:
    def __init__(self, policy: HumanBehaviorPolicy) -> None:
        self.policy = policy

    async def _wait_random_range(self, page: Any, minimum: int, maximum: int) -> None:
        if not self.policy.human_scroll_enabled:
            return
        wait = getattr(page, "wait_for_timeout", None)
        if wait is None:
            return
        delay = random.randint(minimum, maximum)
        if delay > 0:
            await wait(delay)

    async def wait_like_user(self, page: Any) -> None:
        await self._wait_random_range(page, self.policy.delay_min_ms, self.policy.delay_max_ms)

    async def wait_before_first_scroll(self, page: Any) -> None:
        await self._wait_random_range(
            page,
            self.policy.results_first_scroll_delay_min_ms,
            self.policy.results_first_scroll_delay_max_ms,
        )

    async def maybe_wait_page_dwell(self, page: Any) -> None:
        if not self.policy.human_scroll_enabled:
            return
        if random.random() >= self.policy.page_dwell_chance:
            return
        await self._wait_random_range(
            page,
            self.policy.page_dwell_delay_min_ms,
            self.policy.page_dwell_delay_max_ms,
        )

    async def wait_before_next_page(self, page: Any) -> None:
        await self._wait_random_range(
            page, self.policy.page_dwell_delay_min_ms, self.policy.page_dwell_delay_max_ms
        )

    async def wait_for_vacancy_dwell(self, page: Any, opened_at: float) -> None:
        if not self.policy.human_scroll_enabled:
            return
        delay_ms = random.randint(
            self.policy.vacancy_dwell_delay_min_ms,
            self.policy.vacancy_dwell_delay_max_ms,
        )
        remaining_ms = max(0, round(delay_ms - (time.monotonic() - opened_at) * 1_000))
        if remaining_ms:
            await page.wait_for_timeout(remaining_ms)

    async def type_text(self, locator: Any, text: str) -> None:
        delay = random.randint(self.policy.typing_delay_min_ms, self.policy.typing_delay_max_ms)
        type_method = getattr(locator, "press_sequentially", None)
        if type_method is None:
            type_method = getattr(locator, "type", None)
        if type_method is not None:
            await type_method(text, delay=delay)

    async def scroll_into_view(self, page: Any, locator: Any, timeout_ms: int) -> None:
        """Подвести элемент колёсиком, начиная с внешних контейнеров."""
        scroll = getattr(locator, "scroll_into_view_if_needed", None)
        if scroll is None:
            return
        if self.policy.human_scroll_enabled and callable(getattr(locator, "evaluate", None)):
            try:
                async with asyncio.timeout(min(timeout_ms, 10_000) / 1000):
                    blocked = 0
                    while blocked < 3:
                        geometry = await locator.evaluate(ELEMENT_SCROLL_GEOMETRY)
                        if geometry["action"] is None:
                            return
                        action = geometry["action"]
                        if action["point"] is None:
                            blocked += 1
                            continue
                        await page.mouse.move(*action["point"])
                        axis = action["axis"]
                        distance = action["distance"]
                        distance = max(-300, min(300, distance))

                        async def position() -> Any:
                            return (await locator.evaluate(ELEMENT_SCROLL_GEOMETRY))["positions"]

                        moved = await self._wheel_series(page, distance, axis, position)
                        blocked = 0 if moved else blocked + 1
            except TimeoutError:
                pass
        await scroll(timeout=timeout_ms)

    async def _settle(self, page: Any, position: Any, before: Any) -> Any:
        """Ждать движения и двух одинаковых замеров, не дольше 300 мс."""
        deadline = time.monotonic() + SCROLL_SETTLE_MS / 1000
        previous = before
        stable = 0
        moved = False
        while time.monotonic() < deadline:
            await page.wait_for_timeout(SCROLL_POLL_MS)
            current = await position()
            moved = moved or current != before
            stable = stable + 1 if current == previous else 0
            previous = current
            if moved and stable >= 2:
                break
        return previous

    async def _wheel_series(
        self, page: Any, distance: float, axis: str, position: Any, at_boundary: Any = None
    ) -> bool:
        remaining = abs(distance)
        direction = 1 if distance > 0 else -1
        initial = await position()
        while remaining > 0:
            before = await position()
            if at_boundary is not None and at_boundary(before):
                break
            step = min(remaining, random.randint(SCROLL_MIN_PX, SCROLL_MAX_PX))
            await page.mouse.wheel(
                step * direction if axis == "x" else 0, step * direction if axis == "y" else 0
            )
            await page.wait_for_timeout(random.randint(SCROLL_DELAY_MIN_MS, SCROLL_DELAY_MAX_MS))
            remaining -= step
        if remaining == abs(distance):
            return False
        after = await self._settle(page, position, initial)
        return after != initial

    async def scroll_by(self, page: Any, distance_px: float) -> None:
        """Прокрутить страницу небольшими движениями колёсика."""
        if not self.policy.human_scroll_enabled:
            await page.evaluate("distance => window.scrollBy(0, distance)", distance_px)
            return
        viewport = await page.evaluate("() => [innerWidth, innerHeight]")
        await page.mouse.move(viewport[0] - 2, viewport[1] / 2)

        async def position() -> Any:
            return await page.evaluate(PAGE_SCROLL_POSITION)

        await self._wheel_series(
            page,
            distance_px,
            "y",
            position,
            lambda state: state[1] <= 0 if distance_px < 0 else state[1] >= state[2],
        )

    @staticmethod
    async def clear_text(locator: Any, timeout_ms: int) -> None:
        await locator.fill("", timeout=timeout_ms)

    async def scroll_to_bottom(self, page: Any, timeout_ms: int) -> bool:
        """Дойти до конца и подтвердить стабильную высоту двумя замерами."""
        try:
            async with asyncio.timeout(timeout_ms / 1000):
                blocked = 0
                while blocked < 3:
                    before = await page.evaluate(PAGE_SCROLL_POSITION)
                    if before[1] >= before[2] - 2:
                        await page.wait_for_timeout(500)
                        after = await page.evaluate(PAGE_SCROLL_POSITION)
                        if after[2] == before[2] and after[1] >= after[2] - 2:
                            return True
                        continue
                    await self.scroll_by(page, self.policy.scroll_step_max_px)
                    if not self.policy.human_scroll_enabled:
                        await page.wait_for_timeout(SCROLL_POLL_MS)
                    after = await page.evaluate(PAGE_SCROLL_POSITION)
                    blocked = 0 if after[1] > before[1] else blocked + 1
                    if after[1] < after[2] - 2:
                        await self._wait_random_range(page, 500, 1_000)
                return False
        except TimeoutError:
            return False

    async def fill_text(self, page: Any, locator: Any, text: str, timeout_ms: int) -> None:
        await self.wait_like_user(page)
        await self.scroll_into_view(page, locator, timeout_ms)
        await locator.fill(text, timeout=timeout_ms)
        await self.wait_like_user(page)

    async def click(
        self, page: Any, locator: Any, timeout_ms: int, *, preserve_scroll: bool = False
    ) -> None:
        await self.wait_like_user(page)
        if not preserve_scroll:
            await self.scroll_into_view(page, locator, timeout_ms)
        else:
            bounding_box = getattr(locator, "bounding_box", None)
            if callable(bounding_box):
                box = await bounding_box()
                viewport = await page.evaluate("() => [innerWidth, innerHeight]")
                if box is None or not (
                    0 <= box["x"] <= viewport[0] - box["width"]
                    and 0 <= box["y"] <= viewport[1] - box["height"]
                ):
                    raise ValueError("Кнопка вне экрана: нужен переход по URL без прокрутки вверх.")
        try:
            await locator.click(timeout=timeout_ms)
        except TypeError:
            await locator.click()
        await self.wait_like_user(page)

    async def set_checked(self, page: Any, locator: Any, checked: bool, timeout_ms: int) -> None:
        await self.wait_like_user(page)
        await self.scroll_into_view(page, locator, timeout_ms)
        await locator.set_checked(checked, timeout=timeout_ms)
        await self.wait_like_user(page)

    async def scroll_results(
        self,
        page: Any,
        *,
        card_selectors: tuple[str, ...],
        target_count: int = 50,
    ) -> int:
        selectors = json.dumps(", ".join(card_selectors))

        async def count_cards() -> int:
            return await page.evaluate(f"() => document.querySelectorAll({selectors}).length")

        previous_count = await count_cards()
        stable_iterations = 0
        enabled = self.policy.human_scroll_enabled
        max_iterations = random.randint(8, 14) if enabled else 12
        middle_iteration = max_iterations * random.randint(40, 60) // 100
        did_middle_pause = False
        for index in range(max_iterations):
            if enabled:
                direction = -1 if random.random() < self.policy.reverse_scroll_chance else 1
                await self.scroll_by(
                    page,
                    direction
                    * random.randint(
                        self.policy.scroll_step_min_px, self.policy.scroll_step_max_px
                    ),
                )
                if (
                    not did_middle_pause
                    and index >= middle_iteration
                    and random.random() < self.policy.mid_page_pause_chance
                ):
                    did_middle_pause = True
                    await self._wait_random_range(
                        page, self.policy.mid_page_delay_min_ms, self.policy.mid_page_delay_max_ms
                    )
                else:
                    await self._wait_random_range(page, 500, 1_000)
            else:
                await page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
                await page.wait_for_timeout(700)
            current_count = await count_cards()
            if current_count >= target_count:
                break
            if current_count == previous_count:
                stable_iterations += 1
            else:
                stable_iterations = 0
                previous_count = current_count
            if stable_iterations >= 2:
                break
        if enabled and random.random() < self.policy.reverse_scroll_chance:
            await self.scroll_by(
                page,
                -random.randint(self.policy.scroll_step_min_px, self.policy.scroll_step_max_px),
            )
        return await count_cards()


SCROLL_MIN_PX = 40
SCROLL_MAX_PX = 100
SCROLL_DELAY_MIN_MS = 20
SCROLL_DELAY_MAX_MS = 40
SCROLL_SETTLE_MS = 300
SCROLL_POLL_MS = 20
PAGE_SCROLL_POSITION = (
    "() => [scrollX, scrollY, document.scrollingElement.scrollHeight - innerHeight]"
)

# Только чтение геометрии: движение выполняет Python через Mouse.wheel.
ELEMENT_SCROLL_GEOMETRY = r"""
element => {
    const root = document.scrollingElement;
    const containers = [];
    for (let parent = element.parentElement; parent; parent = parent.parentElement) {
        if (parent === root) continue;
        const style = getComputedStyle(parent);
        const x = /auto|scroll|overlay/.test(style.overflowX)
            && parent.scrollWidth > parent.clientWidth;
        const y = /auto|scroll|overlay/.test(style.overflowY)
            && parent.scrollHeight > parent.clientHeight;
        if (x || y) containers.push({node: parent, x, y});
    }
    containers.reverse();
    containers.unshift({node: root, x: true, y: true});
    const positions = containers.map(({node}) => [node.scrollLeft, node.scrollTop]);
    const bounds = node => {
        if (node === root) return {left: 0, top: 0, right: innerWidth, bottom: innerHeight};
        const rect = node.getBoundingClientRect();
        return {left: rect.left + node.clientLeft, top: rect.top + node.clientTop,
            right: rect.left + node.clientLeft + node.clientWidth,
            bottom: rect.top + node.clientTop + node.clientHeight};
    };
    const elementRect = element.getBoundingClientRect();
    if (containers.every(({node}) => {
        const area = bounds(node);
        return elementRect.left >= area.left && elementRect.right <= area.right
            && elementRect.top >= area.top && elementRect.bottom <= area.bottom;
    })) return {positions, action: null};
    const wheelPoint = (area, container, axis) => {
        for (const fx of [0.5, 0.05, 0.95]) {
            for (const fy of [0.5, 0.05, 0.95]) {
                const x = area.left + (area.right - area.left) * fx;
                const y = area.top + (area.bottom - area.top) * fy;
                let hit = document.elementFromPoint(x, y);
                while (hit && hit !== root) {
                    const candidate = containers.find(item => item.node === hit && item[axis]);
                    if (candidate) break;
                    hit = hit.parentElement;
                }
                if (hit === container.node || (container.node === root && !hit)) return [x, y];
            }
        }
        return null;
    };
    let visible = {left: 0, top: 0, right: innerWidth, bottom: innerHeight};
    for (let index = 0; index < containers.length; index++) {
        const container = containers[index];
        const area = bounds(container.node);
        visible = {left: Math.max(visible.left, area.left), top: Math.max(visible.top, area.top),
            right: Math.min(visible.right, area.right),
            bottom: Math.min(visible.bottom, area.bottom)};
        const target = index + 1 < containers.length ? containers[index + 1].node : element;
        const rect = target.getBoundingClientRect();
        for (const axis of ['y', 'x']) {
            if (!container[axis]) continue;
            const start = axis === 'y' ? 'top' : 'left';
            const end = axis === 'y' ? 'bottom' : 'right';
            const size = rect[end] - rect[start];
            const available = visible[end] - visible[start];
            // Крупный контейнер достаточно совместить с началом видимой области.
            let distance = 0;
            if (size > available) distance = rect[start] - visible[start];
            else if (rect[start] < visible[start]) distance = rect[start] - visible[start];
            else if (rect[end] > visible[end]) distance = rect[end] - visible[end];
            if (Math.abs(distance) > 1) return {positions, action: {axis, distance,
                point: wheelPoint(visible, container, axis)}};
        }
    }
    return {positions, action: null};
}
"""
