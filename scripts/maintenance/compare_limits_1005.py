"""Повторяет выбранные пачки сохранённых описаний с двумя лимитами."""

import asyncio
import json
from pathlib import Path
from time import monotonic

from src.agents.hh.classification.llm import LlmHhVacancyBatchAnalyzer, build_relevance_prompt
from src.agents.hh.models import HhVacancy
from src.config import load_settings


async def main() -> None:
    source = Path("logs/hh-debug/20261005-130136-ai/description-extraction.jsonl")
    source_text = await asyncio.to_thread(source.read_text, encoding="utf-8")
    rows = [json.loads(line) for line in source_text.splitlines()]
    output_path = Path("logs/hh-debug/limit-comparison-20261005.jsonl")
    settings = load_settings()
    for offset in (30, 45, 35):
        batch_rows = rows[offset : offset + 5]
        vacancies = [
            HhVacancy(title=row["title"], url=row["url"]).model_copy(
                update={"description": row["description"]}
            )
            for row in batch_rows
        ]
        for limit in (8192,):
            analyzer = LlmHhVacancyBatchAnalyzer(
                settings.model_copy(update={"agent_max_output_tokens": limit})
            )
            started = monotonic()
            record = {
                "source_run": "20261005-130136-ai",
                "original_query": "AI инженер",
                "effective_query": "AI разработчик",
                "offset": offset,
                "indexes": [row["index"] for row in batch_rows],
                "model": settings.openrouter_model,
                "limit": limit,
            }
            try:
                result = await asyncio.wait_for(
                    analyzer._agent.run(
                        build_relevance_prompt(query="AI разработчик", vacancies=vacancies)
                    ),
                    timeout=180,
                )
                decisions = result.output.decisions
                usage = result.usage
                record.update(
                    status="success",
                    output_tokens=usage.output_tokens,
                    input_tokens=usage.input_tokens,
                    decisions=[decision.model_dump() for decision in decisions],
                    complete=sorted(decision.index for decision in decisions)
                    == list(range(len(vacancies))),
                )
            except Exception as exc:  # noqa: BLE001
                record.update(status="error", error_type=type(exc).__name__, error=str(exc))
            record["duration_seconds"] = monotonic() - started
            line = json.dumps(record, ensure_ascii=False) + "\n"
            await asyncio.to_thread(_append_text, output_path, line)
            print({key: value for key, value in record.items() if key != "decisions"}, flush=True)


def _append_text(path: Path, value: str) -> None:
    with path.open("a", encoding="utf-8") as output:
        output.write(value)


if __name__ == "__main__":
    asyncio.run(main())
