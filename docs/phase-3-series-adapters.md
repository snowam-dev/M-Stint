# Phase 3: Series Adapters & Normalizers

Phase 3 connects upstream motorsport feeds to the Phase 1 Unified Motorsport Schema while maintaining strict resilience, unit standardization, and offline replay testability.

## Core Adapter Infrastructure

- **Base Contracts (`src/mstint/adapters/base.py`):**
  - `SeriesAdapter`: Uniform `connect()`, `disconnect()`, `normalize()`, `iter_raw_messages()`, and `stream_snapshots()` lifecycle with optional `SessionRecorder` raw capture.
  - `PollingAdapter`: Shared HTTP JSON polling loop with `ETag` / `If-Modified-Since` (`304 Not Modified`) caching and minimum poll interval rate limiting (`>= 2.0s` default).
- **Resilience (`src/mstint/adapters/resilience.py`):**
  - `BackoffPolicy`: Exponential backoff with bounded jitter on upstream drops.
  - `AdapterHealthTracker`: Tracks `CONNECTED`, `RECONNECTING`, `DEGRADED`, and `DISCONNECTED` state plus upstream latency diagnostics.
- **State Merging & Compression (`src/mstint/adapters/state.py`):**
  - `deep_merge_patch`: Recursive state merger handling SignalR sparse numeric-key dict patches targeting existing lists (such as `Sectors` or `Stints`).
  - `decompress_zlib_stream` / `encode_zlib_stream`: Raw deflate + base64 codec for `.z` compressed F1 topics (`TimingData.z`, `CarData.z`, `Position.z`).

## Implemented Championship Adapters

1. **Formula 1 (`F1Adapter` — `src/mstint/adapters/f1.py`):**
   - Negotiates SignalR 1.5 tokens and subscribes to live F1 topics.
   - Merges initial `R` snapshots, incremental `M` patches, and `.z` zlib-compressed updates into full race state.
   - Maps F1 track status codes (`1/2/4/5/6/7`), sector best flags, pit/tyre stints, wind speed (`m/s -> km/h`), telemetry channels, X/Y coordinates, and race control notices into `LiveTimingSnapshot`.
2. **NASCAR (`NASCARAdapter` — `src/mstint/adapters/nascar.py`):**
   - Polls NASCAR JSON feeds via `PollingAdapter` with conditional HTTP caching.
   - Converts imperial units (`mph -> kph`, `miles -> meters`, `°F -> °C`).
   - Normalizes Stage 1/2/3 progress, Overtime (`isOvertime`), `LAPS` down deltas, `lapsLed`, and `NASCARExtra` playoff/stage points.

## Offline Raw-to-Snapshot Pipeline

```powershell
# Normalize raw captured SignalR/JSON frames through the matching Phase 3 adapter
mstint replay normalize fixtures/replays/f1_signalr_raw_sample.jsonl -o out/f1_norm.jsonl
mstint replay normalize fixtures/replays/nascar_poll_raw_sample.jsonl -o out/nascar_norm.jsonl
```
