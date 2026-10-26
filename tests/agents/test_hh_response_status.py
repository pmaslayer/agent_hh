from __future__ import annotations

from pathlib import Path

import pytest
from src.agents.hh.response.workflow import HhVacancyResponseWorkflow, respond_to_hh_vacancy_on_page

from tests.agents.test_hh_response import FakeResponsePage, FakeResponseRunner


@pytest.mark.asyncio
async def test_hh_response_workflow_treats_already_responded_as_success(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Вы уже откликались")
    page.visible_selectors = set()
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert "- Отклик уже был отправлен: 1" in result
    assert "- Успешно: 0" in result
    assert not any(action[0] == "click" for action in page.actions)


@pytest.mark.asyncio
async def test_hh_response_workflow_stops_on_login_hint(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text("- URL: https://hh.ru/vacancy/1\n", encoding="utf-8")
    page = FakeResponsePage(text="Войдите в аккаунт, чтобы продолжить")
    page.url = "https://hh.ru/account/login"
    workflow = HhVacancyResponseWorkflow(browser_runner=FakeResponseRunner(page))

    result = await workflow.run(str(report))

    assert "- Успешно: 0" in result
    assert "- Причина завершения:" in result
    assert "python -m scripts.hh_login" in result
    assert not any(action[0] == "click" for action in page.actions)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status_text",
    ["Вы откликнулись", "Ваc пригласили", "Вам отказали"],
)
async def test_existing_hh_response_status_is_reported_without_resubmitting(
    status_text: str,
) -> None:
    page = FakeResponsePage(text=status_text)

    item = await respond_to_hh_vacancy_on_page(
        page,
        "https://hh.ru/vacancy/1",
        timeout_ms=12_000,
    )

    assert item.status == "already_responded"
    assert not any(action[0] == "click" for action in page.actions)
