"""Shared Open-Meteo outbound concurrency gate, pacing, and bounded retry logic.

All outbound Open-Meteo HTTP calls (live single-city, live multi-coordinate batch,
and historical series) MUST pass through `execute_open_meteo_get` so that:
- At most ONE outbound Open-Meteo HTTP request is in flight across the process.
- Requests are spaced by a configurable minimum interval (default 200 ms) to avoid
  burst rate-limiting on shared cloud egress IPs.
- HTTP 429, transient 5xx (500/502/503/504), and transient transport errors use
  bounded exponential backoff, respecting `Retry-After` within configured limits.
- Locks are always released on exceptions/timeouts and are never held while
  sleeping for retry backoff.
"""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import logging
import threading
import time
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.logging_config import redact_secrets

logger = logging.getLogger(__name__)

RETRYABLE_HTTP_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
RETRYABLE_TRANSPORT_ERRORS: tuple[type[Exception], ...] = (
    httpx.ConnectError,
    httpx.RemoteProtocolError,
    httpx.ReadError,
    httpx.WriteError,
)

# Process-wide gate ensuring at most 1 active outbound Open-Meteo HTTP request.
# Lock hierarchy rule: NEVER acquire cache key_lock or cache _meta_lock while holding
# _UPSTREAM_LOCK. Callers may hold a cache key_lock before entering this gate.
_UPSTREAM_LOCK = threading.Lock()
_last_request_completed_at: float = 0.0


def reset_open_meteo_gate() -> None:
    """Reset pacing timestamp for deterministic unit tests."""
    global _last_request_completed_at
    with _UPSTREAM_LOCK:
        _last_request_completed_at = 0.0


def parse_retry_after_seconds(
    header_value: str | None,
    *,
    max_delay_seconds: float,
    now_utc: datetime | None = None,
) -> float | None:
    """Parse an HTTP `Retry-After` header (delta-seconds or HTTP-date), clamped safely.

    Returns None if the header is missing or unparseable.
    """
    if not header_value:
        return None

    cleaned = header_value.strip()
    if not cleaned:
        return None

    cap = max(0.0, float(max_delay_seconds))

    # Case 1: numeric delta-seconds (e.g. "2", "1.5", "60")
    try:
        numeric = float(cleaned)
    except ValueError:
        numeric = None

    if numeric is not None:
        if numeric != numeric:  # NaN guard
            return None
        return max(0.0, min(numeric, cap))

    # Case 2: RFC 7231 HTTP-date (e.g. "Wed, 21 Oct 2026 07:28:00 GMT")
    try:
        parsed_dt = parsedate_to_datetime(cleaned)
    except (TypeError, ValueError, OverflowError):
        return None

    if parsed_dt is None:
        return None
    if parsed_dt.tzinfo is None:
        parsed_dt = parsed_dt.replace(tzinfo=timezone.utc)

    reference_now = now_utc if now_utc is not None else datetime.now(timezone.utc)
    delta = (parsed_dt - reference_now).total_seconds()
    return max(0.0, min(delta, cap))


def extract_safe_provider_reason(response: httpx.Response) -> str | None:
    """Extract a sanitized, truncated provider `reason` string from an error response."""
    try:
        payload = response.json()
    except ValueError:
        return None

    if not isinstance(payload, dict):
        return None

    raw_reason = payload.get("reason")
    if not isinstance(raw_reason, str):
        return None

    sanitized = redact_secrets(raw_reason.strip())
    if not sanitized:
        return None
    return sanitized[:240]


def _compute_backoff_delay(
    *,
    attempt: int,
    base_delay_seconds: float,
    max_delay_seconds: float,
    retry_after_seconds: float | None = None,
) -> float:
    """Compute bounded backoff delay for retry `attempt` (0-indexed)."""
    cap = max(0.0, float(max_delay_seconds))
    if retry_after_seconds is not None:
        return max(0.0, min(float(retry_after_seconds), cap))
    base = max(0.0, float(base_delay_seconds))
    return min(base * (2**attempt), cap)


def _single_gated_get(
    client: httpx.Client,
    url: str,
    params: dict[str, Any],
    *,
    min_interval_ms: int,
    headers: dict[str, str] | None = None,
    timeout: httpx.Timeout | float | None = None,
) -> httpx.Response:
    """Execute one Open-Meteo GET request under the process-wide concurrency gate."""
    global _last_request_completed_at
    min_interval_seconds = max(0.0, float(min_interval_ms) / 1000.0)
    get_kwargs: dict[str, Any] = {"params": params}
    if headers is not None:
        get_kwargs["headers"] = headers
    if timeout is not None:
        get_kwargs["timeout"] = timeout

    with _UPSTREAM_LOCK:
        if min_interval_seconds > 0.0 and _last_request_completed_at > 0.0:
            elapsed = time.monotonic() - _last_request_completed_at
            if 0.0 <= elapsed < min_interval_seconds:
                time.sleep(min_interval_seconds - elapsed)
        try:
            return client.get(url, **get_kwargs)
        finally:
            _last_request_completed_at = time.monotonic()


def execute_open_meteo_get(
    client: httpx.Client,
    url: str,
    params: dict[str, Any],
    *,
    request_category: str,
    location_id: str,
    settings: Settings | None = None,
    headers: dict[str, str] | None = None,
    timeout: httpx.Timeout | float | None = None,
) -> httpx.Response:
    """Execute a serialized, paced, and bounded-retry Open-Meteo GET request.

    - Serializes all outbound Open-Meteo HTTP calls across the process (max 1 active).
    - Retries HTTP 429, transient 5xx (500/502/503/504), and transient connection/protocol
      errors up to `settings.open_meteo_max_retries` times with bounded backoff.
    - Does NOT retry non-429 4xx errors or full `httpx.TimeoutException` stalls.
    - Releases the concurrency gate before sleeping during retry backoff.
    """
    active_settings = settings or get_settings()
    max_retries = max(0, int(active_settings.open_meteo_max_retries))
    base_delay = max(0.0, float(active_settings.open_meteo_retry_base_delay_seconds))
    max_delay = max(0.0, float(active_settings.open_meteo_retry_max_delay_seconds))
    min_interval_ms = max(0, int(active_settings.open_meteo_min_request_interval_ms))

    for attempt in range(max_retries + 1):
        try:
            response = _single_gated_get(
                client,
                url,
                params,
                min_interval_ms=min_interval_ms,
                headers=headers,
                timeout=timeout,
            )
        except httpx.TimeoutException:
            # Never multiply 8s/12s upstream timeouts via retry loops.
            raise
        except RETRYABLE_TRANSPORT_ERRORS as exc:
            will_retry = attempt < max_retries
            delay = (
                _compute_backoff_delay(
                    attempt=attempt,
                    base_delay_seconds=base_delay,
                    max_delay_seconds=max_delay,
                )
                if will_retry
                else 0.0
            )
            logger.warning(
                "open_meteo_transient_transport_error",
                extra={
                    "request_category": request_category,
                    "location_id": location_id,
                    "error_type": type(exc).__name__,
                    "attempt": attempt + 1,
                    "max_attempts": max_retries + 1,
                    "will_retry": will_retry,
                    "backoff_seconds": round(delay, 3),
                },
            )
            if not will_retry:
                raise
            if delay > 0.0:
                time.sleep(delay)
            continue

        status_code = response.status_code
        if status_code < 400:
            return response

        if status_code not in RETRYABLE_HTTP_STATUS_CODES:
            return response

        will_retry = attempt < max_retries
        retry_after_header = response.headers.get("Retry-After") if hasattr(response, "headers") else None
        retry_after_seconds = (
            parse_retry_after_seconds(retry_after_header, max_delay_seconds=max_delay)
            if status_code == 429
            else None
        )
        delay = (
            _compute_backoff_delay(
                attempt=attempt,
                base_delay_seconds=base_delay,
                max_delay_seconds=max_delay,
                retry_after_seconds=retry_after_seconds,
            )
            if will_retry
            else 0.0
        )
        provider_reason = extract_safe_provider_reason(response)

        log_event = "open_meteo_rate_limited" if status_code == 429 else "open_meteo_transient_http_error"
        logger.warning(
            log_event,
            extra={
                "request_category": request_category,
                "location_id": location_id,
                "upstream_status": status_code,
                "attempt": attempt + 1,
                "max_attempts": max_retries + 1,
                "will_retry": will_retry,
                "retry_after_seconds": round(retry_after_seconds, 3) if retry_after_seconds is not None else None,
                "backoff_seconds": round(delay, 3),
                "provider_reason": provider_reason,
            },
        )

        if not will_retry:
            return response

        if delay > 0.0:
            time.sleep(delay)

    # Unreachable loop guard
    raise RuntimeError("execute_open_meteo_get exhausted attempts without returning or raising")
