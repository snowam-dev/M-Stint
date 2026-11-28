# Phase 6: Scaling to All Motorsports & Global Hub

Phase 6 completes plug-and-play adapters across all 7 target championships and adds the Global Motorsport Hub across both backend and frontend.

## Plug-and-Play Championship Coverage (`ADAPTER_REGISTRY`)

Every championship in `SeriesId` now implements `SeriesAdapter` (`connect`, `disconnect`, `normalize`):

| Series | Adapter Class | Protocol / Base | Key Domain Normalizations |
| :--- | :--- | :--- | :--- |
| **F1** | `F1Adapter` | SignalR (`SeriesAdapter`) | `.z` deflation, patch merge, DRS, telemetry X/Y |
| **F2** | `F2Adapter` | SignalR (`F1Adapter`) | `PRIME`/`OPTION` tyres, `mandatoryPitDone` |
| **F3** | `F3Adapter` | SignalR (`F1Adapter`) | Track limits warnings, VSC/SC |
| **WEC** | `WECAdapter` (`AlKamelAdapter`) | Al Kamel JSON (`PollingAdapter`) | Multi-class (`HYPERCAR`, `LMGT3`), 3-driver crews, FCY, Virtual Energy % |
| **MotoGP** | `MotoGPAdapter` | Dorna JSON (`PollingAdapter`) | `T1`–`T4` sectors, front/rear dual compounds, Long Lap penalties |
| **WRC** | `WRCAdapter` | Stage JSON (`PollingAdapter`) | Point-to-point `RALLY_STAGE`, Driver + Co-driver, cumulative splits |
| **NASCAR** | `NASCARAdapter` | Live JSON (`PollingAdapter`) | `mph -> kph`, `°F -> °C`, Stage 1/2/3 & Overtime, `LAPS` down |

## Global Motorsport Hub

- **Backend (`GET /api/hub` in `src/mstint/engine/app.py`):** Returns active `liveNow` sessions across all championships, `upcomingWeekend` sessions from `ScheduleRepository`, and `supportedSeries` metadata.
- **Frontend (`web/`):**
  - `LiveNowBanner`: One-click strip showing every active global session with current leader and track flag.
  - `UpcomingCalendar`: Weekend timetable automatically converted to the viewer's browser local timezone via `Intl.DateTimeFormat`, with countdowns and live-window badges.
  - Class filter tabs in `SyncControlBar` display live entry counts per class (`ALL (3)`, `HYPERCAR (2)`, `LMGT3 (1)`).
