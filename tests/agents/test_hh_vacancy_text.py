from __future__ import annotations

import pytest
from src.agents.hh.models import HhCollectionPolicy, HhVacancy
from src.agents.hh.vacancy_text import HhVacancyDescriptionLoader

from tests.agents.hh_helpers import FakePage


@pytest.mark.asyncio
async def test_description_loader_uses_vacancy_urls_and_existing_extractor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = FakePage()
    extracted_pages: list[FakePage] = []

    async def extract(page_arg: FakePage) -> str:
        extracted_pages.append(page_arg)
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

    assert page.goto_calls == [
        "https://hh.ru/vacancy/1:domcontentloaded:23000",
        "https://hh.ru/vacancy/2:domcontentloaded:23000",
    ]
    assert len(page.wait_calls) == 1
    assert 1_000 <= page.wait_calls[0] <= 2_000
    assert extracted_pages == [page, page]
    assert first.description == "Очищенное описание"
    assert second.description == "Очищенное описание"
