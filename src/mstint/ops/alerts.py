"""Monitoring, stall detection watchdog, and Discord/Telegram webhook alerts (Phase 7)."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any

import httpx

if TYPE_CHECKING:
    from mstint.engine.scheduler import SessionScheduler


class AlertChannelType(StrEnum):
    """Supported outbound notification webhook providers."""

    DISCORD = "discord"
    TELEGRAM = "telegram"
    GENERIC = "generic"


@dataclass(frozen=True, slots=True)
class AlertEvent:
    """Structured operational alert emitted by FeedWatchdog."""

    key: str
    severity: str
    title: str
    message: str
    series_id: str
    session_id: str


class WebhookAlertNotifier:
    """Sends non-blocking Discord, Telegram, or generic webhook notifications with cooldown."""

    def __init__(
        self,
        *,
        channel: AlertChannelType = AlertChannelType.DISCORD,
        webhook_url: str | None = None,
        telegram_bot_token: str | None = None,
        telegram_chat_id: str | None = None,
        cooldown_sec: float = 300.0,
        transport: httpx.AsyncBaseTransport | None = None,
        clock_sec: Callable[[], float] | None = None,
    ) -> None:
        self.channel = channel
        self.webhook_url = webhook_url
        self.telegram_bot_token = telegram_bot_token
        self.telegram_chat_id = telegram_chat_id
        self.cooldown_sec = max(0.0, cooldown_sec)
        self._transport = transport
        self._clock_sec = clock_sec or time.monotonic
        self._last_sent_at: dict[str, float] = {}
        self.sent_events: list[AlertEvent] = []

    @property
    def is_configured(self) -> bool:
        if self.channel == AlertChannelType.TELEGRAM:
            return bool(self.telegram_bot_token and self.telegram_chat_id)
        return bool(self.webhook_url)

    def _can_send(self, key: str, *, force: bool = False) -> bool:
        if force or self.cooldown_sec == 0:
            return True
        last = self._last_sent_at.get(key)
        if last is None:
            return True
        return (self._clock_sec() - last) >= self.cooldown_sec

    def _build_request(self, event: AlertEvent) -> tuple[str, dict[str, Any]]:
        text = f"[{event.severity}] {event.title}\n{event.message}"
        if self.channel == AlertChannelType.TELEGRAM:
            assert self.telegram_bot_token is not None
            assert self.telegram_chat_id is not None
            url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage"
            return url, {"chat_id": self.telegram_chat_id, "text": text}

        if self.channel == AlertChannelType.DISCORD:
            assert self.webhook_url is not None
            color = 0xEF4444 if event.severity == "CRITICAL" else 0x10B981
            return self.webhook_url, {
                "content": f"**{event.title}**",
                "embeds": [
                    {
                        "title": event.title,
                        "description": event.message,
                        "color": color,
                        "fields": [
                            {"name": "Series", "value": event.series_id.upper(), "inline": True},
                            {"name": "Session", "value": event.session_id, "inline": True},
                        ],
                    }
                ],
            }

        assert self.webhook_url is not None
        return self.webhook_url, {
            "severity": event.severity,
            "title": event.title,
            "message": event.message,
            "seriesId": event.series_id,
            "sessionId": event.session_id,
        }

    async def notify(self, event: AlertEvent, *, force: bool = False) -> bool:
        """Deliver an alert if configured and outside cooldown. Returns True when sent."""
        if not self.is_configured or not self._can_send(event.key, force=force):
            return False

        url, body = self._build_request(event)
        async with httpx.AsyncClient(timeout=5.0, transport=self._transport) as client:
            resp = await client.post(url, json=body)
            resp.raise_for_status()

        self._last_sent_at[event.key] = self._clock_sec()
        self.sent_events.append(event)
        return True


class FeedWatchdog:
    """Checks active adapter workers for errors or 30s+ data stalls and triggers alerts."""

    def __init__(
        self,
        scheduler: SessionScheduler,
        notifier: WebhookAlertNotifier,
        *,
        stall_threshold_ms: int = 30_000,
        now_ms_fn: Callable[[], int] | None = None,
    ) -> None:
        if stall_threshold_ms <= 0:
            raise ValueError("stall_threshold_ms must be positive")
        self.scheduler = scheduler
        self.notifier = notifier
        self.stall_threshold_ms = stall_threshold_ms
        self._now_ms_fn = now_ms_fn or (lambda: time.time_ns() // 1_000_000)
        self._active_alerts: set[str] = set()
        self._worker_started_at_ms: dict[str, int] = {}
        self._task: asyncio.Task[None] | None = None
        self._stop_requested = False

    async def check_once(self) -> list[AlertEvent]:
        """Inspect all running adapter workers once and send stall/error/recovery alerts."""
        now_ms = self._now_ms_fn()
        emitted: list[AlertEvent] = []
        statuses = self.scheduler.worker_statuses()
        current_ids = {item["sessionId"] for item in statuses}

        # Clean up tracking for sessions that finished cleanly.
        for gone_id in list(self._worker_started_at_ms):
            if gone_id not in current_ids:
                self._worker_started_at_ms.pop(gone_id, None)
                self._active_alerts.discard(gone_id)

        for item in statuses:
            session_id = str(item["sessionId"])
            series_id = str(item["seriesId"])
            health = item["health"]
            worker_error = item.get("workerError")

            started_ms = self._worker_started_at_ms.setdefault(session_id, now_ms)
            last_msg_ms = health.get("lastUpstreamMessageMs")
            reference_ms = last_msg_ms if last_msg_ms is not None else started_ms
            silent_ms = max(0, now_ms - reference_ms)
            health_status = str(health.get("status") or "DISCONNECTED")

            issue: str | None = None
            if worker_error:
                issue = f"Adapter worker crashed: {worker_error}"
            elif (
                health_status in {"DEGRADED", "DISCONNECTED"}
                and silent_ms >= self.stall_threshold_ms
            ):
                detail = health.get("errorMessage") or "no feed"
                issue = f"Adapter status is {health_status} ({detail})"
            elif silent_ms >= self.stall_threshold_ms:
                issue = f"No upstream timing data received for {silent_ms // 1000}s"

            if issue is not None:
                event = AlertEvent(
                    key=f"stall:{session_id}",
                    severity="CRITICAL",
                    title=f"M-Stint Feed Alert ({series_id.upper()})",
                    message=issue,
                    series_id=series_id,
                    session_id=session_id,
                )
                self._active_alerts.add(session_id)
                if await self.notifier.notify(event):
                    emitted.append(event)
            elif session_id in self._active_alerts:
                self._active_alerts.discard(session_id)
                recovery = AlertEvent(
                    key=f"recovery:{session_id}",
                    severity="RECOVERED",
                    title=f"M-Stint Feed Recovered ({series_id.upper()})",
                    message="Upstream timing feed resumed normally.",
                    series_id=series_id,
                    session_id=session_id,
                )
                if await self.notifier.notify(recovery, force=True):
                    emitted.append(recovery)

        return emitted

    def start_loop(self, *, interval_sec: float = 10.0) -> None:
        if self._task is not None:
            return
        self._stop_requested = False
        self._task = asyncio.create_task(
            self._run_loop(interval_sec=interval_sec),
            name="mstint-feed-watchdog",
        )

    async def _run_loop(self, *, interval_sec: float) -> None:
        while not self._stop_requested:
            with contextlib.suppress(Exception):
                await self.check_once()
            await asyncio.sleep(interval_sec)

    async def stop(self) -> None:
        self._stop_requested = True
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
