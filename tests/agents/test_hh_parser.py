from __future__ import annotations

from src.agents.hh import build_vacancies_from_rows


def test_build_vacancies_from_rows_returns_unique_vacancy_fields_only() -> None:
    apply_text = "\u041e\u0442\u043a\u043b\u0438\u043a\u043d\u0443\u0442\u044c\u0441\u044f"
    rows = [
        {
            "title": "  Python   Developer  ",
            "company": "   ",
            "salary": "200 000",
            "location": "Moscow",
            "url": "https://hh.ru/vacancy/1?query=python",
            "raw_text": f"Python Developer {apply_text}",
            "response_button": apply_text,
        },
        {
            "title": "Python Developer duplicate",
            "company": "OOO Roga",
            "salary": "200 000",
            "location": "Moscow",
            "url": "https://hh.ru/vacancy/1?hhtmFrom=vacancy_search_list",
        },
        {
            "title": apply_text,
            "company": "",
            "salary": "",
            "location": "",
            "url": "",
        },
        {
            "title": "Backend Engineer",
            "company": "OOO Kopyta",
            "salary": "",
            "location": "Kazan",
            "url": "https://hh.ru/vacancy/2",
            "service_text": "Contact",
        },
    ]

    vacancies = build_vacancies_from_rows(rows, limit=10)

    assert [vacancy.url for vacancy in vacancies] == [
        "https://hh.ru/vacancy/1",
        "https://hh.ru/vacancy/2",
    ]
    assert vacancies[0].title == "Python Developer"
    assert vacancies[0].company is None
    assert vacancies[1].salary is None
    assert [set(vacancy.model_dump()) for vacancy in vacancies] == [
        {"title", "company", "salary", "location", "url", "description"},
        {"title", "company", "salary", "location", "url", "description"},
    ]


def test_build_vacancies_from_rows_respects_limit_after_deduplication() -> None:
    rows = [
        {"title": "Python Developer", "url": "https://hh.ru/vacancy/1?query=python"},
        {"title": "Backend Engineer", "url": "https://hh.ru/vacancy/2"},
        {"title": "Data Engineer", "url": "https://hh.ru/vacancy/3"},
    ]

    vacancies = build_vacancies_from_rows(rows, limit=2)

    assert [vacancy.title for vacancy in vacancies] == ["Python Developer", "Backend Engineer"]
