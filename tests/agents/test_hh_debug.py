from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from src.agents.hh import HhSearchRequest, HhSearchWorkflow

from tests.agents.hh_helpers import FakeHhBrowserRunner, FakePage


@pytest.mark.asyncio
async def test_hh_workflow_saves_debug_report_without_returning_it(tmp_path: Path) -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        parse_debug_enabled=True,
        parse_debug_dir=tmp_path,
    )

    report = await workflow.run_on_page(page, HhSearchRequest(query="python", limit=1))

    assert "Python Developer" in report
    assert "HH debug report" not in report
    assert "cards_found" not in report
    assert "raw_text" not in report

    debug_files = await asyncio.to_thread(lambda: list(tmp_path.glob("*-hh-parse.txt")))
    assert len(debug_files) == 1
    debug_report = await asyncio.to_thread(debug_files[0].read_text, encoding="utf-8")
    source_files = await asyncio.to_thread(lambda: list(tmp_path.glob("*-hh-source.html")))
    assert len(source_files) == 1
    source_html = await asyncio.to_thread(source_files[0].read_text, encoding="utf-8")
    assert 'data-qa="vacancy-serp__vacancy"' in source_html
    assert "HH debug report" in debug_report
    assert "cards_found: 3" in debug_report
    assert "rows_after_filter: 2" in debug_report
    assert "rows_returned_to_llm: 2" in debug_report
    assert 'title: Python Developer | selector: [data-qa="serp-item__title"]' in debug_report
    assert "included: false" in debug_report
    assert "drop_reason: missing title, url" in debug_report
    assert "raw_text: Broken Card" in debug_report
