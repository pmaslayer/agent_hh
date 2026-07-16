from __future__ import annotations

from typing import Any

import pytest
from scripts.hh_login import _wait_for_login_confirmation, _wait_for_page_close


class FakeLoginPage:
    def __init__(self) -> None:
        self.waited_events: list[str] = []
        self.closed = False

    async def wait_for_event(self, event_name: str) -> None:
        self.waited_events.append(event_name)
        self.closed = True

    def is_closed(self) -> bool:
        return self.closed


@pytest.mark.asyncio
async def test_login_confirmation_uses_enter_when_stdin_is_available() -> None:
    page = FakeLoginPage()

    await _wait_for_login_confirmation(page, input_func=lambda: "")

    assert page.waited_events == []
    assert page.closed is False


@pytest.mark.asyncio
async def test_login_confirmation_waits_for_browser_close_when_stdin_is_unavailable(
    capsys: pytest.CaptureFixture[str],
) -> None:
    page = FakeLoginPage()

    def raise_eof() -> str:
        raise EOFError

    await _wait_for_login_confirmation(page, input_func=raise_eof)

    captured = capsys.readouterr()
    assert "Консольный ввод недоступен" in captured.out
    assert page.waited_events == ["close"]
    assert page.closed is True


@pytest.mark.asyncio
async def test_wait_for_page_close_supports_pages_without_close_event(monkeypatch: Any) -> None:
    class PollOnlyPage:
        def __init__(self) -> None:
            self.calls = 0

        def is_closed(self) -> bool:
            self.calls += 1
            return self.calls >= 2

    async def fake_sleep(delay: float) -> None:
        assert delay == 1

    monkeypatch.setattr("scripts.hh_login.asyncio.sleep", fake_sleep)
    page = PollOnlyPage()

    await _wait_for_page_close(page)

    assert page.calls == 2
