from __future__ import annotations

from typing import Any

from src.agents.hh.page import get_body_text

_VACANCY_DESCRIPTION_SELECTORS = (
    '[data-qa="vacancy-description"]',
    '[data-qa="vacancy-description-html"]',
    '[data-qa*="vacancy-description"]',
    ".vacancy-description",
    ".vacancy-section",
)
_VACANCY_HEADER_FIELDS = (
    (
        "\u041d\u0430\u0437\u0432\u0430\u043d\u0438\u0435",
        ('[data-qa="vacancy-title"]', '[data-qa="bloko-header-1"]', "h1"),
    ),
    (
        "\u041a\u043e\u043c\u043f\u0430\u043d\u0438\u044f",
        ('[data-qa="vacancy-company-name"]', '[data-qa="company-name"]'),
    ),
    (
        "\u0417\u0430\u0440\u043f\u043b\u0430\u0442\u0430",
        ('[data-qa="vacancy-salary"]', '[data-qa="vacancy-compensation"]'),
    ),
    ("\u041e\u043f\u044b\u0442", ('[data-qa="vacancy-experience"]',)),
    (
        "\u0417\u0430\u043d\u044f\u0442\u043e\u0441\u0442\u044c",
        ('[data-qa="vacancy-view-employment-mode"]', '[data-qa="vacancy-view-employment"]'),
    ),
    (
        "\u0413\u0440\u0430\u0444\u0438\u043a",
        ('[data-qa="vacancy-view-work-schedule"]', '[data-qa="vacancy-view-schedule"]'),
    ),
)
_VACANCY_BODY_START_MARKERS = (
    "\u0422\u0440\u0435\u0431\u0443\u0435\u043c\u044b\u0439 \u043e\u043f\u044b\u0442",
    "\u041e\u043f\u044b\u0442 \u0440\u0430\u0431\u043e\u0442\u044b",
    "\u041e\u043f\u0438\u0441\u0430\u043d\u0438\u0435",
    "\u041e\u0431\u044f\u0437\u0430\u043d\u043d\u043e\u0441\u0442\u0438",
    "\u041c\u044b \u0438\u0449\u0435\u043c",
    "\u041a\u043e\u043c\u0430\u043d\u0434\u0430",
    "\u0412\u0430\u043a\u0430\u043d\u0441\u0438\u044f",
)
_VACANCY_BODY_END_MARKERS = (
    (
        "\u0417\u0430\u0434\u0430\u0439\u0442\u0435 \u0432\u043e\u043f\u0440\u043e\u0441 "
        "\u0440\u0430\u0431\u043e\u0442\u043e\u0434\u0430\u0442\u0435\u043b\u044e"
    ),
    "\u0410\u0434\u0440\u0435\u0441",
    (
        "\u0412\u0430\u043a\u0430\u043d\u0441\u0438\u044f "
        "\u043e\u043f\u0443\u0431\u043b\u0438\u043a\u043e\u0432\u0430\u043d\u0430"
    ),
    "\u041e\u0442\u043a\u043b\u0438\u043a\u043d\u0443\u0442\u044c\u0441\u044f",
    "\u041f\u043e\u0445\u043e\u0436\u0438\u0435 \u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0438",
    "\u0412\u0430\u043c \u043c\u043e\u0433\u0443\u0442 \u043f\u043e\u0434\u043e\u0439\u0442\u0438",
    "\u0414\u0440\u0443\u0433\u0438\u0435 \u0432\u0430\u043a\u0430\u043d\u0441\u0438\u0438",
    "HeadHunter",
)


async def extract_clean_hh_vacancy_text(page: Any) -> str:
    dom_text = await _extract_clean_vacancy_text_from_dom(page)
    if dom_text:
        return dom_text
    return _trim_hh_vacancy_body_text(await get_body_text(page))


async def _extract_clean_vacancy_text_from_dom(page: Any) -> str:
    evaluate = getattr(page, "evaluate", None)
    if evaluate is None:
        return ""
    header_fields = [
        {"label": label, "selectors": list(selectors)}
        for label, selectors in _VACANCY_HEADER_FIELDS
    ]
    try:
        result = await evaluate(
            r"""
            ({ descriptionSelectors, headerFields }) => {
                const normalize = (value) => (value || '').replace(/\s+/g, ' ').trim();
                const pickText = (selectors) => {
                    for (const selector of selectors) {
                        const element = document.querySelector(selector);
                        if (!element) continue;
                        const text = normalize(element.innerText || element.textContent || '');
                        if (text) return text;
                    }
                    return '';
                };
                const description = pickText(descriptionSelectors);
                if (!description) return '';
                const headerLines = [];
                for (const field of headerFields) {
                    const value = pickText(field.selectors);
                    if (value && value !== description) {
                        headerLines.push(`${field.label}: ${value}`);
                    }
                }
                return [...headerLines, '', description].filter(Boolean).join('\n');
            }
            """,
            {
                "descriptionSelectors": list(_VACANCY_DESCRIPTION_SELECTORS),
                "headerFields": header_fields,
            },
        )
    except Exception:  # noqa: BLE001
        return ""
    if not isinstance(result, str):
        return ""
    return _normalize_vacancy_text(result)


def _trim_hh_vacancy_body_text(text: str) -> str:
    normalized = _normalize_vacancy_text(text)
    if not normalized:
        return ""

    start_index = _find_earliest_marker_index(normalized, _VACANCY_BODY_START_MARKERS)
    if start_index is None:
        return normalized

    trimmed = normalized[start_index:]
    end_index = _find_earliest_marker_index(trimmed, _VACANCY_BODY_END_MARKERS)
    if end_index is not None and end_index > 0:
        trimmed = trimmed[:end_index]
    return trimmed.strip()


def _find_earliest_marker_index(text: str, markers: tuple[str, ...]) -> int | None:
    normalized_text = text.lower()
    indexes = [index for marker in markers if (index := normalized_text.find(marker.lower())) != -1]
    if not indexes:
        return None
    return min(indexes)


def _normalize_vacancy_text(text: str) -> str:
    lines = [" ".join(line.split()) for line in text.splitlines()]
    clean_lines: list[str] = []
    previous_blank = False
    for line in lines:
        if not line:
            if not previous_blank and clean_lines:
                clean_lines.append("")
            previous_blank = True
            continue
        clean_lines.append(line)
        previous_blank = False
    return "\n".join(clean_lines).strip()
