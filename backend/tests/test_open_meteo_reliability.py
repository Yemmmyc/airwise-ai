"""Comprehensive offline tests for Open-Meteo reliability & rate-limit remediation.

All tests are 100% mocked (zero live Open-Meteo network calls) and verify:
1.  Multiple simultaneous requests are serialized (max active outbound requests == 1).
2.  Multi-coordinate batch responses map correctly to Lagos, Abuja, Nairobi, and Accra.
3.  Malformed or incomplete batch responses do not misassign city data.
4.  Live cache TTL works as configured (1800s default + custom override).
5.  Concurrent same-key requests are deduplicated.
6.  Different city cache keys remain independent.
7.  Historical comparison does not launch 4 simultaneous upstream calls.
8.  HTTP 429 triggers bounded backoff.
9.  Retry-After is respected within configured limits (delta-seconds + HTTP-date + cap).
10. Valid stale cache is returned with explicit stale provenance.
11. Stale data retains original observation_time and retrieval_time.
12. Expired or invalid stale cache is rejected.
13. No-cache HTTP 429 retains DATA UNAVAILABLE / error behavior.
14. Successful fresh live data remains correctly identified.
15. Demo Mode remains separate and does not contaminate live caches.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import threading
import time
from typing import Any
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import httpx
import pytest

from app.core.config import Settings
from app.core.open_meteo_gate import (
    parse_retry_after_seconds,
    reset_open_meteo_gate,
)
from app.main import app
from app.services.demo_data import AVAILABLE_LOCATIONS
from app.services.history_store import SQLiteHistoryStore
from app.services.open_meteo import (
    OpenMeteoRateLimitError,
    OpenMeteoValidationError,
    clear_open_meteo_cache,
    fetch_open_meteo_air_quality,
    fetch_open_meteo_air_quality_batch,
)
from app.services.open_meteo_history import (
    clear_history_cache,
    fetch_historical_air_quality,
    fetch_historical_city_comparison,
)

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_caches_and_gate() -> None:
    clear_open_meteo_cache()
    clear_history_cache()
    reset_open_meteo_gate()
    yield
    clear_open_meteo_cache()
    clear_history_cache()
    reset_open_meteo_gate()


def _live_payload(
    *,
    latitude: float = 6.5244,
    longitude: float = 3.3792,
    us_aqi: int = 75,
    tz: str = "Africa/Lagos",
    obs_time: str = "2026-11-28T12:00",
) -> dict[str, Any]:
    return {
        "latitude": latitude,
        "longitude": longitude,
        "utc_offset_seconds": 3600,
        "timezone": tz,
        "timezone_abbreviation": "WAT",
        "current_units": {
            "time": "iso8601",
            "interval": "seconds",
            "us_aqi": "USAQI",
            "pm2_5": "μg/m³",
            "pm10": "μg/m³",
            "nitrogen_dioxide": "μg/m³",
            "ozone": "μg/m³",
            "sulphur_dioxide": "μg/m³",
        },
        "current": {
            "time": obs_time,
            "interval": 3600,
            "us_aqi": us_aqi,
            "pm2_5": 24.5,
            "pm10": 48.0,
            "nitrogen_dioxide": 18.2,
            "ozone": 62.1,
            "sulphur_dioxide": 6.4,
        },
        "hourly_units": {
            "time": "iso8601",
            "us_aqi": "USAQI",
            "pm2_5": "μg/m³",
            "pm10": "μg/m³",
            "nitrogen_dioxide": "μg/m³",
            "ozone": "μg/m³",
            "sulphur_dioxide": "μg/m³",
        },
        "hourly": {
            "time": [obs_time, "2026-11-28T13:00", "2026-11-28T14:00"],
            "us_aqi": [us_aqi, us_aqi + 2, us_aqi + 4],
            "pm2_5": [24.5, 25.0, 26.0],
            "pm10": [48.0, 49.0, 50.0],
            "nitrogen_dioxide": [18.2, 18.5, 19.0],
            "ozone": [62.1, 63.0, 64.0],
            "sulphur_dioxide": [6.4, 6.5, 6.6],
        },
    }


def _history_payload(*, us_aqi: int = 68, tz: str = "Africa/Lagos") -> dict[str, Any]:
    times = [f"2026-11-24T{hour:02d}:00" for hour in range(24)]
    return {
        "latitude": 6.5244,
        "longitude": 3.3792,
        "utc_offset_seconds": 3600,
        "timezone": tz,
        "timezone_abbreviation": "WAT",
        "hourly_units": {
            "time": "iso8601",
            "us_aqi": "USAQI",
            "pm2_5": "μg/m³",
            "pm10": "μg/m³",
            "nitrogen_dioxide": "μg/m³",
            "ozone": "μg/m³",
            "sulphur_dioxide": "μg/m³",
        },
        "hourly": {
            "time": times,
            "us_aqi": [us_aqi] * 24,
            "pm2_5": [22.0] * 24,
            "pm10": [44.0] * 24,
            "nitrogen_dioxide": [15.0] * 24,
            "ozone": [55.0] * 24,
            "sulphur_dioxide": [5.0] * 24,
        },
    }


def _mock_response(
    payload: Any,
    *,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> MagicMock:
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.json.return_value = payload
    return resp


def _patch_fast_settings(monkeypatch: pytest.MonkeyPatch, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "open_meteo_cache_ttl_seconds": 1800,
        "open_meteo_stale_max_age_seconds": 10800,
        "open_meteo_min_request_interval_ms": 0,
        "open_meteo_max_retries": 2,
        "open_meteo_retry_base_delay_seconds": 0.5,
        "open_meteo_retry_max_delay_seconds": 4.0,
        "open_meteo_batch_warm_enabled": False,
    }
    defaults.update(overrides)
    custom = Settings(**defaults)
    monkeypatch.setattr("app.services.open_meteo.get_settings", lambda: custom)
    monkeypatch.setattr("app.core.open_meteo_gate.get_settings", lambda: custom)
    return custom


# ---------------------------------------------------------------------------
# 1. Process-wide outbound concurrency serialization (max active == 1)
# ---------------------------------------------------------------------------
def test_multiple_simultaneous_requests_are_serialized(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _patch_fast_settings(monkeypatch, open_meteo_min_request_interval_ms=0)
    store = SQLiteHistoryStore(tmp_path / "serial.db")
    fixed_now = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)

    state_lock = threading.Lock()
    active = 0
    max_active = 0
    total_calls = 0

    http_client = MagicMock(spec=httpx.Client)

    def _fake_get(url: str, *, params: dict[str, Any], **kwargs: Any) -> MagicMock:
        nonlocal active, max_active, total_calls
        with state_lock:
            active += 1
            max_active = max(max_active, active)
            total_calls += 1
        try:
            time.sleep(0.02)
            if "past_days" in params:
                return _mock_response(_history_payload())
            lat = float(params["latitude"])
            lon = float(params["longitude"])
            return _mock_response(_live_payload(latitude=lat, longitude=lon))
        finally:
            with state_lock:
                active -= 1

    http_client.get.side_effect = _fake_get

    errors: list[BaseException] = []
    start_barrier = threading.Barrier(5, timeout=5.0)

    def _live_worker(city_id: str) -> None:
        try:
            start_barrier.wait()
            fetch_open_meteo_air_quality(city_id, http_client=http_client)
        except BaseException as exc:
            errors.append(exc)

    def _hist_worker() -> None:
        try:
            start_barrier.wait()
            fetch_historical_air_quality(
                "lagos-ng",
                days=7,
                store=store,
                http_client=http_client,
                now_utc=fixed_now,
                settings=_patch_fast_settings(monkeypatch),
            )
        except BaseException as exc:
            errors.append(exc)

    threads = [
        threading.Thread(target=_live_worker, args=(loc.id,))
        for loc in AVAILABLE_LOCATIONS
    ]
    threads.append(threading.Thread(target=_hist_worker))
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)
        assert not t.is_alive()

    assert not errors
    assert total_calls == 5
    assert max_active == 1


# ---------------------------------------------------------------------------
# 2. Multi-coordinate batch mapping for Lagos, Abuja, Nairobi, Accra
# ---------------------------------------------------------------------------
def test_multi_coordinate_batch_maps_all_four_cities_in_single_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_fast_settings(monkeypatch)
    aqi_by_city = {
        "lagos-ng": 81,
        "abuja-ng": 54,
        "nairobi-ke": 33,
        "accra-gh": 67,
    }
    batch_payload = [
        _live_payload(
            latitude=loc.latitude,
            longitude=loc.longitude,
            us_aqi=aqi_by_city[loc.id],
            tz=loc.timezone,
        )
        for loc in AVAILABLE_LOCATIONS
    ]

    http_client = MagicMock(spec=httpx.Client)
    http_client.get.return_value = _mock_response(batch_payload)

    batch_results = fetch_open_meteo_air_quality_batch(http_client=http_client)

    assert http_client.get.call_count == 1
    sent_params = http_client.get.call_args.kwargs["params"]
    assert sent_params["latitude"] == ",".join(str(loc.latitude) for loc in AVAILABLE_LOCATIONS)
    assert sent_params["longitude"] == ",".join(str(loc.longitude) for loc in AVAILABLE_LOCATIONS)

    assert list(batch_results.keys()) == [loc.id for loc in AVAILABLE_LOCATIONS]
    for loc in AVAILABLE_LOCATIONS:
        res = batch_results[loc.id]
        assert res.location.id == loc.id
        assert res.aqi.value == aqi_by_city[loc.id]
        assert res.provenance.cache_hit is False
        assert res.provenance.stale_fallback is False

    # Subsequent individual reads hit the cache with zero additional upstream calls.
    for loc in AVAILABLE_LOCATIONS:
        cached = fetch_open_meteo_air_quality(loc.id, http_client=http_client)
        assert cached.aqi.value == aqi_by_city[loc.id]
        assert cached.provenance.cache_hit is True
    assert http_client.get.call_count == 1


# ---------------------------------------------------------------------------
# 3. Malformed or incomplete batch responses do not misassign city data
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "bad_payload",
    [
        # Not a list (single dict returned instead of multi-coordinate array)
        _live_payload(latitude=6.5244, longitude=3.3792),
        # Truncated list (only 2 items for 4 requested cities)
        [
            _live_payload(latitude=6.5244, longitude=3.3792),
            _live_payload(latitude=9.0765, longitude=7.3986),
        ],
        # Swapped coordinates (Nairobi payload placed at Lagos index 0)
        [
            _live_payload(latitude=-1.2921, longitude=36.8219, us_aqi=33, tz="Africa/Nairobi"),
            _live_payload(latitude=9.0765, longitude=7.3986, us_aqi=54, tz="Africa/Lagos"),
            _live_payload(latitude=6.5244, longitude=3.3792, us_aqi=81, tz="Africa/Lagos"),
            _live_payload(latitude=5.6037, longitude=-0.1870, us_aqi=67, tz="Africa/Accra"),
        ],
    ],
    ids=["non_list_payload", "incomplete_length", "swapped_coordinates"],
)
def test_malformed_or_mismatched_batch_response_rejected_without_caching(
    monkeypatch: pytest.MonkeyPatch,
    bad_payload: Any,
) -> None:
    _patch_fast_settings(monkeypatch)
    http_client = MagicMock(spec=httpx.Client)
    http_client.get.return_value = _mock_response(bad_payload)

    with pytest.raises(OpenMeteoValidationError):
        fetch_open_meteo_air_quality_batch(http_client=http_client)

    # Confirm nothing was cached for any city (no misassigned data).
    http_client.get.return_value = _mock_response(
        _live_payload(latitude=6.5244, longitude=3.3792, us_aqi=99)
    )
    fresh_lagos = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)
    assert fresh_lagos.provenance.cache_hit is False
    assert fresh_lagos.aqi.value == 99


# ---------------------------------------------------------------------------
# 4. Live cache TTL works as configured (1800s default + custom override)
# ---------------------------------------------------------------------------
def test_live_cache_ttl_default_and_custom_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert Settings().open_meteo_cache_ttl_seconds == 1800

    clock = {"now": 5000.0}
    monkeypatch.setattr("app.core.ttl_cache.time.monotonic", lambda: clock["now"])
    _patch_fast_settings(monkeypatch, open_meteo_cache_ttl_seconds=600)

    http_client = MagicMock(spec=httpx.Client)
    http_client.get.side_effect = [
        _mock_response(_live_payload(us_aqi=60)),
        _mock_response(_live_payload(us_aqi=85)),
    ]

    r1 = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)
    assert r1.aqi.value == 60
    assert r1.provenance.cache_hit is False

    clock["now"] = 5599.0
    r2 = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)
    assert r2.aqi.value == 60
    assert r2.provenance.cache_hit is True
    assert http_client.get.call_count == 1

    clock["now"] = 5601.0
    r3 = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)
    assert r3.aqi.value == 85
    assert r3.provenance.cache_hit is False
    assert http_client.get.call_count == 2


# ---------------------------------------------------------------------------
# 5. Concurrent same-key requests are deduplicated
# ---------------------------------------------------------------------------
def test_concurrent_same_key_requests_deduplicated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_fast_settings(monkeypatch)
    entered = threading.Event()
    release = threading.Event()
    http_client = MagicMock(spec=httpx.Client)

    def _slow_get(*args: Any, **kwargs: Any) -> MagicMock:
        entered.set()
        assert release.wait(timeout=5.0)
        return _mock_response(_live_payload(us_aqi=72))

    http_client.get.side_effect = _slow_get
    results: list[Any] = []
    lock = threading.Lock()

    def _worker() -> None:
        res = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)
        with lock:
            results.append(res)

    threads = [threading.Thread(target=_worker) for _ in range(5)]
    for t in threads:
        t.start()
    assert entered.wait(timeout=5.0)
    release.set()
    for t in threads:
        t.join(timeout=5.0)

    assert http_client.get.call_count == 1
    assert len(results) == 5
    assert sum(1 for r in results if not r.provenance.cache_hit) == 1
    assert sum(1 for r in results if r.provenance.cache_hit) == 4


# ---------------------------------------------------------------------------
# 6. Different city cache keys remain independent
# ---------------------------------------------------------------------------
def test_different_city_cache_keys_remain_independent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_fast_settings(monkeypatch)
    http_client = MagicMock(spec=httpx.Client)
    http_client.get.side_effect = [
        _mock_response(_live_payload(latitude=6.5244, longitude=3.3792, us_aqi=88, tz="Africa/Lagos")),
        _mock_response(_live_payload(latitude=-1.2921, longitude=36.8219, us_aqi=31, tz="Africa/Nairobi")),
    ]

    lagos = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)
    nairobi = fetch_open_meteo_air_quality("nairobi-ke", http_client=http_client)
    lagos_cached = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)
    nairobi_cached = fetch_open_meteo_air_quality("nairobi-ke", http_client=http_client)

    assert http_client.get.call_count == 2
    assert lagos.aqi.value == 88 and lagos_cached.aqi.value == 88
    assert nairobi.aqi.value == 31 and nairobi_cached.aqi.value == 31
    assert lagos_cached.location.id == "lagos-ng"
    assert nairobi_cached.location.id == "nairobi-ke"


# ---------------------------------------------------------------------------
# 7. Historical comparison does not launch 4 simultaneous upstream calls
# ---------------------------------------------------------------------------
def test_historical_comparison_executes_sequentially_without_4x_burst(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    cfg = _patch_fast_settings(monkeypatch)
    store = SQLiteHistoryStore(tmp_path / "compare_serial.db")
    fixed_now = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)

    state_lock = threading.Lock()
    active = 0
    max_active = 0
    call_order: list[float] = []

    http_client = MagicMock(spec=httpx.Client)

    def _fake_hist_get(url: str, *, params: dict[str, Any], **kwargs: Any) -> MagicMock:
        nonlocal active, max_active
        with state_lock:
            active += 1
            max_active = max(max_active, active)
            call_order.append(float(params["latitude"]))
        try:
            time.sleep(0.01)
            return _mock_response(_history_payload())
        finally:
            with state_lock:
                active -= 1

    http_client.get.side_effect = _fake_hist_get

    comparison = fetch_historical_city_comparison(
        days=7,
        settings=cfg,
        store=store,
        http_client=http_client,
        now_utc=fixed_now,
    )

    assert max_active == 1
    assert http_client.get.call_count == len(AVAILABLE_LOCATIONS)
    assert comparison.cities_available == len(AVAILABLE_LOCATIONS)
    assert comparison.cities_unavailable == 0
    assert [c.location.id for c in comparison.cities] == [loc.id for loc in AVAILABLE_LOCATIONS]
    assert call_order == [loc.latitude for loc in AVAILABLE_LOCATIONS]


# ---------------------------------------------------------------------------
# 8. HTTP 429 triggers bounded exponential backoff
# ---------------------------------------------------------------------------
def test_http_429_triggers_bounded_exponential_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_fast_settings(
        monkeypatch,
        open_meteo_max_retries=2,
        open_meteo_retry_base_delay_seconds=0.5,
        open_meteo_retry_max_delay_seconds=4.0,
    )
    recorded_sleeps: list[float] = []
    monkeypatch.setattr("app.core.open_meteo_gate.time.sleep", lambda s: recorded_sleeps.append(s))

    http_client = MagicMock(spec=httpx.Client)
    http_client.get.side_effect = [
        _mock_response({"error": True, "reason": "Hourly API request limit exceeded."}, status_code=429),
        _mock_response({"error": True, "reason": "Hourly API request limit exceeded."}, status_code=429),
        _mock_response(_live_payload(us_aqi=64), status_code=200),
    ]

    result = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)

    assert result.aqi.value == 64
    assert result.provenance.cache_hit is False
    assert result.provenance.stale_fallback is False
    assert http_client.get.call_count == 3
    assert recorded_sleeps == [0.5, 1.0]


# ---------------------------------------------------------------------------
# 9. Retry-After is respected within configured limits
# ---------------------------------------------------------------------------
def test_retry_after_header_respected_and_clamped_within_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_fast_settings(
        monkeypatch,
        open_meteo_max_retries=2,
        open_meteo_retry_base_delay_seconds=0.5,
        open_meteo_retry_max_delay_seconds=3.0,
    )
    recorded_sleeps: list[float] = []
    monkeypatch.setattr("app.core.open_meteo_gate.time.sleep", lambda s: recorded_sleeps.append(s))

    http_client = MagicMock(spec=httpx.Client)
    http_client.get.side_effect = [
        _mock_response(
            {"error": True, "reason": "Rate limited"},
            status_code=429,
            headers={"Retry-After": "1.5"},
        ),
        _mock_response(
            {"error": True, "reason": "Rate limited"},
            status_code=429,
            headers={"Retry-After": "120"},  # Must clamp to max_delay=3.0
        ),
        _mock_response(_live_payload(us_aqi=58), status_code=200),
    ]

    result = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)
    assert result.aqi.value == 58
    assert recorded_sleeps == [1.5, 3.0]

    # Also verify HTTP-date parsing and clamping directly
    ref_now = datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)
    future_header = (ref_now + timedelta(seconds=2)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert parse_retry_after_seconds(future_header, max_delay_seconds=4.0, now_utc=ref_now) == 2.0
    far_future = (ref_now + timedelta(seconds=90)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert parse_retry_after_seconds(far_future, max_delay_seconds=4.0, now_utc=ref_now) == 4.0


# ---------------------------------------------------------------------------
# 10 & 11. Valid stale cache returned with explicit provenance & original timestamps
# ---------------------------------------------------------------------------
def test_stale_cache_fallback_marks_provenance_and_preserves_original_timestamps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = {"now": 10_000.0}
    monkeypatch.setattr("app.core.ttl_cache.time.monotonic", lambda: clock["now"])
    monkeypatch.setattr("app.core.open_meteo_gate.time.sleep", lambda _s: None)
    _patch_fast_settings(
        monkeypatch,
        open_meteo_cache_ttl_seconds=1800,
        open_meteo_stale_max_age_seconds=10800,
        open_meteo_max_retries=1,
    )

    http_client = MagicMock(spec=httpx.Client)
    http_client.get.side_effect = [
        _mock_response(_live_payload(us_aqi=77, obs_time="2026-11-28T09:00"), status_code=200),
        _mock_response({"error": True, "reason": "Minutely API request limit exceeded."}, status_code=429),
        _mock_response({"error": True, "reason": "Minutely API request limit exceeded."}, status_code=429),
    ]

    fresh = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)
    assert fresh.provenance.cache_hit is False
    assert fresh.provenance.stale_fallback is False
    assert fresh.provenance.fallback_reason is None
    original_obs = fresh.observation_time
    original_ret = fresh.retrieval_time

    # Expire live TTL (1800s) while remaining within stale max age (10800s)
    clock["now"] = 12_500.0
    stale = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)

    assert stale.aqi.value == 77
    assert stale.provenance.cache_hit is True
    assert stale.provenance.stale_fallback is True
    assert stale.provenance.fallback_reason is not None
    assert "429" in stale.provenance.fallback_reason
    # Requirement 11: preserve original observation_time and retrieval_time
    assert stale.observation_time == original_obs
    assert stale.retrieval_time == original_ret


# ---------------------------------------------------------------------------
# 12. Expired stale cache (beyond max_stale_age_seconds) is rejected
# ---------------------------------------------------------------------------
def test_expired_stale_cache_beyond_max_age_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = {"now": 10_000.0}
    monkeypatch.setattr("app.core.ttl_cache.time.monotonic", lambda: clock["now"])
    monkeypatch.setattr("app.core.open_meteo_gate.time.sleep", lambda _s: None)
    _patch_fast_settings(
        monkeypatch,
        open_meteo_cache_ttl_seconds=1800,
        open_meteo_stale_max_age_seconds=3600,
        open_meteo_max_retries=0,
    )

    http_client = MagicMock(spec=httpx.Client)
    http_client.get.side_effect = [
        _mock_response(_live_payload(us_aqi=77), status_code=200),
        _mock_response({"error": True, "reason": "Rate limited"}, status_code=429),
    ]

    fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)

    # Advance past max_stale_age_seconds (3600s)
    clock["now"] = 14_000.0
    with pytest.raises(OpenMeteoRateLimitError):
        fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)


# ---------------------------------------------------------------------------
# 13. No-cache HTTP 429 retains DATA UNAVAILABLE / structured error behavior
# ---------------------------------------------------------------------------
def test_no_cache_http_429_returns_structured_unavailable_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.core.open_meteo_gate.time.sleep", lambda _s: None)
    _patch_fast_settings(monkeypatch, open_meteo_max_retries=1)

    mock_client_instance = MagicMock()
    mock_client_instance.__enter__.return_value = mock_client_instance
    mock_client_instance.__exit__.return_value = False
    mock_client_instance.get.return_value = _mock_response(
        {"error": True, "reason": "Hourly API request limit exceeded."},
        status_code=429,
    )
    monkeypatch.setattr("app.services.open_meteo.httpx.Client", lambda **kw: mock_client_instance)

    response = client.get("/api/v1/air-quality?location_id=lagos-ng")
    assert response.status_code == 429
    detail = response.json()["detail"]
    assert detail["error_code"] == "provider_rate_limited"
    assert detail["data_mode"] == "unavailable"
    assert detail["is_demo_data"] is False
    assert "429" in detail["message"]


# ---------------------------------------------------------------------------
# 14. Successful fresh live data remains correctly identified
# ---------------------------------------------------------------------------
def test_successful_fresh_live_data_provenance_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_fast_settings(monkeypatch)
    http_client = MagicMock(spec=httpx.Client)
    http_client.get.return_value = _mock_response(_live_payload(us_aqi=69))

    fresh = fetch_open_meteo_air_quality("lagos-ng", http_client=http_client)
    assert fresh.data_mode == "live_model"
    assert fresh.provenance.is_demo_data is False
    assert fresh.provenance.cache_hit is False
    assert fresh.provenance.stale_fallback is False
    assert fresh.provenance.fallback_reason is None


# ---------------------------------------------------------------------------
# 15. Demo Mode remains separate and does not contaminate live caches
# ---------------------------------------------------------------------------
def test_demo_mode_remains_separate_and_does_not_contaminate_live_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.core.open_meteo_gate.time.sleep", lambda _s: None)
    _patch_fast_settings(monkeypatch, open_meteo_max_retries=0)

    # First call Demo Mode endpoint for Lagos
    demo_res = client.get("/api/v1/dashboard?location_id=lagos-ng")
    assert demo_res.status_code == 200
    assert demo_res.json()["is_demo_data"] is True

    # Now simulate live Open-Meteo HTTP 429 with an empty live cache:
    # Demo Mode must NOT have populated _RESPONSE_CACHE or be served as fallback.
    mock_client_instance = MagicMock()
    mock_client_instance.__enter__.return_value = mock_client_instance
    mock_client_instance.__exit__.return_value = False
    mock_client_instance.get.return_value = _mock_response(
        {"error": True, "reason": "Rate limit exceeded"},
        status_code=429,
    )
    monkeypatch.setattr("app.services.open_meteo.httpx.Client", lambda **kw: mock_client_instance)

    live_res = client.get("/api/v1/air-quality?location_id=lagos-ng")
    assert live_res.status_code == 429
    detail = live_res.json()["detail"]
    assert detail["is_demo_data"] is False
    assert detail["data_mode"] == "unavailable"


# ---------------------------------------------------------------------------
# 16. Production route batch integration: 4 simultaneous cold GETs -> 1 upstream call
# ---------------------------------------------------------------------------
def test_four_concurrent_api_requests_share_one_batch_upstream_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Simulates the real 4-city map cold-cache load through GET /api/v1/air-quality."""
    from concurrent.futures import ThreadPoolExecutor

    _patch_fast_settings(monkeypatch, open_meteo_batch_warm_enabled=True)
    aqi_by_city = {
        "lagos-ng": 91,
        "abuja-ng": 52,
        "nairobi-ke": 29,
        "accra-gh": 63,
    }
    obs_by_city = {
        "lagos-ng": "2026-11-28T10:00",
        "abuja-ng": "2026-11-28T10:00",
        "nairobi-ke": "2026-11-28T12:00",
        "accra-gh": "2026-11-28T09:00",
    }
    batch_payload = [
        _live_payload(
            latitude=loc.latitude,
            longitude=loc.longitude,
            us_aqi=aqi_by_city[loc.id],
            tz=loc.timezone,
            obs_time=obs_by_city[loc.id],
        )
        for loc in AVAILABLE_LOCATIONS
    ]

    upstream_calls: list[dict[str, Any]] = []
    call_lock = threading.Lock()

    class _BatchClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> "_BatchClient":
            return self

        def __exit__(self, *args: Any) -> bool:
            return False

        def get(self, url: str, *, params: dict[str, Any], **kwargs: Any) -> MagicMock:
            with call_lock:
                upstream_calls.append(dict(params))
            # Slight delay ensures all 4 concurrent FastAPI requests overlap on the batch lock.
            time.sleep(0.03)
            return _mock_response(batch_payload, status_code=200)

    monkeypatch.setattr("app.services.open_meteo.httpx.Client", _BatchClient)

    start_barrier = threading.Barrier(len(AVAILABLE_LOCATIONS), timeout=5.0)

    def _call_route(loc_id: str) -> tuple[str, int, dict[str, Any]]:
        start_barrier.wait()
        resp = client.get(f"/api/v1/air-quality?location_id={loc_id}")
        return loc_id, resp.status_code, resp.json()

    with ThreadPoolExecutor(max_workers=len(AVAILABLE_LOCATIONS)) as pool:
        results = dict(
            (loc_id, (status, body))
            for loc_id, status, body in pool.map(_call_route, [loc.id for loc in AVAILABLE_LOCATIONS])
        )

    # Exactly ONE upstream multi-coordinate request for all 4 simultaneous cold-cache routes!
    assert len(upstream_calls) == 1
    assert upstream_calls[0]["latitude"] == ",".join(str(loc.latitude) for loc in AVAILABLE_LOCATIONS)
    assert upstream_calls[0]["longitude"] == ",".join(str(loc.longitude) for loc in AVAILABLE_LOCATIONS)

    for loc in AVAILABLE_LOCATIONS:
        status, body = results[loc.id]
        assert status == 200
        assert body["location"]["id"] == loc.id
        assert body["aqi"]["value"] == aqi_by_city[loc.id]
        assert body["observation_time"] == obs_by_city[loc.id]
        assert body["timezone"] == loc.timezone
        assert body["provenance"]["stale_fallback"] is False

    # Exactly 1 caller initiated the batch (cache_hit=False); the other 3 joined via cache (cache_hit=True).
    cache_hits = [results[loc.id][1]["provenance"]["cache_hit"] for loc in AVAILABLE_LOCATIONS]
    assert cache_hits.count(False) == 1
    assert cache_hits.count(True) == len(AVAILABLE_LOCATIONS) - 1

    # Subsequent reads for every city hit individual city caches with zero additional upstream calls.
    for loc in AVAILABLE_LOCATIONS:
        follow_up = client.get(f"/api/v1/air-quality?location_id={loc.id}")
        assert follow_up.status_code == 200
        assert follow_up.json()["provenance"]["cache_hit"] is True
        assert follow_up.json()["aqi"]["value"] == aqi_by_city[loc.id]
    assert len(upstream_calls) == 1


# ---------------------------------------------------------------------------
# 17. Route-level batch failure -> reject entire batch + controlled single-city fallback
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "bad_batch_payload",
    [
        # Non-list object
        _live_payload(latitude=6.5244, longitude=3.3792),
        # Truncated list (only 2 items for 4 cities)
        [
            _live_payload(latitude=6.5244, longitude=3.3792),
            _live_payload(latitude=9.0765, longitude=7.3986),
        ],
        # Swapped coordinates (Abuja payload placed at Lagos index 0)
        [
            _live_payload(latitude=9.0765, longitude=7.3986, us_aqi=44, tz="Africa/Lagos"),
            _live_payload(latitude=6.5244, longitude=3.3792, us_aqi=88, tz="Africa/Lagos"),
            _live_payload(latitude=-1.2921, longitude=36.8219, us_aqi=31, tz="Africa/Nairobi"),
            _live_payload(latitude=5.6037, longitude=-0.1870, us_aqi=59, tz="Africa/Accra"),
        ],
    ],
    ids=["non_list", "truncated", "swapped_coordinates"],
)
def test_route_batch_malformed_triggers_controlled_single_city_fallback(
    monkeypatch: pytest.MonkeyPatch,
    bad_batch_payload: Any,
) -> None:
    _patch_fast_settings(monkeypatch, open_meteo_batch_warm_enabled=True)
    observed_params: list[dict[str, Any]] = []

    class _FallbackClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> "_FallbackClient":
            return self

        def __exit__(self, *args: Any) -> bool:
            return False

        def get(self, url: str, *, params: dict[str, Any], **kwargs: Any) -> MagicMock:
            observed_params.append(dict(params))
            if "," in str(params.get("latitude", "")):
                return _mock_response(bad_batch_payload, status_code=200)
            return _mock_response(
                _live_payload(latitude=6.5244, longitude=3.3792, us_aqi=83, tz="Africa/Lagos"),
                status_code=200,
            )

    monkeypatch.setattr("app.services.open_meteo.httpx.Client", _FallbackClient)

    resp = client.get("/api/v1/air-quality?location_id=lagos-ng")
    assert resp.status_code == 200
    body = resp.json()
    assert body["location"]["id"] == "lagos-ng"
    assert body["aqi"]["value"] == 83
    # 1 rejected batch call + 1 controlled single-city fallback call (never a 4x burst)
    assert len(observed_params) == 2
    assert "," in str(observed_params[0]["latitude"])
    assert observed_params[1]["latitude"] == 6.5244


# ---------------------------------------------------------------------------
# 18. Route-level batch HTTP 429 does NOT amplify requests and falls back to stale/429
# ---------------------------------------------------------------------------
def test_route_batch_http_429_does_not_amplify_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.core.open_meteo_gate.time.sleep", lambda _s: None)
    _patch_fast_settings(
        monkeypatch,
        open_meteo_batch_warm_enabled=True,
        open_meteo_max_retries=0,
    )
    mock_client_instance = MagicMock()
    mock_client_instance.__enter__.return_value = mock_client_instance
    mock_client_instance.__exit__.return_value = False
    mock_client_instance.get.return_value = _mock_response(
        {"error": True, "reason": "Minutely limit exceeded"},
        status_code=429,
    )
    monkeypatch.setattr("app.services.open_meteo.httpx.Client", lambda **kw: mock_client_instance)

    resp = client.get("/api/v1/air-quality?location_id=lagos-ng")
    assert resp.status_code == 429
    # Exactly 1 upstream attempt (no secondary single-city amplification after 429!)
    assert mock_client_instance.get.call_count == 1
    assert resp.json()["detail"]["error_code"] == "provider_rate_limited"
    assert resp.json()["detail"]["data_mode"] == "unavailable"


# ---------------------------------------------------------------------------
# 19. Gemini multi-city comparison reuses batch in 1 call & flags stale data in prompt
# ---------------------------------------------------------------------------
def test_gemini_city_comparison_reuses_batch_in_single_call_and_flags_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.schemas.assistant import AssistantRequest
    from app.services.gemini_assistant import ask_airwise_assistant

    clock = {"now": 20_000.0}
    monkeypatch.setattr("app.core.ttl_cache.time.monotonic", lambda: clock["now"])
    monkeypatch.setattr("app.core.open_meteo_gate.time.sleep", lambda _s: None)
    cfg = _patch_fast_settings(
        monkeypatch,
        open_meteo_batch_warm_enabled=True,
        open_meteo_cache_ttl_seconds=1800,
        open_meteo_stale_max_age_seconds=10800,
        open_meteo_max_retries=0,
        gemini_api_key="AIzaSyDummyKeyForBatchTest1234567890",
    )

    aqi_by_city = {
        "lagos-ng": 86,
        "abuja-ng": 49,
        "nairobi-ke": 27,
        "accra-gh": 61,
    }
    batch_payload = [
        _live_payload(
            latitude=loc.latitude,
            longitude=loc.longitude,
            us_aqi=aqi_by_city[loc.id],
            tz=loc.timezone,
        )
        for loc in AVAILABLE_LOCATIONS
    ]

    http_client = MagicMock(spec=httpx.Client)
    http_client.get.side_effect = [
        _mock_response(batch_payload, status_code=200),
        _mock_response({"error": True, "reason": "Rate limited"}, status_code=429),
    ]

    captured_prompts: list[tuple[str, str]] = []
    fake_genai_client = MagicMock()

    def _fake_generate(*, model: str, contents: str, config: Any) -> MagicMock:
        captured_prompts.append((str(config.system_instruction), contents))
        res = MagicMock()
        res.text = (
            '{"verified_data_summary": "Verified 4-city comparison.", '
            '"forecast_context": "Forecast context.", '
            '"ai_interpretation": "Lagos has highest AQI.", '
            '"general_health_guidance": "General precautionary guidance.", '
            '"model_limitations_notice": "CAMS Global ~45 km model."}'
        )
        return res

    fake_genai_client.models.generate_content.side_effect = _fake_generate

    # Cold-cache city_comparison must make exactly ONE multi-coordinate upstream call
    res1 = ask_airwise_assistant(
        AssistantRequest(
            location_id="lagos-ng",
            mode="city_comparison",
            question="Compare Lagos, Abuja, Nairobi, and Accra.",
        ),
        settings=cfg,
        genai_client=fake_genai_client,
        http_client=http_client,
    )
    assert res1.status == "ok"
    assert http_client.get.call_count == 1
    assert len(res1.city_comparisons) == len(AVAILABLE_LOCATIONS)
    assert {c.location.id: c.us_aqi for c in res1.city_comparisons} == aqi_by_city

    # Now expire live TTL and trigger HTTP 429 -> Gemini must receive stale_fallback=true
    clock["now"] = 22_000.0
    res2 = ask_airwise_assistant(
        AssistantRequest(
            location_id="lagos-ng",
            mode="ask",
            question="What is Lagos AQI right now?",
        ),
        settings=cfg,
        genai_client=fake_genai_client,
        http_client=http_client,
    )
    assert res2.provenance is not None
    assert res2.provenance.stale_fallback is True
    sys_inst, user_prompt = captured_prompts[-1]
    assert "stale_fallback" in sys_inst
    assert "NEVER describe stale or cached readings as newly measured" in sys_inst
    assert '"stale_fallback": true' in user_prompt


# ---------------------------------------------------------------------------
# 20. Historical comparison HTTP 429 -> SQLite fallback + per-city isolation
# ---------------------------------------------------------------------------
def test_historical_comparison_http_429_uses_sqlite_fallback_and_isolates_missing_cities(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr("app.core.open_meteo_gate.time.sleep", lambda _s: None)
    cfg = _patch_fast_settings(
        monkeypatch,
        open_meteo_max_retries=0,
        history_refresh_max_age_seconds=1,  # Force upstream refresh attempt on second call
    )
    store = SQLiteHistoryStore(tmp_path / "hist_429_fallback.db")
    seed_time = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)
    later_time = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)

    # Pre-seed SQLite ONLY for Lagos and Abuja (leave Nairobi and Accra empty)
    seed_client = MagicMock(spec=httpx.Client)
    seed_client.get.return_value = _mock_response(_history_payload(us_aqi=71))
    fetch_historical_air_quality(
        "lagos-ng", days=7, settings=cfg, store=store, http_client=seed_client, now_utc=seed_time
    )
    fetch_historical_air_quality(
        "abuja-ng", days=7, settings=cfg, store=store, http_client=seed_client, now_utc=seed_time
    )
    clear_history_cache()

    # Now simulate Open-Meteo HTTP 429 during full 4-city historical comparison
    rate_limited_client = MagicMock(spec=httpx.Client)
    rate_limited_client.get.return_value = _mock_response(
        {"error": True, "reason": "Hourly API request limit exceeded."},
        status_code=429,
    )

    comparison = fetch_historical_city_comparison(
        days=7,
        settings=cfg,
        store=store,
        http_client=rate_limited_client,
        now_utc=later_time,
    )

    assert comparison.cities_available == 2
    assert comparison.cities_unavailable == 2
    by_id = {item.location.id: item for item in comparison.cities}

    # Lagos & Abuja must serve persisted SQLite records with explicit fallback provenance
    for seeded_id in ("lagos-ng", "abuja-ng"):
        item = by_id[seeded_id]
        assert item.status == "available"
        assert item.origin is not None
        assert item.origin.storage_origin == "persisted_database_fallback"
        assert item.origin.served_from_persistence is True
        assert item.origin.fallback_reason is not None
        assert "429" in item.origin.fallback_reason
        assert item.retrieval_time == seed_time.strftime("%Y-%m-%dT%H:%M:%SZ")

    # Nairobi & Accra have no persisted SQLite records -> isolated DATA UNAVAILABLE, zero fabricated data
    for empty_id in ("nairobi-ke", "accra-gh"):
        item = by_id[empty_id]
        assert item.status == "unavailable"
        assert item.data_label == "DATA UNAVAILABLE"
        assert item.error_code == "provider_rate_limited"
        assert item.period_summary is None


# ---------------------------------------------------------------------------
# 21. Gemini per-city mixed-freshness provenance (5 independent scenarios)
# ---------------------------------------------------------------------------
def _make_city_aq_response(
    loc_id: str,
    *,
    us_aqi: int,
    obs_time: str,
    retrieval_time: str,
    cache_hit: bool = False,
    stale_fallback: bool = False,
    fallback_reason: str | None = None,
) -> Any:
    from app.services.demo_data import get_location_by_id
    from app.services.open_meteo import normalize_open_meteo_payload

    loc = get_location_by_id(loc_id)
    assert loc is not None
    aq = normalize_open_meteo_payload(
        _live_payload(
            latitude=loc.latitude,
            longitude=loc.longitude,
            us_aqi=us_aqi,
            tz=loc.timezone,
            obs_time=obs_time,
        ),
        location=loc,
        settings=Settings(),
        cache_hit=cache_hit,
        retrieval_time_iso=retrieval_time,
    )
    aq.provenance.stale_fallback = stale_fallback
    aq.provenance.fallback_reason = fallback_reason
    return aq


@pytest.mark.parametrize(
    "scenario_name,city_specs",
    [
        (
            "primary_fresh_secondary_stale",
            {
                "lagos-ng": {"us_aqi": 82, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
                "abuja-ng": {"us_aqi": 55, "cache_hit": True, "stale_fallback": True, "fallback_reason": "Abuja HTTP 429 fallback"},
                "nairobi-ke": {"us_aqi": 31, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
                "accra-gh": {"us_aqi": 64, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
            },
        ),
        (
            "primary_stale_secondary_fresh",
            {
                "lagos-ng": {"us_aqi": 90, "cache_hit": True, "stale_fallback": True, "fallback_reason": "Lagos HTTP 429 fallback"},
                "abuja-ng": {"us_aqi": 48, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
                "nairobi-ke": {"us_aqi": 28, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
                "accra-gh": {"us_aqi": 59, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
            },
        ),
        (
            "multiple_stale_distinct_reasons",
            {
                "lagos-ng": {"us_aqi": 84, "cache_hit": True, "stale_fallback": True, "fallback_reason": "Lagos rate limited (HTTP 429)"},
                "abuja-ng": {"us_aqi": 51, "cache_hit": True, "stale_fallback": True, "fallback_reason": "Abuja upstream HTTP 503"},
                "nairobi-ke": {"us_aqi": 34, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
                "accra-gh": {"us_aqi": 66, "cache_hit": True, "stale_fallback": True, "fallback_reason": "Accra upstream timeout"},
            },
        ),
        (
            "all_four_fresh",
            {
                "lagos-ng": {"us_aqi": 76, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
                "abuja-ng": {"us_aqi": 46, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
                "nairobi-ke": {"us_aqi": 25, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
                "accra-gh": {"us_aqi": 58, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
            },
        ),
        (
            "missing_unavailable_secondary_city",
            {
                "lagos-ng": {"us_aqi": 79, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
                "abuja-ng": {"us_aqi": 52, "cache_hit": True, "stale_fallback": True, "fallback_reason": "Abuja stale fallback"},
                "nairobi-ke": None,
                "accra-gh": {"us_aqi": 60, "cache_hit": False, "stale_fallback": False, "fallback_reason": None},
            },
        ),
    ],
    ids=[
        "primary_fresh_secondary_stale",
        "primary_stale_secondary_fresh",
        "multiple_stale_distinct_reasons",
        "all_four_fresh",
        "missing_unavailable_secondary_city",
    ],
)
def test_gemini_city_comparison_per_city_freshness_provenance(
    monkeypatch: pytest.MonkeyPatch,
    scenario_name: str,
    city_specs: dict[str, dict[str, Any] | None],
) -> None:
    import json
    from app.schemas.assistant import AssistantRequest
    from app.services.gemini_assistant import ask_airwise_assistant

    cfg = _patch_fast_settings(
        monkeypatch,
        gemini_api_key="AIzaSyDummyKeyForMixedFreshness123456",
    )

    batch_map: dict[str, Any] = {}
    for idx, loc in enumerate(AVAILABLE_LOCATIONS):
        spec = city_specs[loc.id]
        if spec is not None:
            batch_map[loc.id] = _make_city_aq_response(
                loc.id,
                us_aqi=spec["us_aqi"],
                obs_time=f"2026-11-28T0{idx + 6}:00",
                retrieval_time=f"2026-11-28T0{idx + 6}:05:00Z",
                cache_hit=spec["cache_hit"],
                stale_fallback=spec["stale_fallback"],
                fallback_reason=spec["fallback_reason"],
            )

    monkeypatch.setattr(
        "app.services.gemini_assistant.fetch_open_meteo_air_quality_batch",
        lambda location_ids, **kwargs: batch_map,
    )

    captured: dict[str, str] = {}
    fake_genai_client = MagicMock()

    def _fake_generate(*, model: str, contents: str, config: Any) -> MagicMock:
        captured["system_instruction"] = str(config.system_instruction)
        captured["user_prompt"] = contents
        res = MagicMock()
        res.text = (
            '{"verified_data_summary": "Summary with per-city provenance.", '
            '"forecast_context": "Forecast summary.", '
            '"ai_interpretation": "Grounded interpretation.", '
            '"general_health_guidance": "General precautionary guidance.", '
            '"model_limitations_notice": "CAMS Global ~45 km model."}'
        )
        return res

    fake_genai_client.models.generate_content.side_effect = _fake_generate

    result = ask_airwise_assistant(
        AssistantRequest(
            location_id="lagos-ng",
            mode="city_comparison",
            question=f"Compare all four cities ({scenario_name}).",
        ),
        settings=cfg,
        genai_client=fake_genai_client,
    )

    # Five-section structured response contract remains intact
    assert result.status == "ok"
    assert result.sections.verified_data_summary
    assert result.sections.forecast_context
    assert result.sections.ai_interpretation
    assert result.sections.general_health_guidance
    assert result.sections.model_limitations_notice

    # System instruction requires per-city stale disclosure
    assert "all_configured_cities" in captured["system_instruction"]
    assert "stale_fallback" in captured["system_instruction"]
    assert "NEVER describe stale or cached readings as newly measured" in captured["system_instruction"]

    # Extract embedded JSON context sent to Gemini and verify per-city provenance independence
    marker = "VERIFIED BACKEND AIR QUALITY CONTEXT (JSON):\n"
    assert marker in captured["user_prompt"]
    prompt_context = json.loads(captured["user_prompt"].split(marker, 1)[1])
    prompt_cities = {c["location"]["id"]: c for c in prompt_context["all_configured_cities"]}
    response_cities = {c.location.id: c for c in result.city_comparisons}

    for loc in AVAILABLE_LOCATIONS:
        spec = city_specs[loc.id]
        snap = response_cities[loc.id]
        prompt_snap = prompt_cities[loc.id]
        if spec is None:
            assert snap.data_status == "unavailable"
            assert snap.data_label == "DATA UNAVAILABLE"
            assert snap.us_aqi is None
            assert prompt_snap["data_status"] == "unavailable"
        else:
            assert snap.data_status == "available"
            assert snap.us_aqi == spec["us_aqi"]
            assert snap.cache_hit is spec["cache_hit"]
            assert snap.stale_fallback is spec["stale_fallback"]
            assert snap.fallback_reason == spec["fallback_reason"]
            assert prompt_snap["cache_hit"] is spec["cache_hit"]
            assert prompt_snap["stale_fallback"] is spec["stale_fallback"]
            assert prompt_snap["fallback_reason"] == spec["fallback_reason"]
            if spec["stale_fallback"]:
                assert "STALE CACHED" in snap.data_label
                assert "LIVE PROVIDER DATA" not in snap.data_label
            else:
                assert snap.data_label == "LIVE PROVIDER DATA — MODEL-BASED ESTIMATE"
