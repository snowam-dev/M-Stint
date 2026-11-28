# Phase 5: High-Performance Live Timing UI

The frontend lives in `web/` and is built with **Next.js 15 (App Router)**, **React 19**, **Tailwind CSS v4**, **Zustand**, and **Framer Motion**, importing generated contract types directly from `packages/types/src/timing.ts`.

## Performance & UX Architecture

1. **Tabular Numbers (`tabular-nums`):** Applied to every position, gap, interval, lap time, sector/split, and speed trap cell so columns stay rock-steady during rapid updates.
2. **Universal Motorsport Color Coding:**
   - **Purple:** `OVERALL_BEST` (session fastest lap/sector/split)
   - **Green:** `PERSONAL_BEST`
   - **Yellow:** `SLOWER`
   - **Sky / Red / Amber:** `IN PIT`, `DNF`/`CRASHED`, Flags (`FCY`, `VSC`, `SC`, `CAUTION`, `RED`)
3. **Memoized Per-Row Isolation (`TimingRow` + `Zustand`):**
   - `TimingTower` subscribes only to `competitorOrder` via `useShallow`.
   - `applyTimingDelta` preserves object references for untouched competitors.
   - Each `TimingRow` is wrapped in `React.memo` and selects only `competitorsById[id]`, ensuring updating Car #1's sector does not re-render Cars #2–#N.
4. **Animated Overtakes (Toggleable):** `LayoutGroup` + `motion.div layout="position"` smoothly animates position swaps and can be toggled `ON` / `OFF` in `SyncControlBar`.
5. **Mobile-First Compact Mode + Tap-to-Expand Drawer:** Compact mobile grid (`Pos`, `Driver`, `Gap`, `Last`, `Tyre`) reveals `Interval`, `Best Lap`, `Sectors/Splits`, `Speed Trap`, WEC/WRC crew rosters, and series extras (`DRS`, `Virtual Energy %`, `Laps Led`, `Long Lap Penalties`) on tap.
6. **Spoiler-Free TV Sync Delay Slider (`0–90s`):** `SyncDelayBuffer` delays incoming WebSocket snapshot/delta frames locally so live timing stays aligned with delayed TV or streaming broadcasts.

## Running Locally

```powershell
# Terminal 1: Start Phase 2 mock replay or Phase 4 real-time engine on port 8000
.\.venv\Scripts\mstint.exe replay serve fixtures/replays/f1_monaco_sample.jsonl --speed 2 --loop

# Terminal 2: Start the Next.js live timing UI on port 3000
cd web
npm run dev
```
