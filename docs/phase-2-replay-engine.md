# Phase 2: Race Replay Engine

Phase 2 ensures every adapter, WebSocket broadcaster, and UI component can be built and verified offline at any time without waiting for live race weekends.

## JSONL Recording Format (`ReplayRecord`)

`SessionRecorder` writes newline-delimited JSON (`.jsonl`) records supporting both:
- `SNAPSHOT`: Validated `LiveTimingSnapshot` states (ready for WebSocket/UI replay).
- `RAW`: Raw upstream feed payloads captured prior to Phase 3 adapter parsing.

Each line includes `offsetMs`, `recordedAtMs`, `seriesId`, `sessionId`, `kind`, optional `source`, and `payload`.

## Variable-Speed Playback (`ReplayEngine`)

`ReplayEngine` replays recordings at configurable multipliers (`1x`, `5x`, `20x`, etc.) with:
- Interruptible async waits so runtime changes to `speed`, `pause()`, `resume()`, `seek(offset_ms)`, and `stop()` take effect immediately.
- Optional `loop` playback and `max_sleep_sec` cap for skipping long red-flag interruptions.
- Automatic `LiveTimingDelta` computation between consecutive monotonic snapshot sequences.

## Mock Feed Server (`create_replay_app`)

Starts a local FastAPI + WebSocket server:
- `GET /health`: Server health and current `ReplayStatus`.
- `GET /api/replay/status`: Playback cursor, speed, loop, pause state, and connected client count.
- `POST /api/replay/control`: Adjust `speed`, `action` (`pause` | `resume` | `restart`), `loop`, or `seekOffsetMs` live.
- `GET /api/live/{series_id}`: Current `LiveTimingSnapshot` for initial page loads.
- `WS /ws/live/{series_id}?mode=snapshot|delta|raw`: Real-time broadcast stream (immediately sends current snapshot on connect).

## CLI Usage

```powershell
# Generate synthetic multi-frame JSONL replays from Phase 1 fixtures
mstint replay generate-sample f1 -o fixtures/replays/f1_monaco_sample.jsonl --frames 10 --step-ms 1500
mstint replay generate-sample wec -o fixtures/replays/wec_lemans_sample.jsonl --frames 10 --step-ms 1500

# Inspect recording metadata
mstint replay info fixtures/replays/f1_monaco_sample.jsonl

# Run terminal timing tower at 5x speed
mstint replay run fixtures/replays/f1_monaco_sample.jsonl --speed 5

# Start local HTTP + WebSocket mock feed server at 5x speed in a loop
mstint replay serve fixtures/replays/f1_monaco_sample.jsonl --speed 5 --loop
```
