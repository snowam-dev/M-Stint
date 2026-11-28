"""Base adapter interfaces for streaming and smart-polling motorsport feeds."""

from __future__ import annotations

import asyncio
import contextlib
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Mapping
from typing import Any

import httpx

from mstint.adapters.resilience import AdapterHealthTracker, BackoffPolicy
from mstint.replay.recorder import SessionRecorder
from mstint.schema.enums import SeriesId
from mstint.schema.models import LiveTimingSnapshot


class SeriesAdapter(ABC):
    """Contract for Phase 3 series workers connecting upstream feeds to the normalizer."""

    series_id: SeriesId
    adapter_name: str

    def __init__(
        self,
        *,
        adapter_name: str | None = None,
        backoff: BackoffPolicy | None = None,
        recorder: SessionRecorder | None = None,
    ) -> None:
        self.adapter_name = adapter_name or f"{self.series_id.value}-adapter"
        self.backoff = backoff or BackoffPolicy()
        self.recorder = recorder
        self.health = AdapterHealthTracker(self.adapter_name)

    @abstractmethod
    async def connect(self) -> None:
        """Establish upstream connection or initialize polling client."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Close upstream connection and clean up resources."""

    @abstractmethod
    async def normalize(self, raw_payload: Mapping[str, Any]) -> LiveTimingSnapshot:
        """Convert a series-specific upstream payload into a validated LiveTimingSnapshot."""

    @abstractmethod
    async def iter_raw_messages(self) -> AsyncIterator[Mapping[str, Any]]:
        """Yield raw upstream payloads from an established connection."""

    def _record_raw_if_enabled(self, payload: Mapping[str, Any], *, session_id: str) -> None:
        if self.recorder is not None:
            self.recorder.record_raw(
                payload,
                series_id=self.series_id,
                session_id=session_id,
                source=self.adapter_name,
            )

    async def stream_snapshots(self) -> AsyncIterator[LiveTimingSnapshot]:
        """Connect, normalize incoming messages, and auto-reconnect on transient failures."""
        attempt = 0
        while True:
            try:
                await self.connect()
                self.health.mark_connected()
                attempt = 0

                async for raw_payload in self.iter_raw_messages():
                    now_ms = time.time_ns() // 1_000_000
                    self.health.mark_connected(message_ms=now_ms)
                    snapshot = await self.normalize(raw_payload)
                    self._record_raw_if_enabled(
                        raw_payload,
                        session_id=snapshot.session.session_id,
                    )
                    yield snapshot
                # Graceful upstream stream end: reset and reconnect unless bounded.
                attempt += 1
                will_retry = (
                    self.backoff.max_attempts is None
                    or attempt <= self.backoff.max_attempts
                )
                self.health.mark_failure("upstream stream closed", will_retry=will_retry)
                await self.disconnect()
                if not will_retry:
                    return
                await asyncio.sleep(self.backoff.delay_for_attempt(attempt))
            except asyncio.CancelledError:
                self.health.mark_disconnected()
                with contextlib.suppress(Exception):
                    await self.disconnect()
                raise
            except Exception as exc:
                attempt += 1
                will_retry = (
                    self.backoff.max_attempts is None
                    or attempt <= self.backoff.max_attempts
                )
                self.health.mark_failure(str(exc), will_retry=will_retry)
                with contextlib.suppress(Exception):
                    await self.disconnect()
                if not will_retry:
                    raise
                await asyncio.sleep(self.backoff.delay_for_attempt(attempt))


class PollingAdapter(SeriesAdapter, ABC):
    """Shared base for HTTP JSON polling adapters with ETag caching and rate limiting."""

    DEFAULT_MIN_POLL_INTERVAL_SEC = 2.0

    def __init__(
        self,
        *,
        endpoint_url: str,
        poll_interval_sec: float = 3.0,
        request_timeout_sec: float = 10.0,
        min_poll_interval_sec: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        adapter_name: str | None = None,
        backoff: BackoffPolicy | None = None,
        recorder: SessionRecorder | None = None,
    ) -> None:
        super().__init__(adapter_name=adapter_name, backoff=backoff, recorder=recorder)
        effective_min = (
            self.DEFAULT_MIN_POLL_INTERVAL_SEC
            if min_poll_interval_sec is None
            else min_poll_interval_sec
        )
        if effective_min < 0:
            raise ValueError("min_poll_interval_sec cannot be negative")
        if poll_interval_sec < effective_min:
            raise ValueError(
                f"poll_interval_sec ({poll_interval_sec}s) violates minimum rate limit "
                f"({effective_min}s)"
            )

        self.endpoint_url = endpoint_url
        self.poll_interval_sec = poll_interval_sec
        self.request_timeout_sec = request_timeout_sec
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._etag: str | None = None
        self._last_modified: str | None = None

    async def connect(self) -> None:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.request_timeout_sec,
                transport=self._transport,
                headers={"Accept": "application/json", "User-Agent": "M-Stint/0.1"},
            )

    async def disconnect(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def fetch_once(self) -> dict[str, Any] | None:
        """Execute a single conditional HTTP GET, returning None on 304 Not Modified."""
        if self._client is None:
            await self.connect()
        assert self._client is not None

        headers: dict[str, str] = {}
        if self._etag:
            headers["If-None-Match"] = self._etag
        if self._last_modified:
            headers["If-Modified-Since"] = self._last_modified

        started_ns = time.monotonic_ns()
        response = await self._client.get(self.endpoint_url, headers=headers)
        latency_ms = max(0, (time.monotonic_ns() - started_ns) // 1_000_000)

        if response.status_code == 304:
            self.health.mark_connected(
                message_ms=time.time_ns() // 1_000_000,
                latency_ms=latency_ms,
            )
            return None

        response.raise_for_status()
        if etag := response.headers.get("ETag"):
            self._etag = etag
        if last_mod := response.headers.get("Last-Modified"):
            self._last_modified = last_mod

        self.health.mark_connected(
            message_ms=time.time_ns() // 1_000_000,
            latency_ms=latency_ms,
        )
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("expected JSON object from polling timing endpoint")
        return data

    async def iter_raw_messages(self) -> AsyncIterator[Mapping[str, Any]]:
        while True:
            payload = await self.fetch_once()
            if payload is not None:
                yield payload
            await asyncio.sleep(self.poll_interval_sec)
