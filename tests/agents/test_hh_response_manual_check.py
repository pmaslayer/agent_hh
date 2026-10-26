from __future__ import annotations

from types import SimpleNamespace

import pytest
from src.agents.hh.response.interaction.manual_check import (
    HhResponseStop,
    respond_with_manual_check,
)
from src.agents.hh.shared.models import HhCollectionPolicy


@pytest.mark.asyncio
async def test_manual_check_resumes_same_vacancy_after_user_solves_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = SimpleNamespace(url="https://hh.ru/vacancy/1")
    calls = 0
    checks = 0
    notifications: list[str] = []

    async def respond() -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise HhResponseStop("HH просит ручную проверку")
        return "отклик отправлен"

    async def notify(text: str) -> None:
        notifications.append(text)

    async def body_text(page: object) -> str:
        return "страница вакансии"

    async def check(page: object, policy: HhCollectionPolicy) -> str | None:
        nonlocal checks
        checks += 1
        return "HH просит ручную проверку" if checks == 1 else None

    monkeypatch.setattr("src.agents.hh.response.interaction.manual_check.get_body_text", body_text)
    monkeypatch.setattr(
        "src.agents.hh.response.interaction.manual_check.wait_for_manual_check_resolution", check
    )

    result = await respond_with_manual_check(
        page=page,
        url=page.url,
        policy=HhCollectionPolicy(manual_check_timeout_ms=1000, manual_check_poll_ms=1),
        respond=respond,
        notifier=notify,
    )

    assert result == "отклик отправлен"
    assert calls == 2
    assert len(notifications) == 1
    assert page.url in notifications[0]
    assert "открытом Chromium" in notifications[0]


@pytest.mark.asyncio
async def test_manual_check_timeout_preserves_stop_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = SimpleNamespace(url="https://hh.ru/vacancy/1")
    notifications: list[str] = []

    async def respond() -> str:
        raise HhResponseStop("HH просит ручную проверку")

    async def notify(text: str) -> None:
        notifications.append(text)

    async def body_text(page: object) -> str:
        return "страница вакансии"

    async def check(page: object, policy: HhCollectionPolicy) -> str:
        return "HH просит ручную проверку"

    monkeypatch.setattr("src.agents.hh.response.interaction.manual_check.get_body_text", body_text)
    monkeypatch.setattr(
        "src.agents.hh.response.interaction.manual_check.wait_for_manual_check_resolution", check
    )

    with pytest.raises(HhResponseStop, match="Время ожидания ручной проверки"):
        await respond_with_manual_check(
            page=page,
            url=page.url,
            policy=HhCollectionPolicy(manual_check_timeout_ms=10, manual_check_poll_ms=1),
            respond=respond,
            notifier=notify,
        )

    assert len(notifications) == 1
