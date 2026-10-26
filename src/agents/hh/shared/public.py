"""Общие типы и проверки для сценариев HH."""

from src.agents.hh.shared.checks import (
    LOGIN_HINT,
    MANUAL_CHECK_HEADLESS_HINT,
    MANUAL_CHECK_HINT,
    MANUAL_CHECK_TIMEOUT_HINT,
    get_body_text,
    get_page_content,
    requires_manual_check,
    requires_manual_login,
)
from src.agents.hh.shared.models import (
    HhBrowserRunner,
    HhCollectionPolicy,
    HhSearchRequest,
    HhSearchResult,
    HhVacancy,
    HhWorkflow,
)
from src.agents.hh.shared.policy import (
    collection_policy_from_settings,
    find_visible_locator_by_role,
    find_visible_locator_by_selectors,
    find_visible_locator_by_text,
    is_visible,
)
from src.agents.hh.shared.utils import deduplicate_by_url, vacancy_url_key

__all__ = [
    "LOGIN_HINT",
    "MANUAL_CHECK_HEADLESS_HINT",
    "MANUAL_CHECK_HINT",
    "MANUAL_CHECK_TIMEOUT_HINT",
    "HhBrowserRunner",
    "HhCollectionPolicy",
    "HhSearchRequest",
    "HhSearchResult",
    "HhVacancy",
    "HhWorkflow",
    "collection_policy_from_settings",
    "deduplicate_by_url",
    "find_visible_locator_by_role",
    "find_visible_locator_by_selectors",
    "find_visible_locator_by_text",
    "get_body_text",
    "get_page_content",
    "is_visible",
    "requires_manual_check",
    "requires_manual_login",
    "vacancy_url_key",
]
