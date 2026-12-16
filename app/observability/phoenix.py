"""Opt-in Arize Phoenix tracing for DocMind LangChain calls."""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)
_TRACER_PROVIDER = None


def configure_phoenix() -> None:
    """Register Phoenix tracing only when PHOENIX_ENABLED is truthy.

    For Phoenix Cloud, PHOENIX_API_KEY is translated into the client headers
    expected by Phoenix. For a local server, an API key is not required.
    """
    global _TRACER_PROVIDER

    enabled = os.getenv("PHOENIX_ENABLED", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if not enabled or _TRACER_PROVIDER is not None:
        return

    endpoint = os.getenv("PHOENIX_COLLECTOR_ENDPOINT", "").strip()
    if not endpoint:
        raise RuntimeError(
            "PHOENIX_ENABLED=true requires PHOENIX_COLLECTOR_ENDPOINT."
        )

    api_key = os.getenv("PHOENIX_API_KEY", "").strip()
    if api_key:
        os.environ.setdefault("PHOENIX_CLIENT_HEADERS", f"api_key={api_key}")

    try:
        from phoenix.otel import register
    except ImportError as exc:
        raise RuntimeError(
            "Phoenix is enabled but dependencies are missing. "
            "Install requirements-observability.txt."
        ) from exc

    _TRACER_PROVIDER = register(
        project_name=os.getenv("PHOENIX_PROJECT_NAME", "docmind"),
        endpoint=endpoint,
        auto_instrument=True,
        batch=True,
    )
    logger.info(
        "Phoenix tracing enabled for project %s",
        os.getenv("PHOENIX_PROJECT_NAME", "docmind"),
    )
