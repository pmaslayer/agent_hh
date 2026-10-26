from unittest.mock import AsyncMock

import pytest
from src.agents.hh.search.page import load_more_vacancy_cards
from src.agents.hh.shared.models import HhCollectionPolicy
from src.agents.hh.vacancies.scripts import HH_CARD_SELECTORS
from src.browser.human_behavior import HumanBehavior


@pytest.mark.asyncio
async def test_load_more_uses_common_behavior(monkeypatch: pytest.MonkeyPatch) -> None:
    scroll = AsyncMock()
    monkeypatch.setattr(HumanBehavior, "scroll_results", scroll)
    page = object()
    policy = HhCollectionPolicy(reverse_scroll_chance=0.25)
    await load_more_vacancy_cards(page, policy)
    scroll.assert_awaited_once_with(page, card_selectors=HH_CARD_SELECTORS)
