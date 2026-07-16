from __future__ import annotations

import pytest
from src.agents.hh import HhSearchRequest
from src.agents.hh.filters import build_clean_results_url, build_search_url


@pytest.mark.parametrize(
    ("raw_limit", "expected_limit"),
    [
        (None, 10),
        ("all", None),
        ("all_pages", None),
        ("все", None),
        (1, 10),
        (9, 10),
        (10, 10),
        (50, 50),
        (100, 100),
        (101, 101),
        (1000, 1000),
    ],
)
def test_hh_search_request_normalizes_limit(
    raw_limit: int | str | None, expected_limit: int | None
) -> None:
    assert HhSearchRequest(query="python", limit=raw_limit).limit == expected_limit


@pytest.mark.parametrize(
    ("raw_period", "expected_period"),
    [
        (None, None),
        ("all_time", "all_time"),
        ("за всё время", "за всё время"),
        ("  WEEK  ", "week"),
        ("За   Три Дня", "за три дня"),
        ("DAY", "day"),
        (7, 7),
        (3, 3),
        (1, 1),
    ],
)
def test_hh_search_request_normalizes_published_period(
    raw_period: int | str | None, expected_period: int | str | None
) -> None:
    assert (
        HhSearchRequest(query="python", published_period=raw_period).published_period
        == expected_period
    )


def test_hh_search_url_omits_filters_when_request_does_not_set_them() -> None:
    warnings: list[str] = []

    url = build_search_url(HhSearchRequest(query="middle python"), warnings)

    assert "text=middle+python" in url
    assert "order_by=publication_time" in url
    assert "area=" not in url
    assert "experience=" not in url
    assert "schedule=" not in url
    assert "period=" not in url
    assert warnings == []


def test_hh_search_url_applies_explicit_filters() -> None:
    warnings: list[str] = []

    url = build_search_url(
        HhSearchRequest(query="python", area="Москва", only_remote=True, experience="1-3"),
        warnings,
    )

    assert "area=1" in url
    assert "schedule=remote" in url
    assert "experience=between1And3" in url
    assert "order_by=publication_time" in url
    assert warnings == []


def test_hh_search_url_does_not_map_middle_to_experience() -> None:
    warnings: list[str] = []

    url = build_search_url(HhSearchRequest(query="middle python", experience="middle"), warnings)

    assert "text=middle+python" in url
    assert "experience=" not in url
    assert warnings == ["Опыт не применен: middle."]


def test_hh_search_url_keeps_search_when_filters_are_unsupported() -> None:
    warnings: list[str] = []

    url = build_search_url(
        HhSearchRequest(query="python", area="Неизвестный регион", experience="unknown"),
        warnings,
    )

    assert "text=python" in url
    assert "area=" not in url
    assert "experience=" not in url
    assert warnings == [
        "Регион не применен: Неизвестный регион.",
        "Опыт не применен: unknown.",
    ]


def test_hh_clean_results_url_removes_profile_area_when_area_is_not_explicit() -> None:
    warnings: list[str] = []

    url = build_clean_results_url(
        "https://hh.ru/search/vacancy?text=python&area=41&from=suggest_post",
        HhSearchRequest(query="python"),
        warnings,
    )

    assert url == "https://hh.ru/search/vacancy?text=python&order_by=publication_time"
    assert warnings == []


def test_hh_clean_results_url_keeps_explicit_area() -> None:
    warnings: list[str] = []

    url = build_clean_results_url(
        "https://hh.ru/search/vacancy?text=python&area=41",
        HhSearchRequest(query="python", area="\u041c\u043e\u0441\u043a\u0432\u0430"),
        warnings,
    )

    assert url == "https://hh.ru/search/vacancy?text=python&order_by=publication_time&area=1"
    assert warnings == []


def test_hh_clean_results_url_keeps_explicit_remote_and_experience() -> None:
    warnings: list[str] = []

    url = build_clean_results_url(
        "https://hh.ru/search/vacancy?text=python&area=41&schedule=fullDay&experience=noExperience",
        HhSearchRequest(query="python", only_remote=True, experience="1-3"),
        warnings,
    )

    assert (
        url
        == "https://hh.ru/search/vacancy?text=python&order_by=publication_time&schedule=remote&experience=between1And3"
    )
    assert warnings == []


def test_hh_search_url_applies_week_published_period() -> None:
    warnings: list[str] = []

    url = build_search_url(HhSearchRequest(query="python", published_period="week"), warnings)

    assert "period=7" in url
    assert warnings == []


def test_hh_search_url_applies_three_days_published_period() -> None:
    warnings: list[str] = []

    url = build_search_url(HhSearchRequest(query="python", published_period="three_days"), warnings)

    assert "period=3" in url
    assert warnings == []


def test_hh_search_url_applies_day_published_period() -> None:
    warnings: list[str] = []

    url = build_search_url(HhSearchRequest(query="python", published_period="day"), warnings)

    assert "period=1" in url
    assert warnings == []


def test_hh_search_url_ignores_unsupported_published_period_with_warning() -> None:
    warnings: list[str] = []

    url = build_search_url(HhSearchRequest(query="python", published_period="month"), warnings)

    assert "period=" not in url
    assert warnings == ["Период публикации не применен: month."]


def test_hh_clean_results_url_removes_old_period_when_period_is_not_explicit() -> None:
    warnings: list[str] = []

    url = build_clean_results_url(
        "https://hh.ru/search/vacancy?text=python&period=7",
        HhSearchRequest(query="python"),
        warnings,
    )

    assert url == "https://hh.ru/search/vacancy?text=python&order_by=publication_time"
    assert warnings == []


def test_hh_clean_results_url_replaces_old_period_when_period_is_explicit() -> None:
    warnings: list[str] = []

    url = build_clean_results_url(
        "https://hh.ru/search/vacancy?text=python&period=7",
        HhSearchRequest(query="python", published_period=1),
        warnings,
    )

    assert url == "https://hh.ru/search/vacancy?text=python&order_by=publication_time&period=1"
    assert warnings == []
