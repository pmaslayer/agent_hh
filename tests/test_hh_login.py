from __future__ import annotations

import asyncio
from typing import Any

import pytest
from scripts.hh_login import _open_login_page_and_wait


class FakeBrowserContext:
    def __init__(self) -> None:
        self.closed = asyncio.Event()
        self.waited_events: list[tuple[str, int]] = []

    async def wait_for_event(self, event_name: str, **kwargs: Any) -> None:
        self.waited_events.append((event_name, kwargs["timeout"]))
        await self.closed.wait()


class FakeLoginPage:
    def __init__(self) -> None:
        self.context = FakeBrowserContext()
        self.navigation: tuple[str, str] | None = None

    async def goto(self, url: str, *, wait_until: str) -> None:
        self.navigation = (url, wait_until)


@pytest.mark.asyncio
async def test_login_stays_open_until_browser_closes() -> None:
    page = FakeLoginPage()

    login = asyncio.create_task(_open_login_page_and_wait(page))
    await asyncio.sleep(0)

    assert page.navigation == ("https://hh.ru/account/login", "commit")
    assert page.context.waited_events == [("close", 0)]
    assert not login.done()

    page.context.closed.set()
    await login
