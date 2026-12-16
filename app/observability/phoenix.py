"""Opt-in Arize Phoenix tracing for LangChain calls."""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


def configure_phoenix() -> None:
    """Register Phoenix tracing when PHOENIX_ENABLED is truthy.

    For Phoenix Cloud, set PHOENIX_COLLECTOR_ENDPOINT and
    PHOENIX_CLIENT_HEADERS (for example: api_key=<your-key>) in the runtime.
    For a self-hosted collector, point PHOENIX_COLLECTOR_ENDPOINT at its OTLP
    HTTP endpoint. This function does nothing when tracing is disabled.
    """
    enabled = os.getenv("PHOENIX_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    if not enabled:
        return

    endpoint = os.getenv("PHOENIX_COLLECTOR_ENDPOINT", "").strip()
    if not endpoint:
        raise RuntimeError(
            "PHOENIX_ENABLED is true but PHOENIX_COLLECTOR_ENDPOINT is missing."
        )

    from phoenix.otel import register
    from openinference.instrumentation.langchain import LangChainInstrumentor

    tracer_provider = register(
        endpoint=endpoint,
        project_name=os.getenv("PHOENIX_PROJECT_NAME", "docmind"),
    )
    LangChainInstrumentor().instrument(tracer_provider=tracer_provider)
    logger.info("Phoenix LangChain tracing enabled for project %s", os.getenv("PHOENIX_PROJECT_NAME", "docmind"))
