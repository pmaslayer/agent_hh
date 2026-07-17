from __future__ import annotations

from datetime import datetime

from src.agents.hh.models import HhSearchRequest, HhSearchResult, HhVacancy
from src.agents.hh.storage import HhVacancyReportStorage, safe_vacancy_report_stem


def test_safe_vacancy_report_stem_keeps_cyrillic_and_replaces_unsafe_chars() -> None:
    assert safe_vacancy_report_stem("python разработчик: / \\ ? *") == "python_разработчик"


def test_hh_vacancy_report_storage_creates_markdown_report(tmp_path) -> None:
    storage = HhVacancyReportStorage(tmp_path / "vacancy")
    result = HhSearchResult(
        request=HhSearchRequest(
            query="python разработчик: / \\ ? *",
            area="Москва",
            only_remote=True,
            experience="1-3",
            published_period="week",
            limit=10,
        ),
        text="Найдено вакансий: 2",
        vacancies=[
            HhVacancy(
                title="Python Developer",
                company="ООО Рога",
                salary="200 000 ₽",
                location="Москва",
                url="https://hh.ru/vacancy/1",
            ),
            HhVacancy(
                title="Backend Engineer",
                company="ООО Копыта",
                salary=None,
                location="Казань",
                url="https://hh.ru/vacancy/2",
            ),
        ],
        warnings=["Предупреждение"],
        stop_reason="Достигнут лимит.",
        started_at=datetime(2026, 7, 17, 18, 30),
    )

    path = storage.save(result)

    assert path is not None
    assert path.parent == tmp_path / "vacancy"
    assert path.name == "2026.07.17_18-30_python_разработчик.md"
    text = path.read_text(encoding="utf-8")
    assert "# HH: python разработчик: / \\ ? *" in text
    assert "- area: Москва" in text
    assert "- only_remote: True" in text
    assert "- published_period: week" in text
    assert "- limit: 10" in text
    assert "- Причина остановки: Достигнут лимит." in text
    assert "- Найдено вакансий: 2" in text
    assert "### 1. Python Developer" in text
    assert "- Компания: ООО Рога" in text
    assert "- Зарплата: 200 000 ₽" in text
    assert "- URL: https://hh.ru/vacancy/2" in text


def test_hh_vacancy_report_storage_skips_empty_results(tmp_path) -> None:
    storage = HhVacancyReportStorage(tmp_path / "vacancy")
    result = HhSearchResult(
        request=HhSearchRequest(query="python"),
        text="Вакансии на HH.ru не найдены.",
        vacancies=[],
    )

    assert storage.save(result) is None
    assert not (tmp_path / "vacancy").exists()
