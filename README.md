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
- **Phase 2 — Race Replay Engine** *(Next)*
- **Phase 3 — Series Adapters & Normalizers**
- **Phase 4 — FastAPI + WebSocket Delta Engine**
- **Phase 5 — Next.js + Tailwind + Zustand Timing UI**
- **Phase 6 & 7 — Multi-Series Hub & Operations**

## Quickstart (Phase 1)

```powershell
# Create & activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install package and dev dependencies
pip install -e ".[dev]"

# Export JSON Schema + TypeScript types from the Python schema
mstint export-schema

# Validate all 7 sample series snapshots
mstint validate fixtures/snapshots

# Inspect any snapshot as a terminal timing tower
mstint inspect fixtures/snapshots/wec_lemans_race.json

# Run tests and linter
pytest
ruff check src tests
```

See [docs/phase-1-unified-schema.md](docs/phase-1-unified-schema.md) for the full Phase 1 schema design specification.
