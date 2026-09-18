from __future__ import annotations

import re

_PYTHON_QUERY_RE = re.compile(r"(?<!\w)python(?:\s*[23](?:\.\d+)?)?(?!\w)", re.IGNORECASE)
_PYTHON_ROLE_RE = re.compile(
    r"(?<!\w)(?:developer|dev|programmer|programming|engineer|"
    r"разработ\w*|програм\w*|прогром\w*|инженер\w*)(?!\w)",
    re.IGNORECASE,
)


def normalize_hh_search_query(query: str) -> str:
    """Заменить название Python-роли на широкий запрос по Python."""
    query = query.strip()
    search_text = " ".join(query.split())
    if _PYTHON_QUERY_RE.search(search_text) and _PYTHON_ROLE_RE.search(search_text):
        return "python"
    return query
