"""PostgreSQL ScheduleRepository compatible with Heroku Postgres, Supabase, and Neon."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from mstint.engine.scheduler import ScheduledSession, ScheduleRepository
from mstint.schema.enums import SeriesId, SessionType

_CREATE_RACE_SESSIONS_SQL = """
CREATE TABLE IF NOT EXISTS race_sessions (
    session_id          TEXT PRIMARY KEY,
    series_id           TEXT NOT NULL,
    event_id            TEXT NOT NULL,
    event_name          TEXT NOT NULL,
    session_name        TEXT NOT NULL,
    session_type        TEXT NOT NULL,
    starts_at           TIMESTAMPTZ NOT NULL,
    ends_at             TIMESTAMPTZ NOT NULL,
    pre_window_minutes  INTEGER NOT NULL DEFAULT 15 CHECK (pre_window_minutes >= 0),
    post_window_minutes INTEGER NOT NULL DEFAULT 30 CHECK (post_window_minutes >= 0),
    enabled             BOOLEAN NOT NULL DEFAULT TRUE,
    adapter_config      JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_session_time_order CHECK (ends_at > starts_at)
);
CREATE INDEX IF NOT EXISTS idx_race_sessions_active_window
    ON race_sessions (enabled, starts_at, ends_at);
CREATE INDEX IF NOT EXISTS idx_race_sessions_series_start
    ON race_sessions (series_id, starts_at);
"""


def normalize_postgres_url(url: str) -> str:
    """Normalize Heroku's legacy `postgres://` scheme to `postgresql://` for psycopg."""
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://") :]
    return url


class PostgresScheduleRepository(ScheduleRepository):
    """PostgreSQL persistence for race calendars and auto-scheduler windows."""

    def __init__(
        self,
        database_url: str,
        *,
        connect_fn: Callable[..., Any] | None = None,
        auto_migrate: bool = True,
    ) -> None:
        self.database_url = normalize_postgres_url(database_url)
        self._connect_fn = connect_fn or psycopg.connect
        self._conn = self._connect_fn(self.database_url, row_factory=dict_row)
        if auto_migrate:
            self._ensure_schema()

    def close(self) -> None:
        self._conn.close()

    def _ensure_schema(self) -> None:
        with self._conn.cursor() as cur:
            cur.execute(_CREATE_RACE_SESSIONS_SQL)
        self._conn.commit()

    @staticmethod
    def _row_to_model(row: dict[str, Any]) -> ScheduledSession:
        starts_at = row["starts_at"]
        ends_at = row["ends_at"]
        if isinstance(starts_at, str):
            starts_at = datetime.fromisoformat(starts_at)
        if isinstance(ends_at, str):
            ends_at = datetime.fromisoformat(ends_at)
        raw_cfg = row["adapter_config"]
        cfg = json.loads(raw_cfg) if isinstance(raw_cfg, str) else dict(raw_cfg or {})
        return ScheduledSession(
            session_id=str(row["session_id"]),
            series_id=SeriesId(row["series_id"]),
            event_id=str(row["event_id"]),
            event_name=str(row["event_name"]),
            session_name=str(row["session_name"]),
            session_type=SessionType(row["session_type"]),
            starts_at=starts_at,
            ends_at=ends_at,
            pre_window_minutes=int(row["pre_window_minutes"]),
            post_window_minutes=int(row["post_window_minutes"]),
            enabled=bool(row["enabled"]),
            adapter_config=cfg,
        )

    def upsert_session(self, session: ScheduledSession) -> ScheduledSession:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO race_sessions (
                    session_id, series_id, event_id, event_name, session_name,
                    session_type, starts_at, ends_at, pre_window_minutes,
                    post_window_minutes, enabled, adapter_config, updated_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, NOW()
                )
                ON CONFLICT(session_id) DO UPDATE SET
                    series_id = EXCLUDED.series_id,
                    event_id = EXCLUDED.event_id,
                    event_name = EXCLUDED.event_name,
                    session_name = EXCLUDED.session_name,
                    session_type = EXCLUDED.session_type,
                    starts_at = EXCLUDED.starts_at,
                    ends_at = EXCLUDED.ends_at,
                    pre_window_minutes = EXCLUDED.pre_window_minutes,
                    post_window_minutes = EXCLUDED.post_window_minutes,
                    enabled = EXCLUDED.enabled,
                    adapter_config = EXCLUDED.adapter_config,
                    updated_at = NOW()
                """,
                (
                    session.session_id,
                    session.series_id.value,
                    session.event_id,
                    session.event_name,
                    session.session_name,
                    session.session_type.value,
                    session.starts_at,
                    session.ends_at,
                    session.pre_window_minutes,
                    session.post_window_minutes,
                    session.enabled,
                    json.dumps(session.adapter_config),
                ),
            )
        self._conn.commit()
        return session

    def get_session(self, session_id: str) -> ScheduledSession | None:
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM race_sessions WHERE session_id = %s",
                (session_id,),
            )
            row = cur.fetchone()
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
            clauses.append("series_id = %s")
            params.append(series_id.value)
        if only_enabled:
            clauses.append("enabled = TRUE")

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._conn.cursor() as cur:
            cur.execute(
                f"SELECT * FROM race_sessions {where} ORDER BY starts_at ASC",
                params,
            )
            rows = cur.fetchall()
        return [self._row_to_model(row) for row in rows]

    def delete_session(self, session_id: str) -> bool:
        with self._conn.cursor() as cur:
            cur.execute(
                "DELETE FROM race_sessions WHERE session_id = %s",
                (session_id,),
            )
            removed = cur.rowcount > 0
        self._conn.commit()
        return removed
