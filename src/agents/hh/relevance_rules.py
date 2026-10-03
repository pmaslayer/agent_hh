from __future__ import annotations

import re

_STRICT_ROLES = "qa devops sre dba sysadmin security manager sales hr marketing designer teacher"


def has_incompatible_role(query_roles: set[str], title_roles: set[str]) -> bool:
    if not query_roles or not title_roles:
        return False
    for title_role in title_roles.intersection(_STRICT_ROLES.split()):
        if title_role not in query_roles:
            return True
    for query_role in query_roles:
        compatible = ROLE_COMPATIBILITY.get(query_role, {query_role})
        if title_roles.intersection(compatible):
            continue
        if title_roles.intersection(_STRICT_ROLES.split()):
            return True
    return False


ROLE_COMPATIBILITY: dict[str, set[str]] = {
    "developer": {
        "developer",
        "backend",
        "frontend",
        "fullstack",
        "mobile",
        "data_engineer",
        "data_scientist",
    },
    "backend": {"developer", "backend", "fullstack", "data_engineer"},
    "frontend": {"developer", "frontend", "fullstack"},
    "fullstack": {"developer", "backend", "frontend", "fullstack"},
    "mobile": {"developer", "mobile"},
    "data_engineer": {"developer", "backend", "data_engineer"},
    "analyst": {"analyst", "data_scientist"},
    "data_scientist": {"developer", "data_scientist", "analyst"},
}

ROLE_MATCHES: dict[str, set[str]] = {
    "developer": {
        "developer",
        "backend",
        "frontend",
        "fullstack",
        "mobile",
        "data_engineer",
        "data_scientist",
    },
    "backend": {"backend", "fullstack"},
    "frontend": {"frontend", "fullstack"},
    "fullstack": {"fullstack"},
    "mobile": {"mobile"},
    "data_engineer": {"data_engineer"},
    "analyst": {"analyst", "data_scientist"},
    "data_scientist": {"data_scientist"},
}

_UNRELATED_TITLES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<!\w)кассир\w*(?!\w)"), "кассира"),
    (
        re.compile(r"(?<!\w)(?:smm|смм)[\s/-]+(?:специалист|менеджер|маркетолог)\d*(?!\w)"),
        "SMM-специалиста",
    ),
    (re.compile(r"(?<!\w)бухгалтер\w*(?!\w)"), "бухгалтера"),
    (re.compile(r"(?<!\w)(?:агент|брокер)\s+по\s+недвижимости(?!\w)"), "агента по недвижимости"),
    (re.compile(r"(?<!\w)менеджер\s+назначения\s+встреч(?!\w)"), "менеджера назначения встреч"),
    (re.compile(r"(?<!\w)кредитн\w*\s+специалист(?!\w)"), "кредитного специалиста"),
    (
        re.compile(
            r"(?<!\w)(?:менеджер|консультант|специалист|сотрудник)\s+в\s+отделение\s+банка(?!\w)"
        ),
        "сотрудника отделения банка",
    ),
    (re.compile(r"(?<!\w)руководител\w*\s+сети\s+отделений(?!\w)"), "руководителя сети отделений"),
    (
        re.compile(r"(?<!\w)менеджер\s+по\s+(?:активным\s+)?продажам(?!\w)"),
        "менеджера по продажам",
    ),
    (re.compile(r"(?<!\w)sales\s+manager(?!\w)"), "менеджера по продажам"),
    (
        re.compile(r"(?<!\w)customer\s+(?:care|support)\s+(?:agent|specialist|manager)(?!\w)"),
        "сотрудника поддержки клиентов",
    ),
    (re.compile(r"(?<!\w)(?:vip\s+)?support\s+manager(?!\w)"), "сотрудника поддержки клиентов"),
    (
        re.compile(
            r"(?<!\w)(?:менеджер|специалист|супервайзер)\s+(?:службы\s+)?поддержки\s+клиентов(?!\w)"
        ),
        "сотрудника поддержки клиентов",
    ),
    (re.compile(r"(?<!\w)оператор\s+контакт\s+центра(?!\w)"), "оператора контакт-центра"),
)

_TECHNICAL_ROLES = {
    "developer",
    "backend",
    "frontend",
    "fullstack",
    "mobile",
    "data_engineer",
    "analyst",
    "data_scientist",
    "qa",
    "devops",
    "sre",
    "dba",
    "sysadmin",
    "security",
}
_TECHNICAL_HINT_RE = re.compile(
    r"(?<!\w)(?:разметк\w*\s+данных|техническ\w*|technical|tech|it|айти)(?!\w)"
)
_AI_TITLE_HINT_RE = re.compile(r"gpt|нейросет\w*|neural|genai|generative")


def unrelated_ai_developer_title(
    *, normalized_title: str, has_ai_context: bool, technologies: set[str], roles: set[str]
) -> str | None:
    if (
        has_ai_context
        or _AI_TITLE_HINT_RE.search(normalized_title)
        or technologies
        or roles.intersection(_TECHNICAL_ROLES)
        or _TECHNICAL_HINT_RE.search(normalized_title)
    ):
        return None
    for pattern, role in _UNRELATED_TITLES:
        if pattern.search(normalized_title):
            return role
    return None
