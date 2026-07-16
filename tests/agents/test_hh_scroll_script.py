from __future__ import annotations

from typing import Any

import pytest
from src.agents.hh.models import HhCollectionPolicy
from src.agents.hh.page import load_more_vacancy_cards
from src.agents.hh.scripts import build_hh_scroll_results_script


class CaptureEvaluatePage:
    def __init__(self) -> None:
        self.script: str | None = None

    async def evaluate(self, script: str) -> Any:
        self.script = script
        return 0


@pytest.mark.asyncio
async def test_load_more_vacancy_cards_passes_human_scroll_options() -> None:
    page = CaptureEvaluatePage()
    policy = HhCollectionPolicy(
        mid_page_pause_chance=0.9,
        mid_page_delay_min_ms=4_000,
        mid_page_delay_max_ms=6_000,
        reverse_scroll_chance=0.25,
    )

    await load_more_vacancy_cards(page, policy)

    assert page.script is not None
    assert '"mid_page_pause_chance": 0.9' in page.script
    assert '"mid_page_delay_min_ms": 4000' in page.script
    assert '"mid_page_delay_max_ms": 6000' in page.script
    assert '"reverse_scroll_chance": 0.25' in page.script


def test_scroll_results_script_contains_middle_pause_and_reverse_scroll_logic() -> None:
    script = build_hh_scroll_results_script(
        {
            "human_scroll_enabled": True,
            "delay_min_ms": 2_000,
            "delay_max_ms": 5_000,
            "scroll_step_min_px": 450,
            "scroll_step_max_px": 900,
            "mid_page_pause_chance": 0.45,
            "mid_page_delay_min_ms": 3_000,
            "mid_page_delay_max_ms": 7_000,
            "reverse_scroll_chance": 0.18,
        }
    )

    assert "middlePauseIteration" in script
    assert "options.mid_page_pause_chance" in script
    assert "options.mid_page_delay_min_ms" in script
    assert "options.reverse_scroll_chance" in script
    assert "window.scrollBy(0, -randomInt" in script
