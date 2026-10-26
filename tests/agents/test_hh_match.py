from __future__ import annotations

import pytest
from src.agents.hh.response.match import MATCH_INSTRUCTIONS, build_match_prompt


@pytest.mark.parametrize(
    "expected",
    [
        "Сначала определи, является ли вакансия AI-ролевой.",
        "Если это AI-роль, язык программирования не фильтрует вакансию.",
        "Если это обычная backend/developer/software engineer роль, проверь совпадение",
        "Опыт, образование и грейд не используй как причину отказа.",
        "DevOps, SRE, DBA и QA Automation не считай подходящими",
    ],
)
def test_match_instructions_define_decision_order(expected: str) -> None:
    assert expected in MATCH_INSTRUCTIONS


@pytest.mark.parametrize(
    "expected",
    [
        "AI-инженерию",
        "AI-разработку",
        "LLM",
        "RAG",
        "AI-агентов",
        "AI-интеграции",
        "ML/LLM-прототипы",
        "автоматизацию через AI",
        "язык программирования не фильтрует",
    ],
)
def test_match_instructions_accept_ai_roles_with_any_language(expected: str) -> None:
    assert expected in MATCH_INSTRUCTIONS


@pytest.mark.parametrize(
    "expected",
    [
        "Сейчас основной язык в резюме: Python.",
        "в тексте вакансии должен быть Python",
        "Backend/developer/software engineer вакансия явно требует другой основной язык",
        "C++",
        "Java",
        "C#",
        "Go",
        "PHP",
        "Ruby",
        "1C",
        "Kotlin",
        "Swift",
        "Frontend-only JavaScript/TypeScript вакансия без AI-разработки.",
    ],
)
def test_match_instructions_filter_non_ai_developer_roles_by_python(expected: str) -> None:
    assert expected in MATCH_INSTRUCTIONS


@pytest.mark.parametrize(
    "expected",
    [
        "Отдельные специальности, даже если там встречается Python",
        "DevOps",
        "SRE",
        "DBA",
        "QA Automation",
        "системное администрирование",
        "инфраструктурная эксплуатация",
        "безопасность",
        "чистое тестирование",
    ],
)
def test_match_instructions_reject_adjacent_non_developer_specialties(expected: str) -> None:
    assert expected in MATCH_INSTRUCTIONS


@pytest.mark.parametrize(
    "expected",
    [
        "продажи",
        "HR",
        "маркетинг",
        "продюсер",
        "преподаватель",
        "аналитик без разработки",
        "менеджер без практического кодинга/AI-интеграций",
    ],
)
def test_match_instructions_reject_non_developer_roles(expected: str) -> None:
    assert expected in MATCH_INSTRUCTIONS


def test_build_match_prompt_keeps_resume_and_vacancy_sections() -> None:
    prompt = build_match_prompt(
        resume_text=" Python developer ",
        vacancy_text=" AI Engineer на Go ",
    )

    assert prompt == (
        "Резюме кандидата:\n\nPython developer\n\nТекст вакансии:\n\nAI Engineer на Go"
    )
