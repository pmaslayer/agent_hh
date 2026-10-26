from __future__ import annotations

import re
from typing import NamedTuple

from src.agents.hh.classification.negative_titles import is_confirmed_negative_ai_developer_title
from src.agents.hh.classification.query import normalize_ai_classification_query
from src.agents.hh.classification.unrelated_titles import unrelated_ai_developer_title

_TOKEN_RE = re.compile(r"[\w+#.]+", re.UNICODE)
_TEXT_RE = re.compile(r"[^\w+#.]+", re.UNICODE)

_TECHNOLOGY_ALIASES: dict[str, tuple[str, ...]] = {
    "python": ("python", "python3", "пайтон"),
    "javascript": ("javascript", "js", "ecmascript", "джаваскрипт"),
    "typescript": ("typescript", "ts", "тайпскрипт"),
    "java": ("java", "джава"),
    "cpp": ("c++", "cpp", "с++", "си плюс плюс"),
    "csharp": ("c#", "c sharp", "csharp", "с#", "сишарп"),
    "golang": ("golang", "go"),
    "php": ("php",),
    "ruby": ("ruby",),
    "kotlin": ("kotlin",),
    "swift": ("swift",),
    "1c": ("1c", "1с", "1 с"),
    "sql": ("sql",),
    "react": ("react", "react.js", "реакт"),
    "angular": ("angular",),
    "nodejs": ("node.js", "nodejs", "node js"),
    "django": ("django",),
    "fastapi": ("fastapi",),
    "ai": ("ai", "ии", "искусственный интеллект"),
    "ml": ("ml", "machine learning", "машинное обучение"),
    "llm": ("llm", "large language model", "большие языковые модели"),
    "rag": ("rag",),
}

_ROLE_ALIASES: dict[str, tuple[str, ...]] = {
    "developer": (
        "developer",
        "software engineer",
        "software developer",
        "engineer",
        "разработчик",
        "программист",
        "инженер-программист",
        "инженер разработчик",
        "инженер-разработчик",
    ),
    "backend": ("backend", "back end", "бэкенд", "бекенд", "серверная разработка"),
    "frontend": ("frontend", "front end", "фронтенд", "клиентская разработка"),
    "fullstack": ("fullstack", "full stack", "фулстек"),
    "mobile": ("mobile developer", "мобильный разработчик", "ios developer", "android developer"),
    "data_engineer": ("data engineer", "инженер данных"),
    "analyst": ("analyst", "аналитик", "data analyst", "аналитик данных"),
    "data_scientist": ("data scientist", "дата саентист", "специалист по data science"),
    "qa": ("qa", "qa automation", "тестировщик", "tester", "инженер по тестированию"),
    "devops": ("devops", "dev ops", "девопс"),
    "sre": ("sre", "site reliability", "инженер надежности"),
    "dba": ("dba", "database administrator", "администратор баз данных"),
    "sysadmin": ("sysadmin", "system administrator", "системный администратор"),
    "security": ("security engineer", "инженер по безопасности", "кибербезопасность"),
    "manager": ("manager", "менеджер", "руководитель", "product manager", "project manager"),
    "sales": ("sales", "sales manager", "продажи", "менеджер по продажам"),
    "hr": ("hr", "human resources", "рекрутер", "подбор персонала"),
    "marketing": ("marketing", "маркетинг", "маркетолог"),
    "designer": ("designer", "дизайнер"),
    "teacher": ("teacher", "преподаватель", "учитель", "тренер"),
}


_IGNORED_QUERY_WORDS = {
    "a",
    "and",
    "для",
    "в",
    "и",
    "ищу",
    "на",
    "по",
    "с",
    "senior",
    "middle",
    "junior",
    "lead",
    "стажер",
    "стажёр",
    "старший",
    "младший",
}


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


def _script_decision(*, query: str, title: str) -> dict[str, object] | None:
    query = normalize_ai_classification_query(query)
    query_profile = _build_profile(query)
    title_profile = _build_profile(title)
    ai_context = _is_ai_context_query(query)

    if ai_context and "developer" in query_profile.roles:
        normalized_title = _normalize_text(title)
        if _needs_ai_description_by_title(normalized_title):
            return None

    if (
        ai_context
        and "frontend" in title_profile.roles
        and not title_profile.roles.intersection({"backend", "fullstack"})
        and "frontend" not in query_profile.roles
    ):
        return {
            "relevant": False,
            "reason": "Основная должность — frontend-разработчик вне запроса на AI-фронтенд.",
            "method": "script",
        }

    if query_profile.roles == {"developer"} and ai_context:
        if is_confirmed_negative_ai_developer_title(title):
            return {
                "relevant": False,
                "reason": "Название отмечено как нерелевантное для AI-разработчика.",
                "method": "script",
            }

    if ai_context and "developer" in query_profile.roles:
        unrelated_role = unrelated_ai_developer_title(
            normalized_title=_normalize_text(title),
            technologies=title_profile.technologies,
            roles=title_profile.roles,
        )
        if unrelated_role is not None:
            return {
                "relevant": False,
                "reason": f"В названии указана должность {unrelated_role} вне разработки AI.",
                "method": "script",
            }

    if not ai_context and has_incompatible_role(query_profile.roles, title_profile.roles):
        return {
            "relevant": False,
            "reason": "В названии указана несовместимая роль.",
            "method": "script",
        }
    if not ai_context and query_profile.technologies and title_profile.technologies:
        if not query_profile.technologies.intersection(title_profile.technologies):
            return {
                "relevant": False,
                "reason": "В названии указана другая технология.",
                "method": "script",
            }

    if ai_context and not title_profile.roles.intersection(ROLE_MATCHES):
        return None

    missing_technologies = query_profile.technologies - title_profile.technologies
    missing_roles = {
        role
        for role in query_profile.roles
        if not title_profile.roles.intersection(ROLE_MATCHES.get(role, {role}))
    }
    missing_terms = query_profile.terms - title_profile.terms
    if (
        not missing_technologies
        and not missing_roles
        and not missing_terms
        and not (
            ai_context and "developer" in query_profile.roles and _is_qa_or_1c_title(title_profile)
        )
    ):
        return {
            "relevant": True,
            "reason": "Все значимые части запроса найдены в названии.",
            "method": "script",
        }
    return None


def _needs_ai_description_by_title(normalized_title: str) -> bool:
    return bool(
        re.search(
            r"(?<!\w)(?:ассистент\w*|помощник\w*|assistant|"
            r"системн\w*\s+администратор\w*|sysadmin|system\s+administrator)(?!\w)",
            normalized_title,
        )
    )


def needs_description_for_ai_assistant_or_sysadmin(*, query: str, title: str) -> bool:
    normalized_query = normalize_ai_classification_query(query)
    return normalized_query == "AI разработчик" and _needs_ai_description_by_title(
        _normalize_text(title)
    )


def needs_description_for_ai_qa_or_1c(*, query: str, title: str) -> bool:
    return normalize_ai_classification_query(query) == "AI разработчик" and _is_qa_or_1c_title(
        _build_profile(title)
    )


def _is_qa_or_1c_title(profile: _Profile) -> bool:
    return "qa" in profile.roles or "1c" in profile.technologies


class _Profile(NamedTuple):
    technologies: set[str]
    roles: set[str]
    terms: set[str]


def _build_profile(value: str) -> _Profile:
    normalized = _normalize_text(value)
    technologies, technology_words = _find_aliases(normalized, _TECHNOLOGY_ALIASES)
    roles, role_words = _find_aliases(normalized, _ROLE_ALIASES)
    covered_words = technology_words | role_words
    terms = {
        token
        for token in _TOKEN_RE.findall(normalized)
        if token not in covered_words and token not in _IGNORED_QUERY_WORDS and len(token) > 1
    }
    return _Profile(technologies=technologies, roles=roles, terms=terms)


def _find_aliases(
    normalized: str,
    aliases_by_concept: dict[str, tuple[str, ...]],
) -> tuple[set[str], set[str]]:
    concepts: set[str] = set()
    covered_words: set[str] = set()
    for concept, aliases in aliases_by_concept.items():
        for alias in sorted(aliases, key=len, reverse=True):
            alias_normalized = _normalize_text(alias)
            if _contains_alias(normalized, alias_normalized):
                concepts.add(concept)
                covered_words.update(_TOKEN_RE.findall(alias_normalized))
                break
    return concepts, covered_words


def _contains_alias(text: str, alias: str) -> bool:
    pattern = re.escape(alias).replace(r"\ ", r"\s+")
    return re.search(rf"(?<![\w]){pattern}(?![\w])", text, re.UNICODE) is not None


def _normalize_text(value: str) -> str:
    normalized = value.casefold().replace("ё", "е")
    return _TEXT_RE.sub(" ", normalized).strip()


def _is_ai_context_query(value: str) -> bool:
    normalized = _normalize_text(value)
    technologies, _ = _find_aliases(normalized, _TECHNOLOGY_ALIASES)
    return (
        bool(technologies.intersection({"ai", "ml", "llm", "rag"}))
        or re.search(r"(?<![\w])(?:automat|автоматиз)\w*(?![\w])", normalized) is not None
    )


def needs_description_for_ai_product_growth(*, query: str, title: str) -> bool:
    """Не отклонять по названию рост AI-продукта с неизвестными обязанностями."""
    query_profile = _build_profile(query)
    title_profile = _build_profile(title)
    if "developer" not in query_profile.roles or not _is_ai_context_query(query):
        return False
    if not title_profile.technologies.intersection({"ai", "ml", "llm", "rag"}):
        return False
    if title_profile.roles.intersection({"marketing", "sales", "hr"}):
        return False
    words = _TOKEN_RE.findall(_normalize_text(title))
    return any(word.startswith(("продукт", "product")) for word in words) and any(
        word.startswith(("рост", "growth")) for word in words
    )
