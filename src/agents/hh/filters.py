from __future__ import annotations

from urllib.parse import urlencode

from src.agents.hh.models import HhSearchRequest

AREA_CODES = {
    "москва": "1",
    "санкт-петербург": "2",
    "спб": "2",
    "россия": "113",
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
    if request.only_remote is True:
        params["schedule"] = "remote"

    area_code = resolve_area(request.area)
    if area_code:
        params["area"] = area_code
    elif request.area:
        warnings.append(f"Регион не применен: {request.area}.")

    experience_code = resolve_experience(request.experience)
    if experience_code:
        params["experience"] = experience_code
    elif request.experience:
        warnings.append(f"Опыт не применен: {request.experience}.")

    return f"https://hh.ru/search/vacancy?{urlencode(params)}"


def resolve_area(area: str | None) -> str | None:
    if not area:
        return None
    normalized = area.strip().lower()
    if normalized.isdigit():
        return normalized
    return AREA_CODES.get(normalized)


def resolve_experience(experience: str | None) -> str | None:
    if not experience:
        return None
    normalized = experience.strip().lower().replace(" ", "")
    if experience in EXPERIENCE_CODES.values():
        return experience
    return EXPERIENCE_CODES.get(experience.strip().lower()) or EXPERIENCE_CODES.get(normalized)
