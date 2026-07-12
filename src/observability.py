from __future__ import annotations

import base64
import logging
import os
from collections.abc import Callable

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from pydantic_ai import Agent, InstrumentationSettings

from src.config import Settings

logger = logging.getLogger(__name__)


def configure_langfuse(
    settings: Settings,
    *,
    instrument_agents: Callable[[InstrumentationSettings], None] = Agent.instrument_all,
) -> bool:
    if not settings.langfuse_enabled:
        logger.info("Langfuse tracing is disabled.")
        return False

    if not settings.langfuse_is_configured:
        logger.warning(
            "Langfuse tracing is enabled, but LANGFUSE_PUBLIC_KEY, "
            "LANGFUSE_SECRET_KEY or LANGFUSE_BASE_URL is missing."
        )
        return False

    public_key = settings.langfuse_public_key.get_secret_value()
    secret_key = settings.langfuse_secret_key.get_secret_value()
    base_url = settings.langfuse_base_url
    auth = base64.b64encode(f"{public_key}:{secret_key}".encode()).decode()
    otlp_base_endpoint = f"{base_url}/api/public/otel"
    traces_endpoint = f"{otlp_base_endpoint}/v1/traces"
    otlp_headers = f"Authorization=Basic {auth},x-langfuse-ingestion-version=4"

    os.environ["LANGFUSE_PUBLIC_KEY"] = public_key
    os.environ["LANGFUSE_SECRET_KEY"] = secret_key
    os.environ["LANGFUSE_BASE_URL"] = base_url
    os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = otlp_base_endpoint
    os.environ["OTEL_EXPORTER_OTLP_HEADERS"] = otlp_headers
    os.environ["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = traces_endpoint
    os.environ["OTEL_EXPORTER_OTLP_TRACES_HEADERS"] = otlp_headers
    os.environ["OTEL_EXPORTER_OTLP_TRACES_PROTOCOL"] = "http/protobuf"
    os.environ.setdefault("OTEL_SERVICE_NAME", "agent-hh")

    tracer_provider = TracerProvider(
        resource=Resource.create({"service.name": os.environ["OTEL_SERVICE_NAME"]})
    )
    tracer_provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(
                endpoint=traces_endpoint,
                headers={
                    "Authorization": f"Basic {auth}",
                    "x-langfuse-ingestion-version": "4",
                },
            )
        )
    )
    trace.set_tracer_provider(tracer_provider)

    instrument_agents(InstrumentationSettings(tracer_provider=tracer_provider))
    logger.info("Langfuse tracing is configured for %s.", traces_endpoint)
    return True
