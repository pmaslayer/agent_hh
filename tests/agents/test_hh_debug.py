from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from src.agents.hh import HhSearchRequest, HhSearchWorkflow
from src.agents.hh.shared.models import HhCollectionPolicy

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

    run_dirs = await asyncio.to_thread(
        lambda: [path for path in tmp_path.iterdir() if path.is_dir()]
    )
    assert len(run_dirs) == 1
    run_dir = run_dirs[0]
    description_log = run_dir / "description-extraction.jsonl"
    assert description_log.exists()
    assert description_log.read_text(encoding="utf-8") == ""
    readable_description_log = run_dir / "description-extraction.md"
    assert readable_description_log.read_text(encoding="utf-8") == (
        "# Журнал извлечения описаний вакансий\n\n"
    )

    meta = await asyncio.to_thread((run_dir / "meta.txt").read_text, encoding="utf-8")
    assert "query: python" in meta
    assert "limit: 10" in meta
    assert "start_url: https://hh.ru/search/vacancy?text=python" in meta

    debug_report = await asyncio.to_thread(
        (run_dir / "page-001-report.txt").read_text,
        encoding="utf-8",
    )
    source_html = await asyncio.to_thread(
        (run_dir / "page-001-source.html").read_text,
        encoding="utf-8",
    )
    assert 'data-qa="vacancy-serp__vacancy"' in source_html
    assert "HH debug report" in debug_report
    assert "cards_found: 3" in debug_report
    assert "rows_after_filter: 2" in debug_report
    assert "rows_returned_to_llm: 2" in debug_report
    assert 'title: Python Developer | selector: [data-qa="serp-item__title"]' in debug_report
    assert "included: false" in debug_report
    assert "drop_reason: missing title, url" in debug_report
    assert "raw_text: Broken Card" in debug_report


@pytest.mark.asyncio
async def test_hh_debug_directory_is_kept_in_detailed_result(tmp_path: Path) -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        parse_debug_enabled=True,
        parse_debug_dir=tmp_path,
    )

    result = await workflow.run_on_page_detailed(page, HhSearchRequest(query="python", limit=1))

    assert result.debug_run_directory is not None
    assert result.debug_run_directory.parent == tmp_path
    assert "debug_run_directory" not in result.model_dump()


@pytest.mark.asyncio
async def test_hh_debug_does_not_create_artifacts_when_disabled(tmp_path: Path) -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        parse_debug_enabled=False,
        parse_debug_dir=tmp_path,
    )

    await workflow.run_on_page(page, HhSearchRequest(query="python", limit=1))

    assert await asyncio.to_thread(lambda: list(tmp_path.iterdir())) == []


@pytest.mark.asyncio
async def test_hh_debug_run_directory_uses_readable_query_slug(tmp_path: Path) -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        parse_debug_enabled=True,
        parse_debug_dir=tmp_path,
    )

    await workflow.run_on_page(page, HhSearchRequest(query="Python Developer", limit=10))

    run_dirs = await asyncio.to_thread(
        lambda: [path for path in tmp_path.iterdir() if path.is_dir()]
    )
    assert len(run_dirs) == 1
    assert "python-developer" in run_dirs[0].name


class DebugPaginatedPage(FakePage):
    def __init__(self) -> None:
        super().__init__()
        self.html_by_page = [
            '<html><body><div data-qa="vacancy-serp__vacancy">First</div></body></html>',
            '<html><body><div data-qa="vacancy-serp__vacancy">Second</div></body></html>',
        ]
        self.next_url_calls = 0

    async def content(self) -> str:
        return self.html_by_page[self._page_index()]

    async def evaluate(self, script: str) -> Any:
        scroll_result = self.evaluate_scroll(script)
        if scroll_result is not None:
            return scroll_result
        self.evaluate_calls += 1
        page_index = self._page_index()
        if "window.scrollTo" in script:
            self.scroll_calls += 1
            return 1
        if "pager-next" in script:
            self.next_url_calls += 1
            if page_index == 0:
                return "https://hh.ru/search/vacancy?text=python&page=1"
            return None
        if "rows_after_filter" in script:
            vacancy_index = page_index + 1
            return {
                "cards_found": 1,
                "rows_before_filter": 1,
                "rows_after_filter": 1,
                "rows": [
                    {
                        "index": 1,
                        "card_selector": '[data-qa="vacancy-serp__vacancy"]',
                        "title": {
                            "value": f"Vacancy {vacancy_index}",
                            "selector": '[data-qa="serp-item__title"]',
                        },
                        "company": {"value": f"Company {vacancy_index}", "selector": None},
                        "salary": {"value": "", "selector": None},
                        "location": {"value": "Remote", "selector": None},
                        "url": {
                            "value": f"https://hh.ru/vacancy/{vacancy_index}",
                            "selector": 'a[data-qa="serp-item__title"]',
                        },
                        "included": True,
                        "drop_reason": None,
                        "raw_text": f"Vacancy {vacancy_index} raw text",
                    }
                ],
            }
        raise AssertionError(f"Unexpected script: {script}")

    def _page_index(self) -> int:
        return min(max(len(self.goto_calls) - 1, 0), 1)


@pytest.mark.asyncio
async def test_hh_debug_saves_multiple_pages_inside_single_run_directory(tmp_path: Path) -> None:
    page = DebugPaginatedPage()
    workflow = HhSearchWorkflow(
        vacancy_limit=20,
        browser_runner=FakeHhBrowserRunner(page),
        parse_debug_enabled=True,
        parse_debug_dir=tmp_path,
        collection_policy=HhCollectionPolicy(use_ui_search=False),
    )

    await workflow.run_on_page(page, HhSearchRequest(query="python", limit=20))

    root_files = await asyncio.to_thread(
        lambda: [path for path in tmp_path.iterdir() if path.is_file()]
    )
    run_dirs = await asyncio.to_thread(
        lambda: [path for path in tmp_path.iterdir() if path.is_dir()]
    )
    assert root_files == []
    assert len(run_dirs) == 1
    run_dir = run_dirs[0]
    assert (run_dir / "page-001-report.txt").exists()
    assert (run_dir / "page-001-source.html").exists()
    assert (run_dir / "page-002-report.txt").exists()
    assert (run_dir / "page-002-source.html").exists()
    assert not (tmp_path / "page-001-report.txt").exists()


@pytest.mark.asyncio
async def test_hh_debug_meta_includes_selected_published_period(tmp_path: Path) -> None:
    page = FakePage()
    workflow = HhSearchWorkflow(
        vacancy_limit=10,
        browser_runner=FakeHhBrowserRunner(page),
        parse_debug_enabled=True,
        parse_debug_dir=tmp_path,
    )

    await workflow.run_on_page(page, HhSearchRequest(query="python", published_period="week"))

    run_dirs = await asyncio.to_thread(
        lambda: [path for path in tmp_path.iterdir() if path.is_dir()]
    )
    meta = await asyncio.to_thread((run_dirs[0] / "meta.txt").read_text, encoding="utf-8")
    assert "published_period: 7" in meta
