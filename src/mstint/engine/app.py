"""Unified FastAPI real-time engine with REST snapshots, throttled delta WS, and scheduler."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect

from mstint.engine.broadcaster import LiveStreamMode, LiveTimingBroadcaster
from mstint.engine.scheduler import (
    AdapterFactory,
    ScheduledSession,
    ScheduleRepository,
    SessionScheduler,
    SQLiteScheduleRepository,
)
from mstint.engine.store import InMemoryStateStore, TimingStateStore
from mstint.schema.enums import SeriesId


def create_engine_app(
    *,
    store: TimingStateStore | None = None,
    repository: ScheduleRepository | None = None,
    throttle_ms: int = 300,
    scheduler_interval_sec: float = 30.0,
    adapter_factory: AdapterFactory | None = None,
    auto_start_scheduler: bool = True,
) -> FastAPI:
    """Create the Phase 4 FastAPI + WebSocket real-time timing backend."""
    state_store = store or InMemoryStateStore()
    schedule_repo = repository or SQLiteScheduleRepository(":memory:")
    broadcaster = LiveTimingBroadcaster(state_store, throttle_ms=throttle_ms)
    scheduler = SessionScheduler(
        schedule_repo,
        broadcaster,
        adapter_factory=adapter_factory,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if auto_start_scheduler:
            await scheduler.reconcile_once()
            scheduler.start_loop(interval_sec=scheduler_interval_sec)
        try:
            yield
        finally:
            await scheduler.stop_all()
            await broadcaster.shutdown()

    app = FastAPI(
        title="M-Stint Real-Time Timing Engine",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.store = state_store
    app.state.repository = schedule_repo
    app.state.broadcaster = broadcaster
    app.state.scheduler = scheduler

    @app.get("/health")
    async def health() -> dict[str, Any]:
        live_snaps = await state_store.list_live_snapshots()
        return {
            "status": "ok",
            "throttleMs": broadcaster.throttle_ms,
            "liveSeries": [snap.series_id.value for snap in live_snaps],
            "activeWorkers": scheduler.active_session_ids,
        }

    @app.get("/api/live")
    async def list_live_sessions() -> list[dict[str, Any]]:
        live_snaps = await state_store.list_live_snapshots()
        return [
            {
                "seriesId": snap.series_id.value,
                "eventId": snap.event_id,
                "eventName": snap.event_name,
                "sessionId": snap.session.session_id,
                "sessionName": snap.session.name,
                "status": snap.session.status.value,
                "timingFormat": snap.session.timing_format.value,
                "competitorCount": len(snap.competitors),
                "timestampMs": snap.timestamp_ms,
                "sequence": snap.sequence,
            }
            for snap in live_snaps
        ]

    @app.get("/api/live/{series_id}")
    async def get_live_snapshot(series_id: SeriesId) -> dict[str, Any]:
        snapshot = await state_store.get_snapshot(series_id)
        if snapshot is None:
            raise HTTPException(
                status_code=404,
                detail=f"No live snapshot currently available for series {series_id.value!r}",
            )
        return snapshot.model_dump(mode="json", by_alias=True)

    async def _handle_live_ws(
        websocket: WebSocket,
        series_id: SeriesId,
        mode: LiveStreamMode,
    ) -> None:
        await broadcaster.register_client(websocket, series_id, mode)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            broadcaster.unregister_client(websocket, series_id)
        except Exception:
            broadcaster.unregister_client(websocket, series_id)

    @app.websocket("/ws/live/{series_id}")
    async def ws_live(
        websocket: WebSocket,
        series_id: SeriesId,
        mode: Annotated[LiveStreamMode, Query()] = LiveStreamMode.DELTA,
    ) -> None:
        await _handle_live_ws(websocket, series_id, mode)

    @app.websocket("/live/{series_id}")
    async def ws_live_alias(
        websocket: WebSocket,
        series_id: SeriesId,
        mode: Annotated[LiveStreamMode, Query()] = LiveStreamMode.DELTA,
    ) -> None:
        await _handle_live_ws(websocket, series_id, mode)

    @app.get("/api/schedule")
    async def list_schedule(
        series_id: Annotated[SeriesId | None, Query(alias="seriesId")] = None,
        only_enabled: Annotated[bool, Query(alias="onlyEnabled")] = False,
    ) -> list[dict[str, Any]]:
        sessions = schedule_repo.list_sessions(series_id=series_id, only_enabled=only_enabled)
        return [sess.model_dump(mode="json", by_alias=True) for sess in sessions]

    @app.post("/api/schedule", status_code=201)
    async def upsert_schedule(session: ScheduledSession) -> dict[str, Any]:
        saved = schedule_repo.upsert_session(session)
        await scheduler.reconcile_once()
        return saved.model_dump(mode="json", by_alias=True)

    @app.delete("/api/schedule/{session_id}")
    async def delete_schedule(session_id: str) -> dict[str, Any]:
        deleted = schedule_repo.delete_session(session_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Session {session_id!r} not found")
        reconcile = await scheduler.reconcile_once()
        return {
            "deleted": session_id,
            "reconcile": reconcile.model_dump(mode="json", by_alias=True),
        }

    @app.post("/api/schedule/reconcile")
    async def reconcile_schedule() -> dict[str, Any]:
        result = await scheduler.reconcile_once()
        return result.model_dump(mode="json", by_alias=True)

    @app.get("/api/engine/metrics")
    async def engine_metrics() -> dict[str, Any]:
        return {
            "throttleMs": broadcaster.throttle_ms,
            "channels": broadcaster.metrics(),
            "workers": scheduler.worker_statuses(),
        }

    return app
