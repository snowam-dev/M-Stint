"""Throttled WebSocket delta broadcaster (250-500ms batching) for live timing feeds."""

from __future__ import annotations

import asyncio
import contextlib
import json
from dataclasses import dataclass, field
from enum import StrEnum

from fastapi import WebSocket

from mstint.engine.store import InMemoryStateStore, TimingStateStore, build_ws_envelope
from mstint.schema.delta import LiveTimingDelta, compute_snapshot_delta
from mstint.schema.enums import SeriesId
from mstint.schema.models import LiveTimingSnapshot


class LiveStreamMode(StrEnum):
    """WebSocket payload mode requested by a frontend client."""

    DELTA = "delta"
    SNAPSHOT = "snapshot"


@dataclass
class _ClientConn:
    websocket: WebSocket
    mode: LiveStreamMode
    has_base_snapshot: bool = False
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


@dataclass
class _SeriesChannel:
    last_broadcast_snapshot: LiveTimingSnapshot | None = None
    pending_snapshot: LiveTimingSnapshot | None = None
    last_broadcast_at: float | None = None
    flush_task: asyncio.Task[None] | None = None
    clients: dict[WebSocket, _ClientConn] = field(default_factory=dict)
    snapshots_ingested: int = 0
    snapshots_flushed: int = 0
    deltas_sent: int = 0
    full_snapshots_sent: int = 0
    coalesced_drops: int = 0


def delta_has_changes(delta: LiveTimingDelta) -> bool:
    """Return True when a delta carries at least one meaningful state change."""
    return bool(
        delta.session_patch
        or delta.weather_patch
        or delta.competitor_order is not None
        or delta.competitors_upserted
        or delta.competitors_removed
        or delta.race_control_added
        or delta.feed_health_patch
    )


class LiveTimingBroadcaster:
    """Coalesces rapid adapter updates and broadcasts delta patches at a throttled cadence."""

    def __init__(
        self,
        store: TimingStateStore | None = None,
        *,
        throttle_ms: int = 300,
    ) -> None:
        if throttle_ms < 0:
            raise ValueError("throttle_ms cannot be negative")
        self.store: TimingStateStore = store or InMemoryStateStore()
        self.throttle_ms = throttle_ms
        self._channels: dict[SeriesId, _SeriesChannel] = {}
        self._closed = False

    def _get_channel(self, series_id: SeriesId) -> _SeriesChannel:
        channel = self._channels.get(series_id)
        if channel is None:
            channel = _SeriesChannel()
            self._channels[series_id] = channel
        return channel

    async def shutdown(self) -> None:
        """Flush pending tasks and close all active WebSocket connections."""
        self._closed = True
        for channel in self._channels.values():
            if channel.flush_task is not None:
                channel.flush_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await channel.flush_task
                channel.flush_task = None
            for ws in list(channel.clients):
                with contextlib.suppress(Exception):
                    await ws.close()
            channel.clients.clear()

    async def register_client(
        self,
        websocket: WebSocket,
        series_id: SeriesId,
        mode: LiveStreamMode = LiveStreamMode.DELTA,
    ) -> None:
        """Accept a WebSocket subscriber and push the latest snapshot immediately."""
        await websocket.accept()
        channel = self._get_channel(series_id)
        conn = _ClientConn(websocket=websocket, mode=mode, has_base_snapshot=False)
        channel.clients[websocket] = conn

        initial = channel.last_broadcast_snapshot or await self.store.get_snapshot(series_id)
        if initial is not None:
            envelope = build_ws_envelope(
                frame_type="snapshot",
                sequence=initial.sequence,
                payload=initial.model_dump(mode="json", by_alias=True),
            )
            async with conn.send_lock:
                await websocket.send_json(envelope)
            conn.has_base_snapshot = True
            channel.full_snapshots_sent += 1

    async def send_pong(self, websocket: WebSocket, series_id: SeriesId) -> None:
        """Send a serialized keepalive pong frame without racing active delta broadcasts."""
        channel = self._channels.get(series_id)
        conn = channel.clients.get(websocket) if channel is not None else None
        if conn is None:
            await websocket.send_json({"type": "pong"})
            return
        async with conn.send_lock:
            await websocket.send_json({"type": "pong"})

    def unregister_client(self, websocket: WebSocket, series_id: SeriesId) -> None:
        """Remove a disconnected WebSocket subscriber."""
        channel = self._channels.get(series_id)
        if channel is not None:
            channel.clients.pop(websocket, None)

    async def publish_snapshot(self, snapshot: LiveTimingSnapshot) -> None:
        """Store latest snapshot immediately and schedule throttled delta fan-out."""
        if self._closed:
            return

        series_id = snapshot.series_id
        await self.store.set_snapshot(snapshot)
        channel = self._get_channel(series_id)
        channel.snapshots_ingested += 1

        if channel.pending_snapshot is not None:
            channel.coalesced_drops += 1
        channel.pending_snapshot = snapshot

        if self.throttle_ms == 0:
            await self._flush_channel(series_id)
            return

        loop = asyncio.get_running_loop()
        now = loop.time()
        min_gap_sec = self.throttle_ms / 1000.0

        if (
            channel.last_broadcast_at is None
            or (now - channel.last_broadcast_at) >= min_gap_sec
        ):
            if channel.flush_task is not None and not channel.flush_task.done():
                channel.flush_task.cancel()
                channel.flush_task = None
            await self._flush_channel(series_id)
            return

        if channel.flush_task is None or channel.flush_task.done():
            remaining_sec = max(0.0, min_gap_sec - (now - channel.last_broadcast_at))
            channel.flush_task = asyncio.create_task(
                self._delayed_flush(series_id, remaining_sec),
                name=f"mstint-flush-{series_id.value}",
            )

    async def _delayed_flush(self, series_id: SeriesId, delay_sec: float) -> None:
        await asyncio.sleep(delay_sec)
        if not self._closed:
            await self._flush_channel(series_id)

    async def _flush_channel(self, series_id: SeriesId) -> None:
        channel = self._channels.get(series_id)
        if channel is None or channel.pending_snapshot is None:
            return

        target = channel.pending_snapshot
        channel.pending_snapshot = None

        prev = channel.last_broadcast_snapshot
        can_diff = (
            prev is not None
            and prev.session.session_id == target.session.session_id
            and target.sequence > prev.sequence
        )
        delta: LiveTimingDelta | None = None
        if can_diff:
            assert prev is not None
            delta = compute_snapshot_delta(prev, target)
            if not delta_has_changes(delta):
                channel.last_broadcast_snapshot = target
                return

        channel.last_broadcast_snapshot = target
        channel.last_broadcast_at = asyncio.get_running_loop().time()
        channel.snapshots_flushed += 1

        full_envelope = build_ws_envelope(
            frame_type="snapshot",
            sequence=target.sequence,
            payload=target.model_dump(mode="json", by_alias=True),
        )
        delta_envelope = (
            build_ws_envelope(
                frame_type="delta",
                sequence=delta.sequence,
                payload=delta.model_dump(mode="json", by_alias=True),
            )
            if delta is not None
            else None
        )

        # Publish serialized envelope to external Pub/Sub store (e.g. Redis).
        outbound_for_pubsub = delta_envelope or full_envelope
        await self.store.publish_frame(series_id, json.dumps(outbound_for_pubsub))

        if not channel.clients:
            return

        stale: list[WebSocket] = []
        for ws, conn in list(channel.clients.items()):
            if conn.mode == LiveStreamMode.DELTA and conn.has_base_snapshot and delta_envelope:
                msg = delta_envelope
                channel.deltas_sent += 1
            else:
                msg = full_envelope
                conn.has_base_snapshot = True
                channel.full_snapshots_sent += 1

            try:
                async with conn.send_lock:
                    await ws.send_json(msg)
            except Exception:
                stale.append(ws)

        for ws in stale:
            self.unregister_client(ws, series_id)

    async def flush_now(self, series_id: SeriesId) -> None:
        """Immediately flush any queued snapshot for a series (useful in tests/shutdown)."""
        channel = self._channels.get(series_id)
        if channel is None:
            return
        if channel.flush_task is not None and not channel.flush_task.done():
            channel.flush_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await channel.flush_task
            channel.flush_task = None
        await self._flush_channel(series_id)

    def metrics(self) -> dict[str, dict[str, int]]:
        """Return per-series ingestion, coalescing, delta, and subscriber metrics."""
        return {
            series_id.value: {
                "connectedClients": len(ch.clients),
                "snapshotsIngested": ch.snapshots_ingested,
                "snapshotsFlushed": ch.snapshots_flushed,
                "coalescedDrops": ch.coalesced_drops,
                "deltasSent": ch.deltas_sent,
                "fullSnapshotsSent": ch.full_snapshots_sent,
            }
            for series_id, ch in sorted(self._channels.items(), key=lambda item: item[0].value)
        }
