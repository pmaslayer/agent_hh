from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from src.common import TelegramUserData


class AgentAttachment(BaseModel):
    path: Path
    filename: str | None = None


@dataclass(frozen=True)
class AgentDependencies:
    telegram_chat_id: int
    telegram_user_id: int | None
    username: str | None
    first_name: str | None
    manual_check_notifier: Callable[[str], Awaitable[None]] | None = None


class AgentRequest(BaseModel):
    chat_id: int
    user: TelegramUserData | None = None
    text: str = Field(min_length=1)
    manual_check_notifier: Callable[[str], Awaitable[None]] | None = Field(
        default=None, exclude=True, repr=False
    )


class AgentReply(BaseModel):
    text: str
    attachments: list[AgentAttachment] = Field(default_factory=list)
    history_json: list[dict[str, Any]] = Field(default_factory=list)
