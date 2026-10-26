from pathlib import Path

import pytest
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow

from tests.agents.test_hh_response import FakeResponsePage, FakeResponseRunner


@pytest.mark.asyncio
async def test_hh_response_workflow_confirms_other_country_warning(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    warning_selector = 'button[data-qa="relocation-warning-confirm"]'
    page = FakeResponsePage()
    page.visible_selectors.add(warning_selector)
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))
    assert result

    assert ("click", warning_selector, {"timeout": 12_000}) in page.actions
    assert "100%" in result


@pytest.mark.asyncio
async def test_hh_response_workflow_skips_other_country_warning_without_success_marker(
    tmp_path: Path,
) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    warning_selector = 'button[data-qa="relocation-warning-confirm"]'
    page = FakeResponsePage(after_relocation_confirm_text="Python developer")
    page.visible_selectors.add(warning_selector)
    workflow = HhVacancyResponseWorkflow(
        browser_runner=FakeResponseRunner(page),
        response_debug_enabled=True,
        response_debug_dir=tmp_path / "hh-debug",
    )

    result = await workflow.run(str(report))
    assert result

    assert "Debug:" in result
    warning_click = page.actions.index(("click", warning_selector, {"timeout": 12_000}))
    assert not any(
        action[0] == "click" and "vacancy-response" in action[1]
        for action in page.actions[warning_click + 1 :]
    )
    details = next((tmp_path / "hh-debug" / "responses").glob("*/response-report.txt"))
    saved = details.read_text(encoding="utf-8")
    assert "success_marker=False" in saved
    assert "warning_still_visible=False" in saved


@pytest.mark.asyncio
async def test_hh_response_workflow_does_not_confirm_missing_other_country_warning(
    tmp_path: Path,
) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage()
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    await workflow.run(str(report))

    assert not any(
        action[0] == "click" and "relocation-warning-confirm" in action[1]
        for action in page.actions
    )
