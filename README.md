# M-Stint

Multi-series live motorsport timing platform supporting **Formula 1**, **Formula 2**, **Formula 3**, **MotoGP**, **FIA WEC**, **FIA WRC**, and **NASCAR Cup Series**.

## Architecture Overview

M-Stint follows a Hub-and-Spoke Pub/Sub architecture so upstream timing feeds are ingested once by backend adapters, normalized into one canonical schema, stored in memory/Redis, and fanned out over WebSockets:

```text
[F1 / F2 / F3 SignalR] ──► [Open-Wheel Adapter] ──┐
[MotoGP Feed]          ──► [MotoGP Adapter]     ──┤
[WEC Al Kamel]         ──► [Al Kamel Adapter]   ──┼──► [Normalizer] ──► [State Store] ──► [WebSocket Server]
[WRC Stage Timing]     ──► [WRC Adapter]        ──┤
[NASCAR JSON Poll]     ──► [NASCAR Adapter]     ──┘
```

## Roadmap Progress

- **Phase 1 — Unified Motorsport Schema** *(Complete)*
  - Strictly typed Pydantic v2 models (`mstint.schema`) with `camelCase` JSON wire format
  - Covers lap races (`CIRCUIT_LAP`), endurance timed races (`CIRCUIT_TIMED`), stage/overtime races (`CIRCUIT_STAGE`), and point-to-point rally stages (`RALLY_STAGE`)
  - Auto-exported JSON Schema (`schemas/live_timing_snapshot.v1.schema.json`) and TypeScript definitions (`packages/types/src/timing.ts`)
  - Validated reference snapshots for all 7 target series in `fixtures/snapshots/`
- **Phase 2 — Race Replay Engine** *(Complete)*
  - Append-safe JSONL `SessionRecorder` supporting both `SNAPSHOT` and `RAW` upstream recordings
  - Interruptible async `ReplayEngine` supporting `1x`, `5x`, `20x` speed, `pause`/`resume`, `seek`, and `loop`
  - FastAPI + WebSocket Mock Feed Server (`/api/live/{series_id}`, `/ws/live/{series_id}?mode=snapshot|delta|raw`, `/api/replay/control`)
  - Synthetic sample replay generator & CLI commands (`mstint replay info|generate-sample|run|serve`)
- **Phase 3 — Series Adapters & Normalizers** *(Complete)*
  - `SeriesAdapter` & `PollingAdapter` base infrastructure (`ETag` / `304` caching, rate-limit enforcement, raw recording hook)
  - Exponential-backoff reconnection (`BackoffPolicy`, `AdapterHealthTracker`) and SignalR `.z` decompression + recursive `deep_merge_patch`
  - **Formula 1 SignalR Adapter** (`F1Adapter`) and **NASCAR JSON Polling Adapter** (`NASCARAdapter`) with adapter registry
  - Offline raw-to-snapshot CLI normalization (`mstint replay normalize`) and raw `.jsonl` fixtures
- **Phase 4 — FastAPI + WebSocket Delta Engine** *(Complete)*
  - `TimingStateStore` abstraction (`InMemoryStateStore` + `RedisStateStore` Pub/Sub)
  - Throttled `LiveTimingBroadcaster` (`250`–`500`ms coalescing + `LiveTimingDelta` bandwidth reduction)
  - Calendar persistence (`SQLiteScheduleRepository` + PostgreSQL DDL in `sql/001_race_calendar.sql`) and `SessionScheduler` (`-15m` ON / `+30m` OFF)
  - FastAPI REST + WebSocket backend (`/api/live/{seriesId}`, `/ws/live/{seriesId}`, `/live/{seriesId}`, `/api/schedule`)
- **Phase 5 — Next.js + Tailwind + Zustand Timing UI** *(Complete)*
  - App Router UI in `web/` consuming auto-generated `@mstint/types` (`packages/types/src/timing.ts`)
  - `React.memo` row isolation with fine-grained Zustand selectors & toggleable Framer Motion overtake animations
  - Strict `tabular-nums`, universal Purple/Green/Yellow/Red color coding, multi-class tabs, and mobile tap-to-expand crew/telemetry drawers
  - **Spoiler-Free TV Sync Delay Slider** (`0–90s` local WebSocket buffer), `LIVE` / `REPLAY` / `RECONNECTING` / `DEMO` badge, and offline Demo mode across all 7 championships
- **Phase 6 — Scaling to All 7 Motorsports & Global Hub** *(Complete)*
  - All 7 target series registered in `ADAPTER_REGISTRY`: `F1Adapter`, `F2Adapter`, `F3Adapter`, `WECAdapter` (`AlKamelAdapter`), `MotoGPAdapter`, `WRCAdapter`, and `NASCARAdapter`
  - Unified Hub API (`GET /api/hub`) serving active `liveNow` sessions, `upcomingWeekend` calendar, and championship availability
  - Frontend **Live Now** banner, local-timezone **Upcoming This Weekend** calendar, and per-class entry counts
- **Phase 7 — Deployment, Monitoring & Operations** *(Complete)*
  - **Vercel Frontend (`web/vercel.json`)** with `NEXT_PUBLIC_API_URL` auto-connect, `25s` WS keepalive, and clean live/standby transitions
  - **Heroku Backend (`Procfile`, `requirements.txt`, `.python-version`, `app.json`, `mstint.deploy.asgi:create_app`)** defaulting to 7-series multi-replay streaming in `MSTINT_MODE=replay`, `MSTINT_MODE=engine` for live adapters, `MSTINT_ADMIN_TOKEN` auth, Heroku Postgres (`PostgresScheduleRepository`), and Heroku Redis (`RedisStateStore`)
  - **Monitoring & Alerts (`FeedWatchdog` + `WebhookAlertNotifier`)**: 30s feed stall & crash alerts to **Discord** or **Telegram** with cooldown & recovery notifications
  - Portable `Dockerfile` and `docker-compose.yml` for self-hosted deployments

## Quickstart

```powershell
# Create & activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install package and dev dependencies
pip install -e ".[dev]"

# Phase 1: Schema export, snapshot validation, and terminal tower inspect
mstint export-schema
mstint validate fixtures/snapshots
mstint inspect fixtures/snapshots/wec_lemans_race.json

# Phase 2: Race replay inspection, terminal playback, and mock WebSocket feed server
mstint replay info fixtures/replays/f1_monaco_sample.jsonl
mstint replay run fixtures/replays/f1_monaco_sample.jsonl --speed 5
mstint replay serve --all --speed 1.5 --loop
mstint replay serve fixtures/replays/f1_monaco_sample.jsonl --speed 5 --loop

# Phase 3: Offline raw-to-snapshot normalization via series adapters
mstint replay normalize fixtures/replays/f1_signalr_raw_sample.jsonl -o out/f1_norm.jsonl
mstint replay normalize fixtures/replays/nascar_poll_raw_sample.jsonl -o out/nascar_norm.jsonl

# Phase 4: Start the real-time timing engine with auto-scheduler
mstint engine serve --db data/mstint.db --throttle-ms 300

# Phase 5: Start the Next.js Live Timing UI (in web/)
cd web && npm run dev

# Run backend & frontend checks
pytest
ruff check src tests
cd web && npm test && npm run typecheck && npm run build
```

Docs:
- [docs/phase-1-unified-schema.md](docs/phase-1-unified-schema.md)
- [docs/phase-2-replay-engine.md](docs/phase-2-replay-engine.md)
- [docs/phase-3-series-adapters.md](docs/phase-3-series-adapters.md)
- [docs/phase-4-realtime-engine.md](docs/phase-4-realtime-engine.md)
- [docs/phase-5-timing-ui.md](docs/phase-5-timing-ui.md)
- [docs/phase-6-scaling-hub.md](docs/phase-6-scaling-hub.md)
- [docs/phase-7-deploy-ops.md](docs/phase-7-deploy-ops.md)
