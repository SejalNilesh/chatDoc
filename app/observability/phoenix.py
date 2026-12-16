"""Opt-in Arize Phoenix tracing for DocMind LangChain calls."""
from __future__ import annotations
import logging
import os

logger = logging.getLogger(__name__)
_TRACER_PROVIDER = None

def configure_phoenix() -> None:
    """Register Phoenix tracing only when PHOENIX_ENABLED is truthy.

    Configure PHOENIX_COLLECTOR_ENDPOINT and, for Phoenix Cloud, PHOENIX_API_KEY.
    Batch export keeps span delivery off the synchronous request path.
    """
    global _TRACER_PROVIDER
    enabled = os.getenv("PHOENIX_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
    if not enabled or _TRACER_PROVIDER is not None:
        return
    endpoint = os.getenv("PHOENIX_COLLECTOR_ENDPOINT", "").strip()
    if not endpoint:
        raise RuntimeError("PHOENIX_ENABLED=true requires PHOENIX_COLLECTOR_ENDPOINT.")
    try:
        from phoenix.otel import register
    except ImportError as exc:
        raise RuntimeError("Phoenix is enabled but dependencies are missing. Install requirements-observability.txt.") from exc
    _TRACER_PROVIDER = register(
        endpoint=endpoint,
        project_name=os.getenv("PHOENIX_PROJECT_NAME", "docmind"),
        auto_instrument=True,
        batch=True,
    )
    logger.info("Phoenix tracing enabled for project %s", os.getenv("PHOENIX_PROJECT_NAME", "docmind"))