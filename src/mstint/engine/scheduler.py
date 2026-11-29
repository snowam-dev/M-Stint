"""Race calendar persistence and session auto-scheduler (-15m start / +30m stop)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import sqlite3
from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import AwareDatetime, Field, model_validator

from mstint.adapters import create_adapter
from mstint.adapters.base import SeriesAdapter
from mstint.engine.broadcaster import LiveTimingBroadcaster
from mstint.ops.security import validate_adapter_config
from mstint.schema.enums import SeriesId, SessionType
from mstint.schema.models import SchemaModel


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ScheduledSession(SchemaModel):
    """Motorsport session entry governing automatic adapter ON/OFF scheduling."""

    session_id: str = Field(min_length=1)
    series_id: SeriesId
    event_id: str = Field(min_length=1)
    event_name: str = Field(min_length=1)
    session_name: str = Field(min_length=1)
    session_type: SessionType
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    pre_window_minutes: int = Field(default=15, ge=0, le=180)
    post_window_minutes: int = Field(default=30, ge=0, le=240)
    enabled: bool = True
    adapter_config: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_window(self) -> ScheduledSession:
        self.starts_at = self.starts_at.astimezone(UTC)
        self.ends_at = self.ends_at.astimezone(UTC)
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be strictly after starts_at")
        validate_adapter_config(self.adapter_config)
        return self

    def activation_window(self) -> tuple[datetime, datetime]:
        """Return `(turn_on_at, turn_off_at)` UTC boundaries."""
        return (
            self.starts_at - timedelta(minutes=self.pre_window_minutes),
            self.ends_at + timedelta(minutes=self.post_window_minutes),
        )

    def is_active_at(self, now: datetime) -> bool:
        """Return True when the adapter should be running at `now`."""
        if not self.enabled:
            return False
        utc_now = now.astimezone(UTC)
        start_win, end_win = self.activation_window()
        return start_win <= utc_now <= end_win


class ScheduleReconcileResult(SchemaModel):
    """Summary of a single scheduler reconciliation tick."""

    evaluated_at: AwareDatetime
    started: list[str] = Field(default_factory=list)
    stopped: list[str] = Field(default_factory=list)
    active: list[str] = Field(default_factory=list)


class ScheduleRepository(ABC):
    """Persistence contract for race session calendars (SQLite locally, PostgreSQL in prod)."""

    @abstractmethod
    def upsert_session(self, session: ScheduledSession) -> ScheduledSession:
        """Insert or update a scheduled motorsport session."""

    @abstractmethod
    def get_session(self, session_id: str) -> ScheduledSession | None:
        """Fetch a scheduled session by ID."""

    @abstractmethod
    def list_sessions(
        self,
        *,
        series_id: SeriesId | None = None,
        only_enabled: bool = False,
    ) -> list[ScheduledSession]:
        """Return scheduled sessions ordered chronologically by starts_at."""

    @abstractmethod
    def delete_session(self, session_id: str) -> bool:
        """Delete a scheduled session by ID, returning True if a row was removed."""


class SQLiteScheduleRepository(ScheduleRepository):
    """Zero-dependency SQLite schedule repository mirroring the PostgreSQL schema."""

    def __init__(self, db_path: Path | str = ":memory:") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._ensure_table()

    def close(self) -> None:
        self._conn.close()

    def _ensure_table(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS race_sessions (
                session_id TEXT PRIMARY KEY,
                series_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                event_name TEXT NOT NULL,
                session_name TEXT NOT NULL,
                session_type TEXT NOT NULL,
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                pre_window_minutes INTEGER NOT NULL DEFAULT 15,
                post_window_minutes INTEGER NOT NULL DEFAULT 30,
                enabled INTEGER NOT NULL DEFAULT 1,
                adapter_config TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        self._conn.commit()

    def _row_to_model(self, row: sqlite3.Row) -> ScheduledSession:
        return ScheduledSession(
            session_id=row["session_id"],
            series_id=SeriesId(row["series_id"]),
            event_id=row["event_id"],
            event_name=row["event_name"],
            session_name=row["session_name"],
            session_type=SessionType(row["session_type"]),
            starts_at=datetime.fromisoformat(row["starts_at"]),
            ends_at=datetime.fromisoformat(row["ends_at"]),
            pre_window_minutes=row["pre_window_minutes"],
            post_window_minutes=row["post_window_minutes"],
            enabled=bool(row["enabled"]),
            adapter_config=json.loads(row["adapter_config"]),
        )

    def upsert_session(self, session: ScheduledSession) -> ScheduledSession:
        self._conn.execute(
            """
            INSERT INTO race_sessions (
                session_id, series_id, event_id, event_name, session_name,
                session_type, starts_at, ends_at, pre_window_minutes,
                post_window_minutes, enabled, adapter_config
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                series_id = excluded.series_id,
                event_id = excluded.event_id,
                event_name = excluded.event_name,
                session_name = excluded.session_name,
                session_type = excluded.session_type,
                starts_at = excluded.starts_at,
                ends_at = excluded.ends_at,
                pre_window_minutes = excluded.pre_window_minutes,
                post_window_minutes = excluded.post_window_minutes,
                enabled = excluded.enabled,
                adapter_config = excluded.adapter_config
            """,
            (
                session.session_id,
                session.series_id.value,
                session.event_id,
                session.event_name,
                session.session_name,
                session.session_type.value,
                session.starts_at.isoformat(),
                session.ends_at.isoformat(),
                session.pre_window_minutes,
                session.post_window_minutes,
                1 if session.enabled else 0,
                json.dumps(session.adapter_config),
            ),
        )
        self._conn.commit()
        return session

    def get_session(self, session_id: str) -> ScheduledSession | None:
        row = self._conn.execute(
            "SELECT * FROM race_sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        return self._row_to_model(row) if row is not None else None

    def list_sessions(
        self,
        *,
        series_id: SeriesId | None = None,
        only_enabled: bool = False,
    ) -> list[ScheduledSession]:
        clauses: list[str] = []
        params: list[Any] = []
        if series_id is not None:
            clauses.append("series_id = ?")
            params.append(series_id.value)
        if only_enabled:
            clauses.append("enabled = 1")

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._conn.execute(
            f"SELECT * FROM race_sessions {where} ORDER BY starts_at ASC",
            params,
        ).fetchall()
        return [self._row_to_model(row) for row in rows]

    def delete_session(self, session_id: str) -> bool:
        cursor = self._conn.execute(
            "DELETE FROM race_sessions WHERE session_id = ?",
            (session_id,),
        )
        self._conn.commit()
        return cursor.rowcount > 0


AdapterFactory = Callable[[ScheduledSession], SeriesAdapter]


class AdapterWorker:
    """Runs an active SeriesAdapter task and forwards snapshots to LiveTimingBroadcaster."""

    def __init__(
        self,
        session: ScheduledSession,
        adapter: SeriesAdapter,
        broadcaster: LiveTimingBroadcaster,
    ) -> None:
        self.session = session
        self.adapter = adapter
        self.broadcaster = broadcaster
        self.task: asyncio.Task[None] | None = None
        self.error: str | None = None

    def start(self) -> None:
        if self.task is not None:
            return
        self.task = asyncio.create_task(
            self._run(),
            name=f"mstint-worker-{self.session.session_id}",
        )

    async def _run(self) -> None:
        try:
            async for snapshot in self.adapter.stream_snapshots():
                await self.broadcaster.publish_snapshot(snapshot)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.error = str(exc)

    async def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.task
            self.task = None
        with contextlib.suppress(Exception):
            await self.adapter.disconnect()


class SessionScheduler:
    """Evaluates scheduled race windows and toggles adapter workers ON/OFF automatically."""

    def __init__(
        self,
        repository: ScheduleRepository,
        broadcaster: LiveTimingBroadcaster,
        *,
        adapter_factory: AdapterFactory | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.repository = repository
        self.broadcaster = broadcaster
        self._adapter_factory = adapter_factory or self._default_factory
        self._clock = clock
        self._workers: dict[str, AdapterWorker] = {}
        self._loop_task: asyncio.Task[None] | None = None
        self._stop_requested = False

    @staticmethod
    def _default_factory(session: ScheduledSession) -> SeriesAdapter:
        return create_adapter(session.series_id, **session.adapter_config)

    @property
    def active_session_ids(self) -> list[str]:
        return sorted(self._workers.keys())

    def worker_statuses(self) -> list[dict[str, Any]]:
        statuses: list[dict[str, Any]] = []
        for session_id in sorted(self._workers):
            worker = self._workers[session_id]
            health = worker.adapter.health.to_feed_health()
            statuses.append(
                {
                    "sessionId": session_id,
                    "seriesId": worker.session.series_id.value,
                    "adapterName": worker.adapter.adapter_name,
                    "health": health.model_dump(mode="json", by_alias=True),
                    "workerError": worker.error,
                }
            )
        return statuses

    async def reconcile_once(self, now: datetime | None = None) -> ScheduleReconcileResult:
        """Start adapters inside their [-15m, +30m] window and stop expired ones."""
        eval_time = (now or self._clock()).astimezone(UTC)
        sessions = self.repository.list_sessions(only_enabled=False)
        desired_by_id = {
            sess.session_id: sess
            for sess in sessions
            if sess.is_active_at(eval_time)
        }

        started: list[str] = []
        stopped: list[str] = []

        for active_id in list(self._workers):
            if active_id not in desired_by_id:
                worker = self._workers.pop(active_id)
                await worker.stop()
                stopped.append(active_id)

        for session_id, session in desired_by_id.items():
            if session_id not in self._workers:
                adapter = self._adapter_factory(session)
                worker = AdapterWorker(session, adapter, self.broadcaster)
                self._workers[session_id] = worker
                worker.start()
                started.append(session_id)

        return ScheduleReconcileResult(
            evaluated_at=eval_time,
            started=sorted(started),
            stopped=sorted(stopped),
            active=sorted(self._workers.keys()),
        )

    def start_loop(self, *, interval_sec: float = 30.0) -> None:
        if self._loop_task is not None:
            return
        self._stop_requested = False
        self._loop_task = asyncio.create_task(
            self._run_loop(interval_sec=interval_sec),
            name="mstint-session-scheduler",
        )

    async def _run_loop(self, *, interval_sec: float) -> None:
        while not self._stop_requested:
            await self.reconcile_once()
            await asyncio.sleep(interval_sec)

    async def stop_all(self) -> None:
        """Stop the periodic scheduler loop and shut down every active adapter worker."""
        self._stop_requested = True
        if self._loop_task is not None:
            self._loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loop_task
            self._loop_task = None

        for session_id in list(self._workers):
            worker = self._workers.pop(session_id)
            await worker.stop()
