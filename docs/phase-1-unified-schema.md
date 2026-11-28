# Phase 1: Unified Motorsport Schema (`v1.0.0`)

## Design Goals

A single live timing model (`LiveTimingSnapshot`) must represent **F1, F2, F3, MotoGP, WEC, WRC, and NASCAR** without rewriting downstream state stores, WebSocket delta broadcasters, or UI components when adding new championships.

### Core Engineering Rules

1. **Integer Milliseconds Everywhere:** Every duration (`lastLapMs`, `bestLapMs`, `timeRemainingMs`, `elapsedMs`, `totalTimeMs`, `penaltyTimeMs`, `gapToLeader.timeMs`, `sectors[].timeMs`) is stored as a non-negative integer in milliseconds. Formatting (`1:32.451`) happens only at the presentation layer.
2. **Standardized Metric Units:** Speeds are stored in `kph` (adapters convert NASCAR `mph` via `mph_to_kph`), temperatures in Celsius (`airTempC`, `trackTempC`), and distances in meters (`lengthMeters`, `distanceMeters`).
3. **Snake Case in Python, Camel Case on the Wire:** Python models expose idiomatic `snake_case` attributes while serializing to `camelCase` JSON for WebSocket/Next.js consumption.
4. **Single Source of Truth:** `src/mstint/schema/models.py` and `enums.py` generate both `schemas/live_timing_snapshot.v1.schema.json` and `packages/types/src/timing.ts` via `mstint export-schema`.

## How All 7 Championships Map to One Schema

| Series | `timingFormat` | `competitorType` | `sectors` | Drivers / Crew | Series-Specific Highlights |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **F1** | `CIRCUIT_LAP` | `CAR` | `S1`, `S2`, `S3` | Single `PRIMARY` | DRS, battery %, X/Y telemetry |
| **F2** | `CIRCUIT_LAP` | `CAR` | `S1`, `S2`, `S3` | Single `PRIMARY` | `PRIME`/`OPTION` tyres, `mandatoryPitDone` |
| **F3** | `CIRCUIT_LAP` | `CAR` | `S1`, `S2`, `S3` | Single `PRIMARY` | Track limits warnings, VSC/SC |
| **MotoGP** | `CIRCUIT_LAP` | `MOTORCYCLE` | `T1`–`T4` | Single `PRIMARY` | Separate `frontCompound` / `rearCompound`, Long Lap penalties |
| **WEC** | `CIRCUIT_TIMED` | `CAR` | `S1`, `S2`, `S3` | Multi-driver `CREW_MEMBER` roster (`isActive` driver in car) | `totalLaps: null`, `HYPERCAR`/`LMGT3` `classPosition`, FCY/Slow Zone, Virtual Energy % |
| **WRC** | `RALLY_STAGE` | `RALLY_CREW` | `Split 1`..`Finish` | `PRIMARY` driver + `CODRIVER` | `stage` metadata (`distanceMeters`, `isPowerStage`), overall rally time + stage time |
| **NASCAR** | `CIRCUIT_STAGE` | `CAR` | Optional segments | Single `PRIMARY` | `stage` (`endLap`, `isOvertime`), `LAPS` down gaps, `lapsLed`, stage points |

## Invariants Enforced by `LiveTimingSnapshot`

- Competitor `id` and `entryNumber` are unique within a snapshot.
- `competitors` are ordered sequentially (`position == 1..N`).
- `classPosition` values within each `vehicleClass` are sequential (`1..K`) and never exceed overall `position`.
- At most one entry may carry `gapToLeader.type == "LEADER"`.
- Every entry has at least one active driver (`isActive == true`), matching `activeDriverName`.
- When present, `competitor.seriesExtra.series` must match the snapshot `seriesId`.
- Rally sessions (`RALLY_STAGE`) require `session.stage` metadata.
