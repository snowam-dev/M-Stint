"use client";

import { Activity, Play, Pause, SlidersHorizontal } from "lucide-react";
import { useTimingStore } from "@/store/timing-store";

export function SyncControlBar() {
  const classes = useTimingStore((s) => s.classes);
  const classCounts = useTimingStore((s) => s.classCounts);
  const totalCount = useTimingStore((s) => s.competitorOrder.length);
  const selectedClass = useTimingStore((s) => s.selectedClass);
  const syncDelaySec = useTimingStore((s) => s.syncDelaySec);
  const bufferedCount = useTimingStore((s) => s.bufferedCount);
  const animateRows = useTimingStore((s) => s.animateRows);
  const sourceMode = useTimingStore((s) => s.sourceMode);
  const demoAutoTick = useTimingStore((s) => s.demoAutoTick);

  const setSelectedClass = useTimingStore((s) => s.setSelectedClass);
  const setSyncDelaySec = useTimingStore((s) => s.setSyncDelaySec);
  const setAnimateRows = useTimingStore((s) => s.setAnimateRows);
  const setDemoAutoTick = useTimingStore((s) => s.setDemoAutoTick);

  return (
    <section
      aria-label="Timing controls"
      className="flex flex-col gap-3 rounded-xl border border-slate-800/90 bg-[#0d1320] px-3.5 py-2.5 lg:flex-row lg:items-center lg:justify-between"
    >
      {/* Multi-class filtering tabs */}
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="mr-1 text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
          Class
        </span>
        <button
          type="button"
          onClick={() => setSelectedClass("ALL")}
          className={`rounded-md px-2.5 py-1 text-xs font-semibold transition ${
            selectedClass === "ALL"
              ? "bg-slate-100 text-slate-950"
              : "bg-slate-900 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
          }`}
        >
          ALL ({totalCount})
        </button>
        {classes.map((clsName) => (
          <button
            key={clsName}
            type="button"
            onClick={() => setSelectedClass(clsName)}
            className={`rounded-md px-2.5 py-1 text-xs font-semibold transition ${
              selectedClass === clsName
                ? "bg-sky-500/25 text-sky-200 ring-1 ring-sky-400/60"
                : "bg-slate-900 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
            }`}
          >
            {clsName} ({classCounts[clsName] ?? 0})
          </button>
        ))}
      </div>

      {/* TV Spoiler-Free Sync Delay Slider + Animation + Demo Ticker */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-2.5 rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-1.5">
          <SlidersHorizontal className="h-3.5 w-3.5 text-amber-400" />
          <label
            htmlFor="tv-sync-delay"
            className="text-xs font-medium text-slate-300"
          >
            TV Sync Delay
          </label>
          <input
            id="tv-sync-delay"
            type="range"
            min={0}
            max={90}
            step={1}
            value={syncDelaySec}
            onChange={(e) => setSyncDelaySec(Number(e.target.value))}
            className="h-1.5 w-28 cursor-pointer accent-amber-400 sm:w-36"
          />
          <span className="w-10 text-right text-xs font-bold text-amber-300 tabular-nums">
            {syncDelaySec}s
          </span>
          {syncDelaySec > 0 && (
            <>
              <button
                type="button"
                onClick={() => setSyncDelaySec(0)}
                className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-semibold text-slate-200 hover:bg-slate-700"
              >
                LIVE
              </button>
              <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-300 tabular-nums">
                Buf: {bufferedCount}
              </span>
            </>
          )}
        </div>

        <button
          type="button"
          onClick={() => setAnimateRows(!animateRows)}
          aria-pressed={animateRows}
          className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
            animateRows
              ? "border-sky-500/40 bg-sky-500/15 text-sky-200"
              : "border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200"
          }`}
        >
          <Activity className="h-3.5 w-3.5" />
          Animate {animateRows ? "ON" : "OFF"}
        </button>

        {sourceMode === "demo" && (
          <button
            type="button"
            onClick={() => setDemoAutoTick(!demoAutoTick)}
            aria-pressed={demoAutoTick}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
              demoAutoTick
                ? "border-emerald-500/50 bg-emerald-500/20 text-emerald-200"
                : "border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800"
            }`}
          >
            {demoAutoTick ? (
              <>
                <Pause className="h-3.5 w-3.5" />
                Pause Demo
              </>
            ) : (
              <>
                <Play className="h-3.5 w-3.5" />
                Simulate Live
              </>
            )}
          </button>
        )}
      </div>
    </section>
  );
}
