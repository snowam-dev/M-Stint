"""FastAPI HTTP + WebSocket mock feed server for replaying recorded races locally."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from mstint.replay.models import (
    ReplayControlAction,
    ReplayControlRequest,
    ReplayStatus,
    ReplayStreamMode,
)
from mstint.replay.player import ReplayEngine, ReplayFrame
from mstint.replay.recorder import load_replay_records
from mstint.schema.enums import SeriesId


@dataclass
class _ClientSubscription:
    websocket: WebSocket
    mode: ReplayStreamMode
    has_base_snapshot: bool = False


class ReplayFeedHub:
    """Coordinates a ReplayEngine background loop with REST and WebSocket subscribers."""

    def __init__(self, engine: ReplayEngine) -> None:
        self.engine = engine
        self._clients: dict[WebSocket, _ClientSubscription] = {}
        self._task: asyncio.Task[None] | None = None
        self._restart_signal: asyncio.Event | None = None
        self._stopped = False

    def _get_restart_signal(self) -> asyncio.Event:
        if self._restart_signal is None:
            self._restart_signal = asyncio.Event()
        return self._restart_signal

    async def start(self) -> None:
        """Start the background playback and fan-out task."""
        if self._task is not None:
            return
        self._stopped = False
        self._task = asyncio.create_task(self._run_broadcast_loop(), name="mstint-replay-hub")

    async def stop(self) -> None:
        """Stop playback and close all connected WebSocket clients."""
        self._stopped = True
        self.engine.stop()
        if self._restart_signal is not None:
            self._restart_signal.set()
        if self._task is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

        for ws in list(self._clients):
            with contextlib.suppress(Exception):
                await ws.close()
        self._clients.clear()
        self.engine.set_connected_clients(0)

    def apply_control(self, req: ReplayControlRequest) -> ReplayStatus:
        """Apply live speed, pause/resume, loop, or seek controls to the running replay."""
        if req.speed is not None:
            self.engine.set_speed(req.speed)
        if req.loop is not None:
            self.engine.set_loop(req.loop)
        if req.seek_offset_ms is not None:
            self.engine.seek(req.seek_offset_ms)
            self._reset_client_bases()
        if req.action == ReplayControlAction.PAUSE:
            self.engine.pause()
        elif req.action == ReplayControlAction.RESUME:
            self.engine.resume()
        elif req.action == ReplayControlAction.RESTART:
            self.engine.restart()
            self.engine.resume()
            self._reset_client_bases()

        if self._restart_signal is not None:
            self._restart_signal.set()
        return self.engine.status()

    def _reset_client_bases(self) -> None:
        for sub in self._clients.values():
            sub.has_base_snapshot = False

    async def register_client(self, websocket: WebSocket, mode: ReplayStreamMode) -> None:
        """Accept a WebSocket subscriber and push current snapshot state if available."""
        await websocket.accept()
        sub = _ClientSubscription(websocket=websocket, mode=mode, has_base_snapshot=False)
        self._clients[websocket] = sub
        self.engine.set_connected_clients(len(self._clients))

        if mode in (ReplayStreamMode.SNAPSHOT, ReplayStreamMode.DELTA):
            current = self.engine.current_snapshot
            if current is not None:
                envelope = {
                    "type": "snapshot",
                    "offsetMs": self.engine.status().current_offset_ms,
                    "sequence": current.sequence,
                    "payload": current.model_dump(mode="json", by_alias=True),
                }
                await websocket.send_json(envelope)
                sub.has_base_snapshot = True

    def unregister_client(self, websocket: WebSocket) -> None:
        """Remove a disconnected WebSocket subscriber."""
        self._clients.pop(websocket, None)
        self.engine.set_connected_clients(len(self._clients))

    def _build_message(self, sub: _ClientSubscription, frame: ReplayFrame) -> dict[str, Any] | None:
        if sub.mode == ReplayStreamMode.RAW:
            return {
                "type": "raw",
                "offsetMs": frame.record.offset_ms,
                "kind": frame.record.kind.value,
                "source": frame.record.source,
                "payload": frame.record.payload,
            }

        if frame.snapshot is None:
            return None

        if sub.mode == ReplayStreamMode.DELTA and sub.has_base_snapshot and frame.delta is not None:
            return {
                "type": "delta",
                "offsetMs": frame.record.offset_ms,
                "sequence": frame.delta.sequence,
                "payload": frame.delta.model_dump(mode="json", by_alias=True),
            }

        sub.has_base_snapshot = True
        return {
            "type": "snapshot",
            "offsetMs": frame.record.offset_ms,
            "sequence": frame.snapshot.sequence,
            "payload": frame.snapshot.model_dump(mode="json", by_alias=True),
        }

    async def _broadcast_frame(self, frame: ReplayFrame) -> None:
        if not self._clients:
            return

        stale: list[WebSocket] = []
        for ws, sub in list(self._clients.items()):
            message = self._build_message(sub, frame)
            if message is None:
                continue
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)

        for ws in stale:
            self.unregister_client(ws)

    async def _run_broadcast_loop(self) -> None:
        signal = self._get_restart_signal()
        while not self._stopped:
            async for frame in self.engine.iter_frames():
                if self._stopped:
                    return
                await self._broadcast_frame(frame)

            if self._stopped:
                return

            # Replay finished without looping; wait until restart/seek or shutdown.
            signal.clear()
            if not self.engine.status().finished:
                continue
            await signal.wait()


def create_replay_app_from_engine(engine: ReplayEngine) -> FastAPI:
    """Create a FastAPI Mock Feed Server wired to an existing ReplayEngine."""
    hub = ReplayFeedHub(engine)
    target_series = engine.records[0].series_id

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await hub.start()
        try:
            yield
        finally:
            await hub.stop()

    app = FastAPI(
        title="M-Stint Mock Replay Feed Server",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.replay_hub = hub

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "replay": hub.engine.status().model_dump(mode="json", by_alias=True),
        }

    @app.get("/api/replay/status")
    async def get_replay_status() -> dict[str, Any]:
        return hub.engine.status().model_dump(mode="json", by_alias=True)

    @app.post("/api/replay/control")
    async def control_replay(body: ReplayControlRequest) -> dict[str, Any]:
        updated = hub.apply_control(body)
        return updated.model_dump(mode="json", by_alias=True)

    @app.get("/api/live/{series_id}")
    async def get_live_snapshot(series_id: SeriesId) -> dict[str, Any]:
        if series_id != target_series:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Replay server is loaded with {target_series.value!r}, "
                    f"not {series_id.value!r}"
                ),
            )
        snapshot = hub.engine.current_snapshot
        if snapshot is None:
            raise HTTPException(status_code=503, detail="No snapshot emitted yet")
        return snapshot.model_dump(mode="json", by_alias=True)

    @app.websocket("/ws/live/{series_id}")
    async def ws_live_feed(
        websocket: WebSocket,
        series_id: SeriesId,
        mode: Annotated[ReplayStreamMode, Query()] = ReplayStreamMode.SNAPSHOT,
    ) -> None:
        if series_id != target_series:
            await websocket.close(code=4004, reason=f"Series {series_id.value} not loaded")
            return

        await hub.register_client(websocket, mode)
        try:
            while True:
                # Keep socket open and ignore/ack client keepalive pings.
                await websocket.receive_text()
        except WebSocketDisconnect:
            hub.unregister_client(websocket)
        except Exception:
            hub.unregister_client(websocket)

    return app


def create_replay_app(
    replay_path: Path | str,
    *,
    speed: float = 1.0,
    loop: bool = False,
    paused: bool = False,
    max_sleep_sec: float | None = None,
) -> FastAPI:
    """Load a JSONL replay recording and construct the FastAPI Mock Feed Server."""
    records = load_replay_records(replay_path, validate_snapshots=True)
    engine = ReplayEngine(
        records,
        speed=speed,
        loop=loop,
        paused=paused,
        max_sleep_sec=max_sleep_sec,
    )
    return create_replay_app_from_engine(engine)
