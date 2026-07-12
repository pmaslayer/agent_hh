from __future__ import annotations

from pydantic import BaseModel


class TelegramUserData(BaseModel):
    telegram_id: int
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None
