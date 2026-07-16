from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from src.agents.hh.models import HhSearchRequest

AREA_CODES = {
    "москва": "1",
    "санкт-петербург": "2",
    "спб": "2",
    "россия": "113",
}

PUBLISHED_PERIOD_DAYS = {
    1: 1,
    3: 3,
    7: 7,
    "1": 1,
    "3": 3,
    "7": 7,
    "day": 1,
    "за сутки": 1,
    "three_days": 3,
    "three days": 3,
    "за три дня": 3,
    "week": 7,
    "за неделю": 7,
}
PUBLISHED_PERIOD_ALL_TIME = {
    "all_time",
    "all time",
    "за все время",
    "за всё время",
}

EXPERIENCE_CODES = {
    "нет опыта": "noExperience",
    "без опыта": "noExperience",
    "noexperience": "noExperience",
    "no_experience": "noExperience",
    "1-3": "between1And3",
    "от 1 до 3": "between1And3",
    "between1and3": "between1And3",
    "3-6": "between3And6",
    "от 3 до 6": "between3And6",
    "between3and6": "between3And6",
    "6+": "moreThan6",
    "более 6": "moreThan6",
    "morethan6": "moreThan6",
}


def build_search_url(request: HhSearchRequest, warnings: list[str]) -> str:
    params = {"text": request.query, "order_by": "publication_time"}
    params.update(_explicit_filter_params(request, warnings))

    return f"https://hh.ru/search/vacancy?{urlencode(params)}"


def build_clean_results_url(
    current_url: str,
    request: HhSearchRequest,
    warnings: list[str],
) -> str:
    parsed_url = urlsplit(current_url)
    current_params = dict(parse_qsl(parsed_url.query, keep_blank_values=False))
    params = {
        "text": current_params.get("text") or request.query,
        "order_by": "publication_time",
    }
    params.update(_explicit_filter_params(request, warnings))
    query = urlencode(params)
    return urlunsplit(("https", "hh.ru", "/search/vacancy", query, ""))


def resolve_area(area: str | None) -> str | None:
    if not area:
        return None
    raw_area = area.strip()
    normalized = raw_area.lower()
    if normalized.isdigit():
        return normalized
    restored = _restore_utf8_mojibake(raw_area).lower()
    return AREA_CODES.get(normalized) or AREA_CODES.get(restored)


def _restore_utf8_mojibake(value: str) -> str:
    try:
        return value.encode("cp1251").decode("utf-8")
    except UnicodeError:
        return value


def resolve_experience(experience: str | None) -> str | None:
    if not experience:
        return None
    normalized = experience.strip().lower().replace(" ", "")
    if experience in EXPERIENCE_CODES.values():
        return experience
    return EXPERIENCE_CODES.get(experience.strip().lower()) or EXPERIENCE_CODES.get(normalized)


def resolve_published_period(
    published_period: str | int | None,
    warnings: list[str],
) -> int | None:
    if published_period is None:
        return None
    if isinstance(published_period, str):
        normalized_period = " ".join(published_period.strip().lower().split())
        if not normalized_period or normalized_period in PUBLISHED_PERIOD_ALL_TIME:
            return None
        period_days = PUBLISHED_PERIOD_DAYS.get(normalized_period)
    else:
        normalized_period = published_period
        period_days = PUBLISHED_PERIOD_DAYS.get(published_period)
    if period_days is not None:
        return period_days
    _append_warning_once(warnings, f"Период публикации не применен: {published_period}.")
    return None


def _explicit_filter_params(request: HhSearchRequest, warnings: list[str]) -> dict[str, str]:
    params: dict[str, str] = {}
    if request.only_remote is True:
        params["schedule"] = "remote"

    published_period_days = resolve_published_period(request.published_period, warnings)
    if published_period_days is not None:
        params["period"] = str(published_period_days)

    area_code = resolve_area(request.area)
    if area_code:
        params["area"] = area_code
    elif request.area:
        _append_warning_once(warnings, f"Регион не применен: {request.area}.")

    experience_code = resolve_experience(request.experience)
    if experience_code:
        params["experience"] = experience_code
    elif request.experience:
        _append_warning_once(warnings, f"Опыт не применен: {request.experience}.")
    return params


def _append_warning_once(warnings: list[str], message: str) -> None:
    if message not in warnings:
        warnings.append(message)
