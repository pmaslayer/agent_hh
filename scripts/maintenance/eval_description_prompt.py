"""Сравнение промптов на полных описаниях одного сохранённого прогона HH."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from src.agents.hh.classification.llm import LlmHhVacancyBatchAnalyzer
from src.agents.hh.models import HhVacancy
from src.config import Settings

SOURCE = Path("logs/hh-debug/20261004-125406-ai/description-extraction.jsonl")
OUTPUT_DIR = Path("logs/hh-debug/20261004-125406-ai")
QUERY = "AI разработчик"
EXPECTED_POSITIVE = {85, 104, 318, 332}
CONTROLS = (
    (
        "контент",
        "Создатель AI-контента",
        "Создавать тексты и изображения с помощью ChatGPT и Midjourney для соцсетей. "
        "Обязанностей по разработке программ, внедрению AI в процессы и автоматизации нет.",
    ),
    (
        "продажи",
        "Менеджер по продажам AI-продукта",
        "Искать клиентов, проводить презентации AI-сервиса, заключать договоры "
        "и выполнять план продаж. Разработки и автоматизации процессов нет.",
    ),
    (
        "ассистент",
        "Ассистент руководителя",
        "Вести календарь, готовить документы, организовывать встречи. "
        "Иногда пользоваться ChatGPT для черновиков писем. Разработки и автоматизации нет.",
    ),
)


async def main(stage: str) -> None:
    source_text = await asyncio.to_thread(SOURCE.read_text, encoding="utf-8")
    records = [json.loads(line) for line in source_text.splitlines()]
    assert len(records) == 32
    assert all(item["status"] == "success" and item["description"] for item in records)
    assert EXPECTED_POSITIVE <= {item["index"] for item in records}

    cases = [
        (
            str(item["index"]),
            HhVacancy(title=item["title"], url=item["url"], description=item["description"]),
        )
        for item in records
    ]
    cases.extend(
        (
            name,
            HhVacancy(title=title, url=f"https://example.org/{name}", description=description),
        )
        for name, title, description in CONTROLS
    )
    settings = Settings().model_copy(
        update={
            "openrouter_model": "qwen3.6-35b-a3b",
            "openrouter_fallback_model": None,
            "agent_max_output_tokens": 8192,
            "agent_request_timeout_seconds": 180.0,
        }
    )
    analyzer = LlmHhVacancyBatchAnalyzer(settings)
    decisions: dict[str, dict[str, object]] = {}
    for start in range(0, len(cases), 5):
        batch = cases[start : start + 5]
        result = await analyzer.analyze(query=QUERY, vacancies=[vacancy for _, vacancy in batch])
        indexes = [item.index for item in result.decisions]
        if sorted(indexes) != list(range(len(batch))):
            raise ValueError(f"Некорректные индексы решений: {indexes}")
        for item in result.decisions:
            key = batch[item.index][0]
            decisions[key] = {"relevant": item.relevant, "reason": item.reason}
        print(f"{stage}: обработано {len(decisions)}/{len(cases)}", flush=True)

    output = {
        "source": str(SOURCE),
        "query": QUERY,
        "model": "qwen3.6-35b-a3b",
        "expected_positive": sorted(EXPECTED_POSITIVE),
        "expected_negative": [item[0] for item in CONTROLS],
        "decisions": decisions,
    }
    target = OUTPUT_DIR / f"description-prompt-{stage}.json"
    await asyncio.to_thread(
        target.write_text,
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Результат: {target}", flush=True)
    if stage == "updated":
        failures = [
            str(index) for index in EXPECTED_POSITIVE if not decisions[str(index)]["relevant"]
        ]
        failures += [name for name, _, _ in CONTROLS if decisions[name]["relevant"]]
        if failures:
            raise AssertionError(f"Не пройдены контрольные случаи: {', '.join(failures)}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
