"""Разовый полный прогон запроса с сохранением результата и замеров границы."""

import asyncio
import json
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from opentelemetry import trace
from src.agents.agent import build_agent
from src.agents.artifacts import begin_attachment_collection, get_current_attachments
from src.agents.schemas import AgentDependencies
from src.browser.human_behavior import PAGE_SCROLL_POSITION, HumanBehavior
from src.config import Settings
from src.observability import configure_langfuse

DEBUG_DIR = Path("logs/browser-debug")


async def main():
    await asyncio.to_thread(DEBUG_DIR.mkdir, parents=True, exist_ok=True)
    settings = Settings()
    settings.hh_parse_debug_enabled = True
    settings.hh_search_timeout_ms = max(settings.effective_hh_search_timeout_ms, 60_000)
    logging.basicConfig(
        level=logging.INFO,
        handlers=[
            logging.FileHandler(DEBUG_DIR / "e2e-scroll.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    configure_langfuse(settings)
    boundaries = []
    original = HumanBehavior.scroll_to_bottom

    async def measured(self, page, timeout_ms):
        confirmed = await original(self, page, timeout_ms)
        position = await page.evaluate(PAGE_SCROLL_POSITION)
        measurement = {"url": page.url, "подтверждено": confirmed, "координаты": position}
        boundaries.append(measurement)
        trace.get_current_span().add_event(
            "hh.bottom",
            {
                "url": page.url,
                "confirmed": confirmed,
                "scrollY": position[1],
                "maximumY": position[2],
            },
        )
        trace.get_current_span().set_attribute(
            "hh.bottom_checks", json.dumps(boundaries, ensure_ascii=False)
        )
        return confirmed

    HumanBehavior.scroll_to_bottom = measured
    begin_attachment_collection()
    started = time.monotonic()
    with trace.get_tracer("hh.e2e").start_as_current_span("hh-scroll-e2e") as span:
        trace_id = format(span.get_span_context().trace_id, "032x")
        await asyncio.to_thread(
            (DEBUG_DIR / "e2e-scroll-trace.txt").write_text,
            trace_id,
            encoding="utf-8",
        )
        result = await build_agent(settings).run(
            "найди 100 вакансий Python разработчика",
            deps=AgentDependencies(
                telegram_chat_id=0, telegram_user_id=None, username=None, first_name=None
            ),
        )
        attachments = [str(item.path) for item in get_current_attachments()]
        summary = {
            "запрос": "найди 100 вакансий Python разработчика",
            "ответ": result.output,
            "отчёты": attachments,
            "замеры_границы": boundaries,
            "время_сек": round(time.monotonic() - started, 2),
            "trace_id": trace_id,
            "таймаут_прокрутки_мс": settings.effective_hh_search_timeout_ms,
        }
        span.set_attribute("hh.e2e_result", json.dumps(summary, ensure_ascii=False))
        await asyncio.to_thread(
            (DEBUG_DIR / "e2e-scroll-result.json").write_text,
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    trace.get_tracer_provider().force_flush()


asyncio.run(main())
