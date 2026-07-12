from __future__ import annotations

from pathlib import Path

import pytest
from src.config import Settings, get_settings, load_settings


def test_settings_supports_llm_aliases(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "telegram-token")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:password@localhost/db")
    monkeypatch.setenv("LLM_API_KEY", "llm-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://openrouter.ai/api/v1/")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")

    settings = Settings(_env_file=None)

    assert settings.openrouter_api_key.get_secret_value() == "llm-key"
    assert settings.openrouter_base_url == "https://openrouter.ai/api/v1"
    assert settings.openrouter_model == "openai/gpt-4o-mini"
    assert settings.async_database_url.startswith("postgresql+asyncpg://")


def test_settings_turns_empty_proxy_into_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "telegram-token")
    monkeypatch.setenv("TELEGRAM_PROXY_URL", "")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:password@localhost/db")
    monkeypatch.setenv("LLM_API_KEY", "llm-key")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")

    settings = Settings(_env_file=None)

    assert settings.telegram_proxy_url is None


def test_settings_normalizes_langfuse_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "telegram-token")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:password@localhost/db")
    monkeypatch.setenv("LLM_API_KEY", "llm-key")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "https://langfuse.example.local/")

    settings = Settings(_env_file=None)

    assert settings.langfuse_base_url == "https://langfuse.example.local"
    assert settings.langfuse_is_configured is True


def test_load_settings_raises_clear_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    for name in (
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_PROXY_URL",
        "DATABASE_URL",
        "OPENROUTER_API_KEY",
        "OPENROUTER_BASE_URL",
        "OPENROUTER_MODEL",
        "LLM_API_KEY",
        "LLM_BASE_URL",
        "LLM_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)

    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="Не хватает переменных окружения"):
        load_settings()
    get_settings.cache_clear()
