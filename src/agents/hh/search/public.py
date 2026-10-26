"""Поиск вакансий HH."""

from src.agents.hh.search.tool import search_hh_vacancies
from src.agents.hh.search.workflow import HhSearchWorkflow

__all__ = ["HhSearchWorkflow", "search_hh_vacancies"]
