from __future__ import annotations

import re

_PYTHON_QUERY_RE = re.compile(r"(?<!\w)python(?:\s*[23](?:\.\d+)?)?(?!\w)", re.IGNORECASE)
_PYTHON_ROLE_RE = re.compile(
    r"(?<!\w)(?:developer|dev|programmer|programming|engineer|"
    r"разработ\w*|програм\w*|прогром\w*|инженер\w*)(?!\w)",
    re.IGNORECASE,
)
_AI_QUERY_RE = re.compile(r"(?<!\w)ai(?!\w)", re.IGNORECASE)
_AI_EQUIVALENT_ROLE_RE = re.compile(
    r"^(?:ai|ии)[\s-]+(?:инженер|разработчик|автоматизатор)$|"
    r"^(?:инженер|разработчик|автоматизатор)[\s-]+(?:ai|ии)$",
    re.IGNORECASE,
)
_AI_ROLE_RE = re.compile(
    r"(?<!\w)(?:"
    r"developer\w*|dev|programmer\w*|programming\w*|engineer\w*|"
    r"researcher\w*|scientist\w*|analyst\w*|manager\w*|architect\w*|"
    r"specialist\w*|consultant\w*|lead|"
    r"разработ\w*|програм\w*|прогром\w*|инженер\w*|исследовател\w*|"
    r"аналит\w*|менедж\w*|архитект\w*|специалист\w*|консультант\w*|"
    r"руководител\w*|учен\w*|научн\w*|технолог\w*|лид\w*"
    r")(?!\w)",
    re.IGNORECASE,
)


def normalize_hh_search_query(query: str) -> str:
    """Заменить название Python-роли на широкий запрос по Python."""
    query = query.strip()
    search_text = " ".join(query.split())
    if normalize_ai_classification_query(search_text) == "AI разработчик":
        return "AI"
    if _AI_QUERY_RE.search(search_text) and _AI_ROLE_RE.search(search_text):
        return "AI"
    if _PYTHON_QUERY_RE.search(search_text) and _PYTHON_ROLE_RE.search(search_text):
        return "python"
    return query


def normalize_ai_classification_query(query: str) -> str:
    """Объединить равнозначные формулировки AI-роли для классификатора."""
    normalized = " ".join(query.strip().split())
    if _AI_EQUIVALENT_ROLE_RE.fullmatch(normalized):
        return "AI разработчик"
    return query
