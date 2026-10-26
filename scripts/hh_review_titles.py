"""Готовит список названий, которые ещё требуют ручной разметки."""

from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path

from src.agents.hh.classification.relevance import _script_decision

_TITLE_RE = re.compile(r"^###\s+\d+\.\s+(.+)$", re.MULTILINE)


def _title_key(title: str) -> str:
    return " ".join(title.casefold().replace("ё", "е").split())


def build_review_document(
    *,
    irrelevant_report: str,
    relevant_report: str,
    query: str,
    reviewed_documents: tuple[str, ...] = (),
) -> str:
    reviewed_keys = {
        _title_key(line[6:].rsplit(" — ", 1)[0])
        for document in reviewed_documents
        for line in document.splitlines()
        if line[:6].casefold() in ("- [x] ", "- [ ] ")
    }
    records: dict[str, tuple[str, Counter[str]]] = {}
    total = 0
    excluded = 0
    already_reviewed = 0
    for status, report in (("irrelevant", irrelevant_report), ("relevant", relevant_report)):
        for match in _TITLE_RE.finditer(report):
            total += 1
            title = " ".join(match.group(1).split())
            decision = _script_decision(query=query, title=title)
            if decision is not None and decision["relevant"] is False:
                excluded += 1
                continue
            key = _title_key(title)
            if key in reviewed_keys:
                already_reviewed += 1
                continue
            if key not in records:
                records[key] = (title, Counter())
            records[key][1][status] += 1

    only_irrelevant = []
    mixed = []
    only_relevant = []
    for record in records.values():
        counts = record[1]
        if counts["irrelevant"] and counts["relevant"]:
            mixed.append(record)
        elif counts["irrelevant"]:
            only_irrelevant.append(record)
        else:
            only_relevant.append(record)
    for group in (only_irrelevant, mixed, only_relevant):
        group.sort(key=lambda record: (-sum(record[1].values()), record[0].casefold()))

    lines = [
        "# Названия вакансий для ручной проверки",
        "",
        f"Запрос: {query}.",
        f"Всего записей: {total}. Уже отклонено скриптом: {excluded}. "
        f"Ранее просмотрено: {already_reviewed}.",
        f"Осталось записей: {total - excluded - already_reviewed}; "
        f"уникальных названий: {len(records)}.",
        "Повторы объединены без учёта регистра, различия «ё»/«е» и лишних пробелов.",
        "",
        "Отметьте `[x]` у названий, которые следует добавить в список автоматического отказа.",
        "",
        f"## Только в нерелевантном отчёте ({len(only_irrelevant)})",
        "",
    ]
    for title, counts in only_irrelevant:
        lines.append(f"- [ ] {title} — {counts['irrelevant']}")
    lines.extend(["", f"## Встречались в обоих отчётах ({len(mixed)})", ""])
    for title, counts in mixed:
        lines.append(
            f"- [ ] {title} — нерелевантно: {counts['irrelevant']}; "
            f"релевантно: {counts['relevant']}"
        )
    lines.extend(["", f"## Только в релевантном отчёте ({len(only_relevant)})", ""])
    for title, counts in only_relevant:
        lines.append(f"- [ ] {title} — {counts['relevant']}")
    return "\n".join([*lines, ""])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--irrelevant", type=Path, required=True)
    parser.add_argument("--relevant", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--query", default="AI разработчик")
    parser.add_argument("--reviewed", type=Path, action="append", default=[])
    args = parser.parse_args()
    document = build_review_document(
        irrelevant_report=args.irrelevant.read_text(encoding="utf-8"),
        relevant_report=args.relevant.read_text(encoding="utf-8"),
        query=args.query,
        reviewed_documents=tuple(path.read_text(encoding="utf-8") for path in args.reviewed),
    )
    args.output.write_text(document, encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
