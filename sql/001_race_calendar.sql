-- PostgreSQL DDL for M-Stint Race Calendar & Session Auto-Scheduler (Phase 4)
-- Compatible with PostgreSQL 15+ (Supabase / Neon / self-hosted)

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
