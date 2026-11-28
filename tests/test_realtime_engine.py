"""Tests for Phase 4 Real-Time Backend: store, throttled delta broadcaster, scheduler, and app."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from mstint.adapters.base import SeriesAdapter
from mstint.engine import (
    InMemoryStateStore,
    LiveTimingBroadcaster,
    RedisStateStore,
    ScheduledSession,
    SessionScheduler,
    SQLiteScheduleRepository,
    create_engine_app,
)
from mstint.replay import build_sample_snapshots, load_seed_snapshot
from mstint.schema import (
    LiveTimingDelta,
    LiveTimingSnapshot,
    SeriesId,
    SessionType,
    apply_snapshot_delta,
)


class _FakeAsyncRedis:
    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.published: list[tuple[str, str]] = []

    async def get(self, name: str) -> str | None:
        return self.kv.get(name)

    async def set(self, name: str, value: str | bytes, ex: int | None = None) -> bool:
        self.kv[name] = value.decode("utf-8") if isinstance(value, bytes) else value
        return True

    async def delete(self, *names: str) -> int:
        removed = 0
        for name in names:
            if name in self.kv:
                del self.kv[name]
                removed += 1
        return removed

    async def keys(self, pattern: str) -> list[str]:
        prefix = pattern.rstrip("*")
        return [key for key in self.kv if key.startswith(prefix)]

    async def publish(self, channel: str, message: str | bytes) -> int:
        text = message.decode("utf-8") if isinstance(message, bytes) else message
        self.published.append((channel, text))
        return 1


class _FakeLiveAdapter(SeriesAdapter):
    series_id = SeriesId.F1

    def __init__(
        self,
        snapshots: list[LiveTimingSnapshot],
        *,
        step_delay_sec: float = 0.01,
    ) -> None:
        super().__init__(adapter_name="fake-f1-live")
        self._snapshots = snapshots
        self._step_delay_sec = step_delay_sec
        self.connected = False
        self.disconnected = False

    async def connect(self) -> None:
        self.connected = True

    async def disconnect(self) -> None:
        self.disconnected = True

    async def normalize(self, raw_payload: Mapping[str, Any]) -> LiveTimingSnapshot:
        return LiveTimingSnapshot.model_validate(raw_payload)

    async def iter_raw_messages(self) -> AsyncIterator[Mapping[str, Any]]:
        for snap in self._snapshots:
            yield snap.model_dump(mode="json", by_alias=True)
            await asyncio.sleep(self._step_delay_sec)
        # Stay open idle until scheduler cancels the worker at window end.
        await asyncio.sleep(60.0)


def test_in_memory_and_redis_state_stores() -> None:
    f1 = load_seed_snapshot(SeriesId.F1)
    wec = load_seed_snapshot(SeriesId.WEC)

    async def verify() -> None:
        mem = InMemoryStateStore()
        await mem.set_snapshot(wec)
        await mem.set_snapshot(f1)
        assert [s.series_id for s in await mem.list_live_snapshots()] == [SeriesId.F1, SeriesId.WEC]
        assert await mem.get_snapshot(SeriesId.F1) == f1
        await mem.delete_snapshot(SeriesId.WEC)
        assert await mem.get_snapshot(SeriesId.WEC) is None

        fake_redis = _FakeAsyncRedis()
        redis_store = RedisStateStore(fake_redis, key_prefix="mstint-test")
        await redis_store.set_snapshot(f1)
        await redis_store.set_snapshot(wec)
        assert "mstint-test:snapshot:f1" in fake_redis.kv
        assert await redis_store.get_snapshot(SeriesId.F1) == f1
        assert [s.series_id for s in await redis_store.list_live_snapshots()] == [
            SeriesId.F1,
            SeriesId.WEC,
        ]
        await redis_store.publish_frame(SeriesId.F1, '{"type":"delta"}')
        assert fake_redis.published == [("mstint-test:live:f1", '{"type":"delta"}')]

    asyncio.run(verify())


def test_broadcaster_throttling_coalescing_and_bandwidth_savings() -> None:
    seed = load_seed_snapshot(SeriesId.F1)
    snaps = build_sample_snapshots(seed, frame_count=6, step_ms=300)

    async def verify() -> None:
        store = InMemoryStateStore()
        broadcaster = LiveTimingBroadcaster(store, throttle_ms=80)
        received: list[dict[str, Any]] = []

        async def consumer() -> None:
            async for raw in store.subscribe(SeriesId.F1):
                received.append(json.loads(raw))
                if len(received) == 2:
                    break

        sub_task = asyncio.create_task(consumer())
        await asyncio.sleep(0.01)

        # Frame 0 emits immediately; frames 1..4 arrive in rapid burst within 80ms window.
        await broadcaster.publish_snapshot(snaps[0])
        for snap in snaps[1:5]:
            await broadcaster.publish_snapshot(snap)
            await asyncio.sleep(0.005)

        # Even before flush completes, REST store already reflects newest snapshot #4.
        latest_in_store = await store.get_snapshot(SeriesId.F1)
        assert latest_in_store is not None
        assert latest_in_store.sequence == snaps[4].sequence

        await asyncio.wait_for(sub_task, timeout=1.0)
        await broadcaster.shutdown()

        assert len(received) == 2
        assert received[0]["type"] == "snapshot"
        assert received[1]["type"] == "delta"
        assert received[1]["sequence"] == snaps[4].sequence

        metrics = broadcaster.metrics()["f1"]
        assert metrics["snapshotsIngested"] == 5
        assert metrics["snapshotsFlushed"] == 2
        assert metrics["coalescedDrops"] == 3

        # Delta JSON must be substantially smaller than full snapshot JSON.
        full_bytes = len(json.dumps(received[0]["payload"]))
        delta_bytes = len(json.dumps(received[1]["payload"]))
        assert delta_bytes < full_bytes * 0.6

    asyncio.run(verify())


def test_broadcaster_skips_noop_updates() -> None:
    seed = load_seed_snapshot(SeriesId.F1)
    noop = seed.model_copy(
        update={
            "timestamp_ms": seed.timestamp_ms + 500,
            "sequence": seed.sequence + 1,
        }
    )

    async def verify() -> None:
        store = InMemoryStateStore()
        broadcaster = LiveTimingBroadcaster(store, throttle_ms=0)
        await broadcaster.publish_snapshot(seed)
        await broadcaster.publish_snapshot(noop)
        metrics = broadcaster.metrics()["f1"]
        assert metrics["snapshotsIngested"] == 2
        assert metrics["snapshotsFlushed"] == 1
        await broadcaster.shutdown()

    asyncio.run(verify())


def test_sqlite_repository_and_scheduler_window_lifecycle(tmp_path: Path) -> None:
    db_path = tmp_path / "calendar.db"
    repo = SQLiteScheduleRepository(db_path)

    starts = datetime(2026, 7, 5, 14, 0, tzinfo=UTC)
    ends = datetime(2026, 7, 5, 16, 0, tzinfo=UTC)
    session = ScheduledSession(
        session_id="2026-f1-silverstone-race",
        series_id=SeriesId.F1,
        event_id="2026-f1-silverstone",
        event_name="British Grand Prix",
        session_name="Race",
        session_type=SessionType.RACE,
        starts_at=starts,
        ends_at=ends,
    )
    repo.upsert_session(session)
    repo.close()

    # Reopen from disk to verify persistence and window calculations (-15m / +30m).
    reopened = SQLiteScheduleRepository(db_path)
    loaded = reopened.get_session("2026-f1-silverstone-race")
    assert loaded is not None
    assert loaded.is_active_at(starts - timedelta(minutes=16)) is False
    assert loaded.is_active_at(starts - timedelta(minutes=15)) is True
    assert loaded.is_active_at(ends + timedelta(minutes=30)) is True
    assert loaded.is_active_at(ends + timedelta(minutes=31)) is False

    seed = load_seed_snapshot(SeriesId.F1)
    snaps = build_sample_snapshots(seed, frame_count=3, step_ms=200)
    created_adapters: list[_FakeLiveAdapter] = []

    def factory(_sess: ScheduledSession) -> _FakeLiveAdapter:
        adapter = _FakeLiveAdapter(snaps, step_delay_sec=0.01)
        created_adapters.append(adapter)
        return adapter

    async def verify_scheduler() -> None:
        store = InMemoryStateStore()
        broadcaster = LiveTimingBroadcaster(store, throttle_ms=0)
        scheduler = SessionScheduler(reopened, broadcaster, adapter_factory=factory)

        # Too early (-20m): nothing starts.
        res_early = await scheduler.reconcile_once(starts - timedelta(minutes=20))
        assert res_early.started == []
        assert res_early.active == []

        # Inside activation window (-15m): worker starts and streams snapshots.
        res_start = await scheduler.reconcile_once(starts - timedelta(minutes=15))
        assert res_start.started == ["2026-f1-silverstone-race"]
        assert res_start.active == ["2026-f1-silverstone-race"]

        await asyncio.sleep(0.08)
        live = await store.get_snapshot(SeriesId.F1)
        assert live is not None
        assert live.sequence == snaps[-1].sequence

        # Past post-race window (+31m): worker stops and disconnects adapter cleanly.
        res_stop = await scheduler.reconcile_once(ends + timedelta(minutes=31))
        assert res_stop.stopped == ["2026-f1-silverstone-race"]
        assert res_stop.active == []
        assert created_adapters[0].disconnected is True

        await scheduler.stop_all()
        await broadcaster.shutdown()

    asyncio.run(verify_scheduler())
    reopened.close()


def test_engine_app_rest_ws_delta_and_schedule_api() -> None:
    seed = load_seed_snapshot(SeriesId.F1)
    snaps = build_sample_snapshots(seed, frame_count=4, step_ms=200)

    def factory(_sess: ScheduledSession) -> _FakeLiveAdapter:
        return _FakeLiveAdapter(snaps, step_delay_sec=0.02)

    repo = SQLiteScheduleRepository(":memory:")
    app = create_engine_app(
        repository=repo,
        throttle_ms=25,
        scheduler_interval_sec=60.0,
        adapter_factory=factory,
    )

    now = datetime.now(UTC)
    active_payload = ScheduledSession(
        session_id="live-f1-test",
        series_id=SeriesId.F1,
        event_id="2026-f1-monaco",
        event_name="Monaco GP",
        session_name="Race",
        session_type=SessionType.RACE,
        starts_at=now - timedelta(minutes=5),
        ends_at=now + timedelta(minutes=60),
    ).model_dump(mode="json", by_alias=True)

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/live/f1").status_code == 404

        with client.websocket_connect("/live/f1?mode=delta") as ws:
            created = client.post("/api/schedule", json=active_payload)
            assert created.status_code == 201

            received: list[dict[str, Any]] = []
            # Expect initial snapshot plus at least one delta before reaching final sequence.
            while True:
                msg = ws.receive_json()
                received.append(msg)
                if msg["sequence"] >= snaps[-1].sequence:
                    break

        assert received[0]["type"] == "snapshot"
        reconstructed = LiveTimingSnapshot.model_validate(received[0]["payload"])
        for msg in received[1:]:
            if msg["type"] == "delta":
                reconstructed = apply_snapshot_delta(
                    reconstructed,
                    LiveTimingDelta.model_validate(msg["payload"]),
                )
            else:
                reconstructed = LiveTimingSnapshot.model_validate(msg["payload"])

        assert reconstructed == snaps[-1]

        hub_resp = client.get("/api/live")
        assert hub_resp.status_code == 200
        hub_items = hub_resp.json()
        assert len(hub_items) == 1
        assert hub_items[0]["seriesId"] == "f1"

        snap_resp = client.get("/api/live/f1")
        assert snap_resp.status_code == 200
        assert LiveTimingSnapshot.model_validate(snap_resp.json()) == snaps[-1]

        metrics_resp = client.get("/api/engine/metrics")
        assert metrics_resp.status_code == 200
        assert len(metrics_resp.json()["workers"]) == 1

        global_hub_resp = client.get("/api/hub")
        assert global_hub_resp.status_code == 200
        hub_body = global_hub_resp.json()
        assert len(hub_body["liveNow"]) == 1
        assert hub_body["liveNow"][0]["leaderName"] == snaps[-1].competitors[0].active_driver_name
        assert len(hub_body["upcomingWeekend"]) == 1
        assert hub_body["upcomingWeekend"][0]["isActiveWindow"] is True
        assert len(hub_body["supportedSeries"]) == len(SeriesId)
        assert all(item["adapterAvailable"] for item in hub_body["supportedSeries"])

        del_resp = client.delete("/api/schedule/live-f1-test")
        assert del_resp.status_code == 200
        assert del_resp.json()["reconcile"]["stopped"] == ["live-f1-test"]
        assert client.get("/api/schedule").json() == []

    repo.close()
