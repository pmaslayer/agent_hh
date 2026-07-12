from __future__ import annotations

import base64
import os

import pytest
from pydantic_ai import InstrumentationSettings
from src.config import Settings
from src.observability import configure_langfuse


def make_settings(**values: object) -> Settings:
    defaults = {
        "telegram_bot_token": "telegram-token",
        "database_url": "postgresql://user:password@localhost/db",
        "openrouter_api_key": "llm-key",
        "openrouter_model": "openai/gpt-4o-mini",
    }
    defaults.update(values)
    return Settings(_env_file=None, **defaults)


def test_configure_langfuse_uses_self_hosted_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "LANGFUSE_BASE_URL",
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "OTEL_EXPORTER_OTLP_HEADERS",
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
        "OTEL_EXPORTER_OTLP_TRACES_HEADERS",
        "OTEL_EXPORTER_OTLP_TRACES_PROTOCOL",
        "OTEL_SERVICE_NAME",
    ):
        monkeypatch.delenv(name, raising=False)

    instrumentation_settings: list[InstrumentationSettings] = []
    tracer_providers: list[object] = []
    monkeypatch.setattr("src.observability.trace.set_tracer_provider", tracer_providers.append)
    settings = make_settings(
        langfuse_public_key="pk-test",
        langfuse_secret_key="sk-test",
        langfuse_base_url="https://langfuse.example.local/",
    )

    configured = configure_langfuse(settings, instrument_agents=instrumentation_settings.append)

    auth = base64.b64encode(b"pk-test:sk-test").decode()
    assert configured is True
    assert len(instrumentation_settings) == 1
    assert instrumentation_settings[0].tracer is not None
    assert len(tracer_providers) == 1
    assert settings.langfuse_base_url == "https://langfuse.example.local"
    assert os.environ["LANGFUSE_BASE_URL"] == "https://langfuse.example.local"
    assert os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] == (
        "https://langfuse.example.local/api/public/otel"
    )
    assert os.environ["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] == (
        "https://langfuse.example.local/api/public/otel/v1/traces"
    )
    assert os.environ["OTEL_EXPORTER_OTLP_HEADERS"] == (
        f"Authorization=Basic {auth},x-langfuse-ingestion-version=4"
    )
    assert os.environ["OTEL_EXPORTER_OTLP_TRACES_HEADERS"] == (
        f"Authorization=Basic {auth},x-langfuse-ingestion-version=4"
    )
    assert os.environ["OTEL_EXPORTER_OTLP_TRACES_PROTOCOL"] == "http/protobuf"
    assert os.environ["OTEL_SERVICE_NAME"] == "agent-hh"


def test_configure_langfuse_skips_when_disabled() -> None:
    calls: list[object] = []
    settings = make_settings(langfuse_enabled=False)

    configured = configure_langfuse(settings, instrument_agents=calls.append)

    assert configured is False
    assert calls == []
