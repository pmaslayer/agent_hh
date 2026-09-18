"""Общие паузы, печать, клики и прокрутка без привязки к сайту.

Пример в асинхронном сценарии:
    behavior = HumanBehavior(HumanBehaviorPolicy())
    await behavior.type_text(page.locator("input"), "Python")
    await behavior.click(page, page.locator("button"), timeout_ms=5_000)
    await behavior.scroll_results(page, card_selectors=(".result-card",))
"""

from __future__ import annotations

import json
import random
from typing import Any

from pydantic import BaseModel, Field, model_validator


class HumanBehaviorPolicy(BaseModel):
    human_scroll_enabled: bool = True
    delay_min_ms: int = Field(default=2_000, ge=0)
    delay_max_ms: int = Field(default=5_000, ge=0)
    results_first_scroll_delay_min_ms: int = Field(default=3_500, ge=0)
    results_first_scroll_delay_max_ms: int = Field(default=8_000, ge=0)
    mid_page_pause_chance: float = Field(default=0.45, ge=0, le=1)
    mid_page_delay_min_ms: int = Field(default=3_000, ge=0)
    mid_page_delay_max_ms: int = Field(default=7_000, ge=0)
    page_dwell_chance: float = Field(default=0.35, ge=0, le=1)
    page_dwell_delay_min_ms: int = Field(default=8_000, ge=0)
    page_dwell_delay_max_ms: int = Field(default=18_000, ge=0)
    reverse_scroll_chance: float = Field(default=0.18, ge=0, le=1)
    scroll_step_min_px: int = Field(default=450, ge=1)
    scroll_step_max_px: int = Field(default=900, ge=1)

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

    async def type_text(self, locator: Any, text: str) -> None:
        delay = random.randint(self.policy.typing_delay_min_ms, self.policy.typing_delay_max_ms)
        type_method = getattr(locator, "press_sequentially", None)
        if type_method is None:
            type_method = getattr(locator, "type", None)
        if type_method is not None:
            await type_method(text, delay=delay)

    @staticmethod
    async def scroll_into_view(locator: Any) -> None:
        scroll = getattr(locator, "scroll_into_view_if_needed", None)
        if scroll is not None:
            await scroll()

    @staticmethod
    async def clear_text(locator: Any, timeout_ms: int) -> None:
        await locator.fill("", timeout=timeout_ms)

    async def fill_text(self, page: Any, locator: Any, text: str, timeout_ms: int) -> None:
        await self.wait_like_user(page)
        await self.scroll_into_view(locator)
        await locator.fill(text, timeout=timeout_ms)
        await self.wait_like_user(page)

    async def click(self, page: Any, locator: Any, timeout_ms: int) -> None:
        await self.wait_like_user(page)
        await self.scroll_into_view(locator)
        try:
            await locator.click(timeout=timeout_ms)
        except TypeError:
            await locator.click()
        await self.wait_like_user(page)

    async def scroll_results(
        self,
        page: Any,
        *,
        card_selectors: tuple[str, ...],
        target_count: int = 50,
    ) -> int:
        options = self.policy.model_dump(include=HumanBehaviorPolicy.model_fields.keys())
        return await page.evaluate(
            build_scroll_results_script(
                options,
                card_selectors=card_selectors,
                target_count=target_count,
            )
        )


def build_scroll_results_script(
    options: dict[str, Any],
    *,
    card_selectors: tuple[str, ...],
    target_count: int = 50,
) -> str:
    options = {**options, "card_selectors": card_selectors, "target_count": target_count}
    return SCROLL_RESULTS_SCRIPT.replace("__SCROLL_OPTIONS__", json.dumps(options))


SCROLL_RESULTS_SCRIPT = r"""
        async () => {
            const options = __SCROLL_OPTIONS__;
            const selectors = options.card_selectors;
            const countCards = () => document.querySelectorAll(selectors.join(', ')).length;
            const wait = (timeoutMs) => new Promise((resolve) => setTimeout(resolve, timeoutMs));
            const randomInt = (min, max) => {
                const low = Math.min(min, max);
                const high = Math.max(min, max);
                return Math.floor(Math.random() * (high - low + 1)) + low;
            };
            let previousCount = countCards();
            let stableIterations = 0;
            const maxIterations = options.human_scroll_enabled ? randomInt(8, 14) : 12;
            const middlePauseIteration = Math.floor(maxIterations * randomInt(40, 60) / 100);
            let didMiddlePause = false;

            for (let index = 0; index < maxIterations; index += 1) {
                if (options.human_scroll_enabled) {
                    const direction = Math.random() < options.reverse_scroll_chance ? -1 : 1;
                    const distance = direction * randomInt(
                        options.scroll_step_min_px,
                        options.scroll_step_max_px,
                    );
                    window.scrollBy(0, distance);

                    const shouldPauseNearMiddle = !didMiddlePause
                        && index >= middlePauseIteration
                        && Math.random() < options.mid_page_pause_chance;
                    if (shouldPauseNearMiddle) {
                        didMiddlePause = true;
                        await wait(randomInt(
                            options.mid_page_delay_min_ms,
                            options.mid_page_delay_max_ms,
                        ));
                    } else {
                        await wait(randomInt(options.delay_min_ms, options.delay_max_ms));
                    }
                } else {
                    window.scrollTo(0, document.body.scrollHeight);
                    await wait(700);
                }

                const currentCount = countCards();
                if (currentCount >= options.target_count) break;
                if (currentCount === previousCount) {
                    stableIterations += 1;
                } else {
                    stableIterations = 0;
                    previousCount = currentCount;
                }
                if (stableIterations >= 2) break;
            }
            if (!options.human_scroll_enabled) {
                window.scrollTo(0, 0);
            } else if (Math.random() < options.reverse_scroll_chance) {
                window.scrollBy(0, -randomInt(
                    options.scroll_step_min_px,
                    options.scroll_step_max_px,
                ));
            }
            return countCards();
        }
"""
