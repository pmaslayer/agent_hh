from __future__ import annotations

from pathlib import Path

import pytest
from src.agents.hh.response.interaction import log as response_question_log


@pytest.fixture(autouse=True)
def isolate_hh_response_question_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        response_question_log,
        "QUESTION_LOG_PATH",
        tmp_path / "hh-response-questions.md",
    )
