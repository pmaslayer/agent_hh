from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from src.agents.hh.response.interaction.window_monitor import (
    HhResponseWindowMonitor,
    UnknownResponseWindow,
)
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow

from tests.agents.test_hh_response import FakeResponsePage, FakeResponseRunner


class MonitorPage:
    def __init__(self, events: list[dict[str, Any]]) -> None:
        self.events = events
        self.url = "https://hh.ru/vacancy/1"
        self.screenshots: list[tuple[str, bool]] = []
        self.scripts: list[str] = []
        self.handlers: dict[str, Any] = {}

    async def add_init_script(self, script: str) -> None:
        self.scripts.append(script)

    def on(self, name: str, callback: Any) -> None:
        self.handlers[name] = callback

    async def evaluate(self, _script: str) -> list[dict[str, Any]]:
        events, self.events = self.events, []
        return events

    async def screenshot(self, *, path: str, full_page: bool) -> None:
        self.screenshots.append((path, full_page))
        await asyncio.to_thread(Path(path).write_bytes, b"png")


@pytest.mark.asyncio
async def test_monitor_saves_unknown_window_diagnostic_and_screenshot(tmp_path: Path) -> None:
    page = MonitorPage(
        [
            {
                "id": 1,
                "text": "Новая проверка",
                "html": "<section>Новая проверка</section>",
                "known": False,
            }
        ]
    )
    monitor = HhResponseWindowMonitor(page, tmp_path)
    await monitor.start()
    monitor.set_stage("перед следующим откликом")

    with pytest.raises(UnknownResponseWindow) as caught:
        await monitor.check("https://hh.ru/vacancy/1")

    diagnostic = caught.value.debug_path.parent
    assert "перед следующим откликом" in (diagnostic / "unknown-window.txt").read_text(
        encoding="utf-8"
    )
    assert "Новая проверка" in (diagnostic / "unknown-window.txt").read_text(encoding="utf-8")
    assert "<section>Новая проверка</section>" in (diagnostic / "unknown-window.html").read_text(
        encoding="utf-8"
    )
    assert (diagnostic / "unknown-window.png").exists()
    assert page.screenshots == [(str(diagnostic / "unknown-window.png"), False)]
    assert "MutationObserver" in page.scripts[0]


@pytest.mark.asyncio
async def test_monitor_ignores_known_response_form_and_relocation_warning(tmp_path: Path) -> None:
    page = MonitorPage(
        [
            {
                "id": 1,
                "text": "Выберите резюме",
                "html": "<form><button>Продолжить</button></form>",
                "known": True,
            },
            {
                "id": 2,
                "text": "Подтвердить отклик",
                "html": '<div data-qa="relocation-warning-confirm">окно</div>',
                "known": False,
            },
        ]
    )
    monitor = HhResponseWindowMonitor(page, tmp_path)

    await monitor.check("https://hh.ru/vacancy/1")

    assert not await asyncio.to_thread(lambda: list(tmp_path.rglob("unknown-window.txt")))


@pytest.mark.asyncio
async def test_workflow_stops_before_opening_next_vacancy_on_unknown_window(tmp_path: Path) -> None:
    class WorkflowPage(FakeResponsePage):
        def __init__(self) -> None:
            super().__init__()
            self.monitor_batches: list[list[dict[str, Any]]] = [
                [],
                [
                    {
                        "id": 1,
                        "text": "Новая проверка",
                        "html": "<div>Новая проверка</div>",
                        "known": False,
                    }
                ],
            ]

        async def add_init_script(self, _script: str) -> None:
            pass

        def on(self, _name: str, _callback: Any) -> None:
            pass

        async def evaluate(self, script: str, arg: object | None = None) -> Any:
            if "__hhResponseWindowMonitor" in script:
                return self.monitor_batches.pop(0) if self.monitor_batches else []
            return await super().evaluate(script, arg)

        async def screenshot(self, *, path: str, full_page: bool) -> None:
            assert full_page is False
            await asyncio.to_thread(Path(path).write_bytes, b"png")

    report = tmp_path / "report.md"
    report.write_text(
        "- URL: https://hh.ru/vacancy/1\n- URL: https://hh.ru/vacancy/2\n", encoding="utf-8"
    )
    page = WorkflowPage()
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        response_debug_enabled=True,
        response_debug_dir=tmp_path / "hh-debug",
    )

    result = await workflow.run(str(report))

    assert page.goto_urls == ["https://hh.ru/vacancy/1"]
    assert "Пропущено: 1" in result
    assert "неизвестное окно" in result
    assert list((tmp_path / "hh-debug" / "responses").glob("*/unknown-window.png"))
