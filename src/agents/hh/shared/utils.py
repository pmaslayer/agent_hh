from __future__ import annotations

from collections.abc import Callable
from urllib.parse import urlsplit


def vacancy_url_key(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
    return url.rstrip("/")


def deduplicate_by_url[T](items: list[T], get_url: Callable[[T], str]) -> list[T]:
    seen: set[str] = set()
    unique: list[T] = []
    for item in items:
        key = vacancy_url_key(get_url(item))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique
