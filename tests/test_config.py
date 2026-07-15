from __future__ import annotations

from pathlib import Path

import pytest
from src.config import Settings, get_settings, load_settings


def set_required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "telegram-token")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:password@localhost/db")
    monkeypatch.setenv("LLM_API_KEY", "llm-key")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")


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
    assert settings.openrouter_fallback_model == "qwen3.6-35b-a3b"
    assert settings.async_database_url.startswith("postgresql+asyncpg://")
    assert settings.agent_request_timeout_seconds == 60
    assert settings.browser_agent_enabled is False
    assert settings.browser_max_steps == 20
    assert settings.browser_timeout_ms == 30_000
    assert settings.browser_debug_enabled is False
    assert settings.browser_debug_dir == ".browser/debug"
    assert settings.hh_browser_profile_dir == ".browser/hh"
    assert settings.effective_hh_search_timeout_ms == 30_000
    assert settings.hh_vacancy_limit == 10
    assert settings.hh_parse_debug_enabled is False
    assert settings.hh_parse_debug_dir == "logs/hh-debug"
    assert settings.hh_human_scroll_enabled is True
    assert settings.hh_human_delay_min_ms == 2_000
    assert settings.hh_human_delay_max_ms == 5_000
    assert settings.hh_scroll_step_min_px == 450
    assert settings.hh_scroll_step_max_px == 900


def test_settings_supports_llm_fallback_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "custom-fallback")

    settings = Settings(_env_file=None)

    assert settings.openrouter_fallback_model == "custom-fallback"


def test_settings_turns_empty_proxy_into_none(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)
    monkeypatch.setenv("TELEGRAM_PROXY_URL", "")

    settings = Settings(_env_file=None)

    assert settings.telegram_proxy_url is None


def test_settings_normalizes_langfuse_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "https://langfuse.example.local/")

    settings = Settings(_env_file=None)

    assert settings.langfuse_base_url == "https://langfuse.example.local"
    assert settings.langfuse_is_configured is True


def test_settings_parses_browser_allowed_domains(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)
    monkeypatch.setenv("BROWSER_AGENT_ENABLED", "true")
    monkeypatch.setenv("BROWSER_HEADLESS", "true")
    monkeypatch.setenv("BROWSER_MAX_STEPS", "7")
    monkeypatch.setenv("BROWSER_ALLOWED_DOMAINS", "hh.ru, *.example.com")

    settings = Settings(_env_file=None)

    assert settings.browser_agent_enabled is True
    assert settings.browser_headless is True
    assert settings.browser_max_steps == 7
    assert settings.browser_allowed_domains == ["hh.ru", "*.example.com"]


def test_settings_reads_browser_runtime_options(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)
    monkeypatch.setenv("BROWSER_TIMEOUT_MS", "15000")
    monkeypatch.setenv("BROWSER_DEBUG_ENABLED", "true")
    monkeypatch.setenv("BROWSER_DEBUG_DIR", ".browser/custom-debug")
    monkeypatch.setenv("HH_SEARCH_TIMEOUT_MS", "25000")

    settings = Settings(_env_file=None)

    assert settings.browser_timeout_ms == 15_000
    assert settings.browser_debug_enabled is True
    assert settings.browser_debug_dir == ".browser/custom-debug"
    assert settings.browser_debug_path == Path.cwd() / ".browser" / "custom-debug"
    assert settings.hh_search_timeout_ms == 25_000
    assert settings.effective_hh_search_timeout_ms == 25_000


def test_settings_reads_hh_browser_options(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)
    monkeypatch.setenv("HH_BROWSER_PROFILE_DIR", ".browser/custom-hh")
    monkeypatch.setenv("HH_VACANCY_LIMIT", "1000")
    monkeypatch.setenv("HH_PARSE_DEBUG_ENABLED", "true")
    monkeypatch.setenv("HH_PARSE_DEBUG_DIR", "logs/custom-hh-debug")
    monkeypatch.setenv("HH_HUMAN_SCROLL_ENABLED", "false")
    monkeypatch.setenv("HH_HUMAN_DELAY_MIN_MS", "1000")
    monkeypatch.setenv("HH_HUMAN_DELAY_MAX_MS", "3000")
    monkeypatch.setenv("HH_SCROLL_STEP_MIN_PX", "300")
    monkeypatch.setenv("HH_SCROLL_STEP_MAX_PX", "700")

    settings = Settings(_env_file=None)

    assert settings.hh_browser_profile_dir == ".browser/custom-hh"
    assert settings.hh_browser_profile_path == Path.cwd() / ".browser" / "custom-hh"
    assert settings.hh_vacancy_limit == 1000
    assert settings.hh_parse_debug_enabled is True
    assert settings.hh_parse_debug_dir == "logs/custom-hh-debug"
    assert settings.hh_parse_debug_path == Path.cwd() / "logs" / "custom-hh-debug"
    assert settings.hh_human_scroll_enabled is False
    assert settings.hh_human_delay_min_ms == 1_000
    assert settings.hh_human_delay_max_ms == 3_000
    assert settings.hh_scroll_step_min_px == 300
    assert settings.hh_scroll_step_max_px == 700


def test_load_settings_raises_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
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

    monkeypatch.chdir(Path(__file__).parent)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="Не хватает переменных окружения"):
        load_settings()
    get_settings.cache_clear()
