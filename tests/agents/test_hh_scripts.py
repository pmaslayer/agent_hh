from __future__ import annotations

from src.agents.hh.search.scripts import HH_NEXT_PAGE_URL_SCRIPT
from src.agents.hh.vacancies.scripts import (
    HH_EXTRACT_VACANCIES_DEBUG_SCRIPT,
    HH_EXTRACT_VACANCIES_SCRIPT,
)


def test_extract_vacancies_script_filters_invisible_links_and_cards() -> None:
    assert "isElementVisible(link, card)" in HH_EXTRACT_VACANCIES_SCRIPT
    assert "isElementVisible(card)" in HH_EXTRACT_VACANCIES_SCRIPT
    assert "root.querySelectorAll(selector)" in HH_EXTRACT_VACANCIES_SCRIPT
    assert "!hasVacancyUrl(link) || !isElementVisible(link, root)" in HH_EXTRACT_VACANCIES_SCRIPT


def test_extract_vacancies_debug_script_uses_same_visibility_filters() -> None:
    assert "isElementVisible(link, card)" in HH_EXTRACT_VACANCIES_DEBUG_SCRIPT
    assert "isElementVisible(card)" in HH_EXTRACT_VACANCIES_DEBUG_SCRIPT
    assert "root.querySelectorAll(selector)" in HH_EXTRACT_VACANCIES_DEBUG_SCRIPT
    assert "!hasVacancyUrl(element) || !isElementVisible(element, root)" in (
        HH_EXTRACT_VACANCIES_DEBUG_SCRIPT
    )


def test_next_page_script_filters_hidden_and_disabled_links() -> None:
    assert "isDisabled(link) || !isElementVisible(link)" in HH_NEXT_PAGE_URL_SCRIPT
    assert "aria-hidden" in HH_NEXT_PAGE_URL_SCRIPT
    assert "style.display === 'none'" in HH_NEXT_PAGE_URL_SCRIPT
    assert "style.visibility === 'hidden'" in HH_NEXT_PAGE_URL_SCRIPT
    assert "Number(style.opacity) === 0" in HH_NEXT_PAGE_URL_SCRIPT
    assert "getBoundingClientRect" in HH_NEXT_PAGE_URL_SCRIPT
