from __future__ import annotations

from contextvars import ContextVar, Token
from pathlib import Path

from src.agents.schemas import AgentAttachment

_current_attachments: ContextVar[list[AgentAttachment] | None] = ContextVar(
    "current_agent_attachments",
    default=None,
)


def begin_attachment_collection() -> Token[list[AgentAttachment] | None]:
    return _current_attachments.set([])


def add_attachment(path: Path, *, filename: str | None = None) -> None:
    attachments = _current_attachments.get()
    if attachments is None:
        return
    attachments.append(AgentAttachment(path=path, filename=filename))


def get_current_attachments() -> list[AgentAttachment]:
    attachments = _current_attachments.get()
    if attachments is None:
        return []
    return list(attachments)


def end_attachment_collection(token: Token[list[AgentAttachment] | None]) -> None:
    _current_attachments.reset(token)
