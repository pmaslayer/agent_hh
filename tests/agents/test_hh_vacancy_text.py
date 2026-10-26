from __future__ import annotations

from types import SimpleNamespace

import pytest
from src.agents.hh.shared.models import HhCollectionPolicy, HhVacancy
from src.agents.hh.vacancies.text import (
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

    monkeypatch.setattr("src.agents.hh.vacancies.text.extract_clean_hh_vacancy_text", extract)
    loader = HhVacancyDescriptionLoader(
        page,
        timeout_ms=23_000,
        collection_policy=HhCollectionPolicy(
            vacancy_dwell_delay_min_ms=2_000,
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
    assert page.wait_calls == []
    assert extracted_pages == tabs
    assert all(tab.actions[-1] == ("close",) for tab in tabs)
    for tab in tabs:
        actions = [action[0] for action in tab.actions]
        assert actions.index("goto") < actions.index("extract") < actions.index("close")
        assert "scroll_into_view_if_needed" not in actions
        assert len(tab.wait_calls) == 1
        assert 0 < tab.wait_calls[0] <= 2_000
    assert first.description == "Очищенное описание"
    assert second.description == "Очищенное описание"
    assert loader.navigation_duration_seconds is not None
    assert loader.navigation_duration_seconds >= 0


@pytest.mark.asyncio
@pytest.mark.parametrize("elapsed, expected_wait", [(0.4, 1_600), (2.5, None)])
async def test_description_loader_waits_only_for_remaining_dwell(
    monkeypatch: pytest.MonkeyPatch, elapsed: float, expected_wait: int | None
) -> None:
    parent = FakePage()
    tab = FakePage()

    class Context:
        async def new_page(self) -> FakePage:
            return tab

    async def close() -> None:
        tab.actions.append(("close",))

    async def extract(_: FakePage) -> str:
        return "Описание вакансии"

    parent.context = Context()  # type: ignore[attr-defined]
    tab.close = close  # type: ignore[attr-defined]
    monkeypatch.setattr("src.agents.hh.vacancies.text.extract_clean_hh_vacancy_text", extract)
    monkeypatch.setattr("src.agents.hh.vacancies.text.time", SimpleNamespace(monotonic=lambda: 0.0))
    monkeypatch.setattr(
        "src.browser.human_behavior.time", SimpleNamespace(monotonic=lambda: elapsed)
    )
    loader = HhVacancyDescriptionLoader(parent, timeout_ms=23_000)

    vacancy = await loader.load(HhVacancy(title="Python", url="https://hh.ru/vacancy/1"))

    assert vacancy.description == "Описание вакансии"
    assert tab.wait_calls == ([] if expected_wait is None else [expected_wait])


@pytest.mark.asyncio
async def test_description_loader_scrolls_when_description_needs_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parent = FakePage()
    tab = FakePage()

    class Context:
        async def new_page(self) -> FakePage:
            return tab

    async def close() -> None:
        tab.actions.append(("close",))

    async def extract(page_arg: FakePage) -> str:
        return (
            "Описание после прокрутки"
            if any(action[0] == "scroll_into_view_if_needed" for action in page_arg.actions)
            else ""
        )

    parent.context = Context()  # type: ignore[attr-defined]
    tab.close = close  # type: ignore[attr-defined]
    monkeypatch.setattr("src.agents.hh.vacancies.text.extract_clean_hh_vacancy_text", extract)
    loader = HhVacancyDescriptionLoader(parent, timeout_ms=23_000)

    vacancy = await loader.load(HhVacancy(title="Python", url="https://hh.ru/vacancy/1"))

    assert vacancy.description == "Описание после прокрутки"
    assert any(action[0] == "scroll_into_view_if_needed" for action in tab.actions)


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
    assert loader.navigation_duration_seconds is not None
    assert loader.navigation_duration_seconds >= 0
