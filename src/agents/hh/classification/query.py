from __future__ import annotations

import re

_AI_EQUIVALENT_ROLE_RE = re.compile(
    r"^(?:ai|ии)[\s-]+(?:инженер|разработчик|автоматизатор)$|"
    r"^(?:инженер|разработчик|автоматизатор)[\s-]+(?:ai|ии)$",
    re.IGNORECASE,
)


def normalize_ai_classification_query(query: str) -> str:
    """Объединить равнозначные формулировки AI-роли для классификатора."""
    normalized = " ".join(query.strip().split())
    if _AI_EQUIVALENT_ROLE_RE.fullmatch(normalized):
        return "AI разработчик"
    return query
