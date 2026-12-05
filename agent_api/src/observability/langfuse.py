from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import logging
import sys
from typing import Any, Literal

import httpx
from langfuse import Langfuse, propagate_attributes
from loguru import logger

from src.config import get_settings

ObservationKind = Literal[
    "span",
    "generation",
    "embedding",
    "agent",
    "tool",
    "chain",
    "retriever",
    "evaluator",
    "guardrail",
]


class _NoOpObservation:
    """Safe no-op observation returned when Langfuse is disabled."""

    def update(self, **_: Any) -> "_NoOpObservation":
        return self

    def end(self, **_: Any) -> None:
        return None

    def create_event(self, **_: Any) -> None:
        return None

    def score_trace(self, **_: Any) -> None:
        return None


_NOOP_OBS = _NoOpObservation()
_langfuse_client: Langfuse | None = None


def _configure_horizontal_sdk_logs() -> None:
    """Replace narrow RichHandler formatting on Langfuse/OTel loggers with horizontal single-line output."""
    formatter = logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s:%(lineno)d | %(message)s")
    for logger_name in ("langfuse", "opentelemetry"):
        sdk_logger = logging.getLogger(logger_name)
        sdk_logger.handlers.clear()
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(formatter)
        sdk_logger.addHandler(handler)
        sdk_logger.propagate = False

    root_logger = logging.getLogger()
    for existing in list(root_logger.handlers):
        if existing.__class__.__name__ == "RichHandler":
            root_logger.removeHandler(existing)
            fallback = logging.StreamHandler(sys.stderr)
            fallback.setFormatter(formatter)
            root_logger.addHandler(fallback)


def init_langfuse() -> Langfuse | None:
    """Initialize the global Langfuse v5 client if enabled and configured."""
    global _langfuse_client
    _configure_horizontal_sdk_logs()
    settings = get_settings()

    if not settings.langfuse_enabled:
        logger.info("Langfuse observability is disabled (langfuse_enabled=false)")
        _langfuse_client = None
        return None

    secret_key = (
        settings.langfuse_secret_key.get_secret_value()
        if hasattr(settings.langfuse_secret_key, "get_secret_value")
        else settings.langfuse_secret_key
    )
    if not settings.langfuse_public_key or not secret_key:
        logger.warning("Langfuse enabled but keys are missing; running with no-op tracing")
        _langfuse_client = None
        return None

    _langfuse_client = Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=secret_key,
        base_url=settings.langfuse_base_url,
        environment=settings.langfuse_environment,
    )
    logger.info(
        "Langfuse observability initialized | base_url={} | environment={}",
        settings.langfuse_base_url,
        settings.langfuse_environment,
    )
    return _langfuse_client


def get_langfuse() -> Langfuse | None:
    return _langfuse_client


def flush_langfuse() -> None:
    if _langfuse_client is not None:
        try:
            _langfuse_client.flush()
        except Exception as exc:
            logger.warning("Langfuse flush failed: {}", exc)


def shutdown_langfuse() -> None:
    global _langfuse_client
    if _langfuse_client is not None:
        try:
            _langfuse_client.flush()
            _langfuse_client.shutdown()
        except Exception as exc:
            logger.warning("Langfuse shutdown failed: {}", exc)
        finally:
            _langfuse_client = None


def current_trace_id() -> str | None:
    if _langfuse_client is None:
        return None
    try:
        return _langfuse_client.get_current_trace_id()
    except Exception:
        return None


def get_managed_prompt(
    *,
    name: str,
    fallback: str,
    label: str = "production",
    cache_ttl_seconds: int = 60,
) -> tuple[str, Any]:
    """Fetch a text prompt from Langfuse with automatic fallback to local prompt text."""
    if _langfuse_client is None:
        return fallback, None

    try:
        prompt_client = _langfuse_client.get_prompt(
            name,
            label=label,
            type="text",
            cache_ttl_seconds=cache_ttl_seconds,
            fallback=fallback,
        )
        compiled = getattr(prompt_client, "prompt", None) or fallback
        return str(compiled), prompt_client
    except Exception as exc:
        logger.warning("Langfuse get_prompt failed for '{}'; using local fallback: {}", name, exc)
        return fallback, None


def ensure_default_prompt(
    *,
    name: str,
    prompt_text: str,
    label: str = "production",
) -> bool:
    """Seed the initial prompt in local Langfuse if it does not exist yet."""
    if _langfuse_client is None:
        return False

    try:
        _langfuse_client.get_prompt(name, label=label, type="text", max_retries=0)
        return True
    except Exception:
        try:
            _langfuse_client.create_prompt(
                name=name,
                prompt=prompt_text,
                labels=[label],
                type="text",
                commit_message="Initial system prompt seeded by ArticleAgent",
            )
            logger.info("Seeded Langfuse prompt '{}' (label={})", name, label)
            return True
        except Exception as exc:
            logger.warning("Could not seed Langfuse prompt '{}': {}", name, exc)
            return False


def score_trace(
    *,
    trace_id: str | None,
    name: str,
    value: float | int,
    data_type: Literal["NUMERIC", "BOOLEAN"] = "NUMERIC",
    comment: str | None = None,
) -> bool:
    """Record a numeric or boolean score on a Langfuse trace (single-object payload for Langfuse v3)."""
    if _langfuse_client is None or not trace_id:
        return False

    settings = get_settings()
    secret_key = (
        settings.langfuse_secret_key.get_secret_value()
        if hasattr(settings.langfuse_secret_key, "get_secret_value")
        else settings.langfuse_secret_key
    )
    if not settings.langfuse_public_key or not secret_key:
        return False

    payload: dict[str, Any] = {
        "traceId": trace_id,
        "name": name,
        "value": value,
        "dataType": data_type,
        "environment": settings.langfuse_environment,
    }
    if comment is not None:
        payload["comment"] = comment

    try:
        response = httpx.post(
            f"{settings.langfuse_base_url.rstrip('/')}/api/public/scores",
            auth=(settings.langfuse_public_key, secret_key),
            json=payload,
            timeout=5.0,
        )
        if response.is_error:
            logger.warning(
                "Langfuse score failed | name={} | status={} | body={}",
                name,
                response.status_code,
                response.text[:300],
            )
            return False
        return True
    except Exception as exc:
        logger.warning("Langfuse score failed for '{}' on trace {}: {}", name, trace_id, exc)
        return False


def check_langfuse_health() -> dict[str, object]:
    """Return non-blocking Langfuse connectivity status for /health."""
    settings = get_settings()
    if not settings.langfuse_enabled or _langfuse_client is None:
        return {
            "enabled": False,
            "status": "disabled",
            "base_url": settings.langfuse_base_url,
        }

    try:
        ok = bool(_langfuse_client.auth_check())
        return {
            "enabled": True,
            "status": "ok" if ok else "unauthorized",
            "base_url": settings.langfuse_base_url,
            "environment": settings.langfuse_environment,
        }
    except Exception as exc:
        return {
            "enabled": True,
            "status": "unreachable",
            "base_url": settings.langfuse_base_url,
            "detail": str(exc),
        }


@contextmanager
def propagate_trace_context(
    *,
    user_id: str | None = None,
    session_id: str | None = None,
    trace_name: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> Iterator[None]:
    """Propagate user_id and session_id across nested OpenTelemetry observations."""
    if _langfuse_client is None:
        yield
        return

    safe_metadata = (
        {str(k): str(v) for k, v in metadata.items() if v is not None}
        if metadata
        else None
    )
    with propagate_attributes(
        user_id=user_id,
        session_id=session_id,
        trace_name=trace_name,
        metadata=safe_metadata,
    ):
        yield


@contextmanager
def observe_span(
    name: str,
    *,
    as_type: ObservationKind = "span",
    input: Any = None,
    metadata: Any = None,
    model: str | None = None,
    model_parameters: dict[str, Any] | None = None,
    prompt: Any = None,
    as_root: bool = False,
) -> Iterator[Any]:
    """Start a current Langfuse observation or yield a no-op stub when disabled."""
    if _langfuse_client is None:
        yield _NOOP_OBS
        return

    trace_context = {"trace_id": _langfuse_client.create_trace_id()} if as_root else None
    with _langfuse_client.start_as_current_observation(
        name=name,
        as_type=as_type,
        trace_context=trace_context,
        input=input,
        metadata=metadata,
        model=model,
        model_parameters=model_parameters,
        prompt=prompt,
    ) as obs:
        yield obs
