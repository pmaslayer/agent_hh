from __future__ import annotations

import pytest
from src.agents.hh.models import HhCollectionPolicy, HhVacancy
from src.agents.hh.vacancy_text import (
    HhVacancyDescriptionLoader,
    HhVacancyInspectionStopped,
)

from tests.agents.hh_helpers import FakePage


@pytest.mark.asyncio
async def test_description_loader_uses_vacancy_urls_and_existing_extractor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = FakePage()
    tabs: list[FakePage] = []

    class Context:
        async def new_page(self) -> FakePage:
            tab = FakePage()
            tab.close = close_tab  # type: ignore[attr-defined]
            tabs.append(tab)
            return tab

    async def close_tab() -> None:
        tabs[-1].actions.append(("close",))

    page.context = Context()  # type: ignore[attr-defined]
    extracted_pages: list[FakePage] = []

    async def extract(page_arg: FakePage) -> str:
        extracted_pages.append(page_arg)
        page_arg.actions.append(("extract",))
        return "Очищенное описание"

    monkeypatch.setattr("src.agents.hh.vacancy_text.extract_clean_hh_vacancy_text", extract)
    loader = HhVacancyDescriptionLoader(
        page,
        timeout_ms=23_000,
        collection_policy=HhCollectionPolicy(
            vacancy_dwell_delay_min_ms=1_000,
            vacancy_dwell_delay_max_ms=2_000,
        ),
    )

    first = await loader.load(HhVacancy(title="First", url="https://hh.ru/vacancy/1"))
    second = await loader.load(HhVacancy(title="Second", url="https://hh.ru/vacancy/2"))

    assert page.goto_calls == []
    assert [tab.goto_calls for tab in tabs] == [
        ["https://hh.ru/vacancy/1:domcontentloaded:23000"],
        ["https://hh.ru/vacancy/2:domcontentloaded:23000"],
    ]
    assert len(page.wait_calls) == 1
    assert 1_000 <= page.wait_calls[0] <= 2_000
    assert extracted_pages == tabs
    assert all(tab.actions[-1] == ("close",) for tab in tabs)
    for tab in tabs:
        actions = [action[0] for action in tab.actions]
        assert (
            actions.index("goto")
            < actions.index("scroll_into_view_if_needed")
            < actions.index("extract")
            < actions.index("close")
        )
    assert first.description == "Очищенное описание"
    assert second.description == "Очищенное описание"


@pytest.mark.asyncio
@pytest.mark.parametrize("condition", ["login", "captcha", "navigation_error"])
async def test_description_loader_closes_tab_on_stop_or_error(condition: str) -> None:
    parent = FakePage()
    tab = FakePage(text="Войдите в аккаунт, чтобы продолжить" if condition == "login" else "")
    if condition == "captcha":
        tab.url = "https://hh.ru/captcha"

    async def goto(url: str, *, wait_until: str, timeout: int) -> None:  # noqa: ASYNC109
        tab.actions.append(("goto", url))
        if condition == "navigation_error":
            raise RuntimeError("network failed")
        if condition != "captcha":
            tab.url = url

    async def close() -> None:
        tab.actions.append(("close",))

    class Context:
        async def new_page(self) -> FakePage:
            return tab

    tab.goto = goto  # type: ignore[method-assign]
    tab.close = close  # type: ignore[attr-defined]
    parent.context = Context()  # type: ignore[attr-defined]
    loader = HhVacancyDescriptionLoader(parent, timeout_ms=23_000)

    if condition == "navigation_error":
        with pytest.raises(RuntimeError, match="network failed"):
            await loader.load(HhVacancy(title="Python Engineer", url="https://hh.ru/vacancy/1"))
    else:
        with pytest.raises(HhVacancyInspectionStopped):
            await loader.load(HhVacancy(title="Python Engineer", url="https://hh.ru/vacancy/1"))
    assert tab.actions[-1] == ("close",)
