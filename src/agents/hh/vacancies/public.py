"""Извлечение вакансий и отладка карточек HH."""

from src.agents.hh.vacancies.debug_cards import (
    extract_vacancies_with_debug,
    initialize_description_logs,
)
from src.agents.hh.vacancies.debug_log import append_description_extraction_log
from src.agents.hh.vacancies.parser import (
    build_vacancies_from_rows,
    extract_vacancies,
    render_report,
)
from src.agents.hh.vacancies.text import (
    HhVacancyDescriptionError,
    HhVacancyDescriptionLoader,
    HhVacancyInspectionStopped,
    extract_clean_hh_vacancy_text,
    load_hh_vacancy_descriptions,
)

__all__ = [
    "HhVacancyDescriptionError",
    "HhVacancyDescriptionLoader",
    "HhVacancyInspectionStopped",
    "append_description_extraction_log",
    "build_vacancies_from_rows",
    "extract_clean_hh_vacancy_text",
    "extract_vacancies",
    "extract_vacancies_with_debug",
    "initialize_description_logs",
    "load_hh_vacancy_descriptions",
    "render_report",
]
