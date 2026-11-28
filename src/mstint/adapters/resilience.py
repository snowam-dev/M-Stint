"""Reconnection backoff policies and adapter health tracking."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass

from mstint.schema.enums import AdapterConnectionStatus
from mstint.schema.models import FeedHealth


@dataclass(frozen=True, slots=True)
class BackoffPolicy:
    """Exponential backoff configuration with bounded jitter for resilient feeds."""

    initial_delay_sec: float = 1.0
    max_delay_sec: float = 60.0
    multiplier: float = 2.0
    jitter_ratio: float = 0.2
    max_attempts: int | None = None

    def __post_init__(self) -> None:
        if self.initial_delay_sec <= 0:
            raise ValueError("initial_delay_sec must be positive")
        if self.max_delay_sec < self.initial_delay_sec:
            raise ValueError("max_delay_sec must be >= initial_delay_sec")
        if self.multiplier < 1.0:
            raise ValueError("multiplier must be >= 1.0")
        if not 0.0 <= self.jitter_ratio <= 1.0:
            raise ValueError("jitter_ratio must be within [0.0, 1.0]")
        if self.max_attempts is not None and self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1 when set")

    def delay_for_attempt(
        self,
        attempt: int,
        *,
        rng: random.Random | None = None,
    ) -> float:
        """Calculate delay in seconds for a 1-based retry attempt."""
        if attempt < 1:
            raise ValueError("attempt must be >= 1")
        raw = self.initial_delay_sec * (self.multiplier ** (attempt - 1))
        capped = min(self.max_delay_sec, raw)
        if self.jitter_ratio == 0.0:
            return capped
        generator = rng or random
        spread = capped * self.jitter_ratio
        return max(0.0, capped + generator.uniform(-spread, spread))


class AdapterHealthTracker:
    """Tracks live adapter connectivity, latency, and reconnect attempts."""

    def __init__(self, adapter_name: str) -> None:
        self.adapter_name = adapter_name
        self.status = AdapterConnectionStatus.DISCONNECTED
        self.consecutive_failures = 0
        self.total_reconnects = 0
        self.last_upstream_message_ms: int | None = None
        self.upstream_latency_ms: int | None = None
        self.error_message: str | None = None

    def mark_connected(
        self,
        *,
        message_ms: int | None = None,
        latency_ms: int | None = None,
    ) -> None:
        self.status = AdapterConnectionStatus.CONNECTED
        self.consecutive_failures = 0
        self.error_message = None
        if message_ms is not None:
            self.last_upstream_message_ms = max(0, message_ms)
        if latency_ms is not None:
            self.upstream_latency_ms = max(0, latency_ms)

    def mark_failure(self, error: str, *, will_retry: bool) -> None:
        self.consecutive_failures += 1
        self.error_message = error
        if will_retry:
            self.total_reconnects += 1
            self.status = (
                AdapterConnectionStatus.DEGRADED
                if self.consecutive_failures >= 3
                else AdapterConnectionStatus.RECONNECTING
            )
        else:
            self.status = AdapterConnectionStatus.DISCONNECTED

    def mark_disconnected(self) -> None:
        self.status = AdapterConnectionStatus.DISCONNECTED

    def to_feed_health(self, *, now_ms: int | None = None) -> FeedHealth:
        last_msg = self.last_upstream_message_ms
        if last_msg is None and self.status == AdapterConnectionStatus.CONNECTED:
            last_msg = now_ms if now_ms is not None else (time.time_ns() // 1_000_000)
        return FeedHealth(
            status=self.status,
            adapter_name=self.adapter_name,
            last_upstream_message_ms=last_msg,
            upstream_latency_ms=self.upstream_latency_ms,
            error_message=self.error_message,
        )
