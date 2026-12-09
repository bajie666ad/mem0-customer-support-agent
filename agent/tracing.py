"""Langfuse observability helpers with graceful no-op fallback when unconfigured."""

from __future__ import annotations

import os
from collections.abc import Callable
from contextlib import nullcontext
from typing import Any


def is_tracing_enabled() -> bool:
    """Return True only when both Langfuse keys are configured."""
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


def observe(name: str | None = None, **kwargs: Any) -> Callable:
    """Wrap ``langfuse.observe`` as a silent no-op if Langfuse keys are absent."""
    if not is_tracing_enabled():
        def _noop_decorator(fn: Callable) -> Callable:
            return fn
        return _noop_decorator

    from langfuse import observe as _langfuse_observe
    return _langfuse_observe(name=name, **kwargs)


def trace_context(
    *,
    user_id: str | None = None,
    session_id: str | None = None,
    tags: list[str] | None = None,
):
    """Context manager propagating trace attributes when Langfuse is enabled."""
    if not is_tracing_enabled():
        return nullcontext()

    from langfuse import propagate_attributes
    return propagate_attributes(user_id=user_id, session_id=session_id, tags=tags)


def update_span_metadata(metadata: dict[str, Any]) -> None:
    """Attach metadata to the current Langfuse span if tracing is active."""
    if not is_tracing_enabled():
        return
    try:
        from langfuse import get_client
        get_client().update_current_span(metadata=metadata)
    except Exception:
        pass
