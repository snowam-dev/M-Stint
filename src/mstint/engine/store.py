"""Live timing state store abstractions (in-memory default and Redis-ready adapter)."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Mapping
from typing import Any, Protocol

from mstint.schema.enums import SeriesId
from mstint.schema.models import LiveTimingSnapshot


class AsyncRedisLike(Protocol):
    """Minimal async Redis client protocol (compatible with redis.asyncio.Redis)."""

    async def get(self, name: str) -> str | bytes | None: ...
    async def set(self, name: str, value: str | bytes, ex: int | None = None) -> Any: ...
    async def delete(self, *names: str) -> Any: ...
    async def keys(self, pattern: str) -> list[Any]: ...
    async def publish(self, channel: str, message: str | bytes) -> Any: ...


class TimingStateStore(ABC):
    """Abstract live snapshot store powering initial REST loads and Pub/Sub distribution."""

    @abstractmethod
    async def get_snapshot(self, series_id: SeriesId) -> LiveTimingSnapshot | None:
        """Retrieve the latest normalized snapshot for a championship."""

    @abstractmethod
    async def set_snapshot(self, snapshot: LiveTimingSnapshot) -> None:
        """Persist the latest normalized snapshot for a championship."""

    @abstractmethod
    async def delete_snapshot(self, series_id: SeriesId) -> None:
        """Remove a championship's live snapshot when a session closes."""

    @abstractmethod
    async def list_live_snapshots(self) -> list[LiveTimingSnapshot]:
        """Return all currently stored live snapshots ordered by seriesId."""

    @abstractmethod
    async def publish_frame(self, series_id: SeriesId, envelope_json: str) -> None:
        """Publish an encoded snapshot or delta frame to subscribers."""


class InMemoryStateStore(TimingStateStore):
    """Zero-dependency in-process RAM store with asyncio Pub/Sub fan-out."""

    def __init__(self) -> None:
        self._snapshots: dict[SeriesId, LiveTimingSnapshot] = {}
        self._subscribers: dict[SeriesId, set[asyncio.Queue[str]]] = {}

    async def get_snapshot(self, series_id: SeriesId) -> LiveTimingSnapshot | None:
        return self._snapshots.get(series_id)

    async def set_snapshot(self, snapshot: LiveTimingSnapshot) -> None:
        self._snapshots[snapshot.series_id] = snapshot

    async def delete_snapshot(self, series_id: SeriesId) -> None:
        self._snapshots.pop(series_id, None)

    async def list_live_snapshots(self) -> list[LiveTimingSnapshot]:
        return [
            self._snapshots[sid]
            for sid in sorted(self._snapshots, key=lambda item: item.value)
        ]

    async def publish_frame(self, series_id: SeriesId, envelope_json: str) -> None:
        queues = self._subscribers.get(series_id)
        if not queues:
            return
        for queue in list(queues):
            if queue.full():
                # Drop oldest buffered frame for slow local subscribers rather than blocking.
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(envelope_json)

    async def subscribe(
        self, series_id: SeriesId, *, max_queue: int = 128
    ) -> AsyncIterator[str]:
        """Subscribe to published frame JSON strings for a championship."""
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=max_queue)
        self._subscribers.setdefault(series_id, set()).add(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            subs = self._subscribers.get(series_id)
            if subs is not None:
                subs.discard(queue)
                if not subs:
                    self._subscribers.pop(series_id, None)


class RedisStateStore(TimingStateStore):
    """Redis-backed snapshot cache and Pub/Sub distributor for multi-worker deployments."""

    def __init__(
        self,
        client: AsyncRedisLike,
        *,
        key_prefix: str = "mstint",
        snapshot_ttl_sec: int = 3600,
    ) -> None:
        self._client = client
        self._prefix = key_prefix.rstrip(":")
        self._ttl_sec = snapshot_ttl_sec

    def _snapshot_key(self, series_id: SeriesId) -> str:
        return f"{self._prefix}:snapshot:{series_id.value}"

    def _channel_name(self, series_id: SeriesId) -> str:
        return f"{self._prefix}:live:{series_id.value}"

    async def get_snapshot(self, series_id: SeriesId) -> LiveTimingSnapshot | None:
        raw = await self._client.get(self._snapshot_key(series_id))
        if raw is None:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return LiveTimingSnapshot.model_validate_json(raw)

    async def set_snapshot(self, snapshot: LiveTimingSnapshot) -> None:
        payload = snapshot.model_dump_json(by_alias=True)
        await self._client.set(
            self._snapshot_key(snapshot.series_id),
            payload,
            ex=self._ttl_sec,
        )

    async def delete_snapshot(self, series_id: SeriesId) -> None:
        await self._client.delete(self._snapshot_key(series_id))

    async def list_live_snapshots(self) -> list[LiveTimingSnapshot]:
        pattern = f"{self._prefix}:snapshot:*"
        raw_keys = await self._client.keys(pattern)
        snapshots: list[LiveTimingSnapshot] = []
        for raw_key in sorted(raw_keys):
            key_str = raw_key.decode("utf-8") if isinstance(raw_key, bytes) else str(raw_key)
            series_slug = key_str.rsplit(":", maxsplit=1)[-1]
            try:
                series_id = SeriesId(series_slug)
            except ValueError:
                continue
            snap = await self.get_snapshot(series_id)
            if snap is not None:
                snapshots.append(snap)
        snapshots.sort(key=lambda item: item.series_id.value)
        return snapshots

    async def publish_frame(self, series_id: SeriesId, envelope_json: str) -> None:
        await self._client.publish(self._channel_name(series_id), envelope_json)


def build_ws_envelope(
    *,
    frame_type: str,
    sequence: int,
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    """Build canonical WebSocket JSON envelope shared across replay and live broadcasters."""
    return {
        "type": frame_type,
        "sequence": sequence,
        "payload": dict(payload),
    }
