from __future__ import annotations

import re
from pathlib import Path

from src.agents.hh.utils import vacancy_url_key

_VACANCY_URL_RE = re.compile(r"^\s*-\s*URL:\s*(https://hh\.ru/vacancy/[^\s)>\]]+)", re.M)
_TRAILING_PUNCTUATION = ".,;:"


def extract_hh_vacancy_urls_from_markdown(report_path: str) -> list[str]:
    path = Path(report_path).expanduser()
    if path.suffix.lower() != ".md":
        raise ValueError("Нужен markdown-файл с расширением `.md`.")
    if not path.exists():
        raise ValueError(f"Файл не найден: {report_path}")
    if not path.is_file():
        raise ValueError(f"Путь не является файлом: {report_path}")

    text = path.read_text(encoding="utf-8")
    urls: list[str] = []
    seen: set[str] = set()
    for match in _VACANCY_URL_RE.finditer(text):
        normalized = vacancy_url_key(match.group(1).strip().rstrip(_TRAILING_PUNCTUATION))
        if normalized.startswith("https://hh.ru/vacancy/") and normalized not in seen:
            seen.add(normalized)
            urls.append(normalized)

    if not urls:
        raise ValueError(
            "В markdown-файле не найдены строки вида `- URL: https://hh.ru/vacancy/...`."
        )
    return urls
