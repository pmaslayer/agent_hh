from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from src.common import TelegramUserData


@dataclass(frozen=True)
class AgentDependencies:
    telegram_chat_id: int
    telegram_user_id: int | None
    username: str | None
    first_name: str | None


class AgentRequest(BaseModel):
    chat_id: int
    user: TelegramUserData | None = None
    text: str = Field(min_length=1)


class AgentReply(BaseModel):
    text: str
    history_json: list[dict[str, Any]] = Field(default_factory=list)
