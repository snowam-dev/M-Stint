# Phase 4: Real-Time Backend & WebSocket Engine

Phase 4 bridges live Phase 3 adapters and connected clients with a low-latency state cache, throttled WebSocket delta fan-out, and an automated race calendar scheduler.

## Architecture

```text
[Adapters] ──► [LiveTimingBroadcaster (300ms throttle)] ──► [TimingStateStore (RAM / Redis)]
                          │
                          ├──► REST: GET /api/live/{seriesId}
                          └──► WS:   WS  /ws/live/{seriesId}?mode=delta|snapshot
                                     (alias: /live/{seriesId})
```

### Key Components

1. **State Store (`src/mstint/engine/store.py`):**
   - `InMemoryStateStore`: Zero-dependency RAM cache with `asyncio.Queue` Pub/Sub.
   - `RedisStateStore`: Optional Redis cache (`mstint:snapshot:{seriesId}`) + Pub/Sub channel (`mstint:live:{seriesId}`) for multi-process scaling.

2. **Throttled Delta Broadcaster (`src/mstint/engine/broadcaster.py`):**
   - Persists every normalized snapshot immediately to `TimingStateStore` so `GET /api/live/{seriesId}` never serves stale state.
   - Coalesces rapid upstream bursts inside a configurable `throttle_ms` window (`250`–`500`ms; default `300`ms).
   - Broadcasts `LiveTimingDelta` patches (`mode=delta`) after sending the initial full `LiveTimingSnapshot` on connect, skipping no-op diffs cleanly.

3. **Session Auto-Scheduler (`src/mstint/engine/scheduler.py` & `sql/001_race_calendar.sql`):**
   - Stores scheduled sessions (`startsAt`, `endsAt`, `preWindowMinutes=15`, `postWindowMinutes=30`) in `SQLiteScheduleRepository` locally (with matching PostgreSQL schema in `sql/001_race_calendar.sql`).
   - Automatically starts each session's `SeriesAdapter` worker **15 minutes before** `startsAt` and stops it **30 minutes after** `endsAt`.

4. **FastAPI Engine Server (`src/mstint/engine/app.py`):**
   - `GET /health`, `GET /api/live`, `GET /api/live/{seriesId}`
   - `WS /ws/live/{seriesId}?mode=delta|snapshot` and `WS /live/{seriesId}`
   - `GET/POST /api/schedule`, `DELETE /api/schedule/{sessionId}`, `POST /api/schedule/reconcile`, `GET /api/engine/metrics`

## CLI Usage

```powershell
# Start the Phase 4 Real-Time Engine server
mstint engine serve --db data/mstint.db --throttle-ms 300 --host 127.0.0.1 --port 8000
```
