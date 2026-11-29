"use client";

import { useEffect, useRef } from "react";
import { Activity, LayoutGrid, List, Pause, Play, Search, SlidersHorizontal, X } from "lucide-react";
import { useTimingStore } from "@/store/timing-store";

export function SyncControlBar() {
  const classes = useTimingStore((s) => s.classes);
  const classCounts = useTimingStore((s) => s.classCounts);
  const totalCount = useTimingStore((s) => s.competitorOrder.length);
  const selectedClass = useTimingStore((s) => s.selectedClass);
  const activeView = useTimingStore((s) => s.activeView);
  const searchQuery = useTimingStore((s) => s.searchQuery);
  const syncDelaySec = useTimingStore((s) => s.syncDelaySec);
  const bufferedCount = useTimingStore((s) => s.bufferedCount);
  const animateRows = useTimingStore((s) => s.animateRows);
  const sourceMode = useTimingStore((s) => s.sourceMode);
  const demoAutoTick = useTimingStore((s) => s.demoAutoTick);

  const setSelectedClass = useTimingStore((s) => s.setSelectedClass);
  const setActiveView = useTimingStore((s) => s.setActiveView);
  const setSearchQuery = useTimingStore((s) => s.setSearchQuery);
  const setSyncDelaySec = useTimingStore((s) => s.setSyncDelaySec);
  const setAnimateRows = useTimingStore((s) => s.setAnimateRows);
  const setDemoAutoTick = useTimingStore((s) => s.setDemoAutoTick);

  const searchInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        e.key === "/" &&
        document.activeElement?.tagName !== "INPUT" &&
        document.activeElement?.tagName !== "TEXTAREA"
      ) {
        e.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <section aria-label="Timing controls" className="space-y-2.5">
      {/* Vercel-style Search Projects toolbar */}
      <div className="flex flex-col gap-2 lg:flex-row lg:items-center">
        <div className="flex h-9 flex-1 items-center gap-2 rounded-md border border-[#1f1f1f] bg-[#0a0a0a] px-3 transition focus-within:border-[#404040]">
          <Search className="h-4 w-4 shrink-0 text-[#666666]" />
          <input
            ref={searchInputRef}
            type="text"
            aria-label="Search drivers, teams, or series"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search drivers, car numbers, teams, or championships..."
            className="w-full bg-transparent text-xs text-[#ededed] placeholder-[#666666] outline-none"
          />
          {searchQuery ? (
            <button
              type="button"
              aria-label="Clear search"
              onClick={() => setSearchQuery("")}
              className="rounded p-0.5 text-[#737373] hover:bg-[#1a1a1a] hover:text-white"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          ) : (
            <kbd className="hidden rounded border border-[#262626] bg-[#141414] px-1.5 py-0.5 font-mono text-[10px] text-[#737373] sm:inline">
              /
            </kbd>
          )}
        </div>

        {/* Action pills matching Vercel toolbar height */}
        <div className="flex flex-wrap items-center gap-2">
          {/* Grid / Tower toggle */}
          <div className="inline-flex h-9 items-center rounded-md border border-[#1f1f1f] bg-[#0a0a0a] p-0.5">
            <button
              type="button"
              aria-label="Overview grid view"
              onClick={() => setActiveView("overview")}
              className={`inline-flex h-7 w-8 items-center justify-center rounded transition ${
                activeView === "overview"
                  ? "bg-[#1c1c1c] text-white"
                  : "text-[#737373] hover:text-[#ededed]"
              }`}
            >
              <LayoutGrid className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              aria-label="Timing list view"
              onClick={() => setActiveView("timing")}
              className={`inline-flex h-7 w-8 items-center justify-center rounded transition ${
                activeView === "timing"
                  ? "bg-[#1c1c1c] text-white"
                  : "text-[#737373] hover:text-[#ededed]"
              }`}
            >
              <List className="h-3.5 w-3.5" />
            </button>
          </div>

          {/* TV Spoiler-Free Sync Delay Slider */}
          <div className="flex h-9 items-center gap-2 rounded-md border border-[#1f1f1f] bg-[#0a0a0a] px-2.5">
            <SlidersHorizontal className="h-3.5 w-3.5 text-[#888888]" />
            <label
              htmlFor="tv-sync-delay"
              className="text-xs font-medium text-[#a3a3a3]"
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
              className="h-1 w-24 cursor-pointer accent-white sm:w-28"
            />
            <span className="w-8 text-right font-mono text-xs font-medium text-[#ededed] tabular-nums">
              {syncDelaySec}s
            </span>
            {syncDelaySec > 0 && (
              <>
                <button
                  type="button"
                  onClick={() => setSyncDelaySec(0)}
                  className="rounded border border-[#2e2e2e] bg-[#161616] px-1.5 py-0.5 font-mono text-[10px] text-white hover:bg-[#242424]"
                >
                  LIVE
                </button>
                <span className="font-mono text-[10px] text-amber-300 tabular-nums">
                  +{bufferedCount}
                </span>
              </>
            )}
          </div>

          <button
            type="button"
            onClick={() => setAnimateRows(!animateRows)}
            aria-pressed={animateRows}
            className={`inline-flex h-9 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium transition ${
              animateRows
                ? "border-[#2e2e2e] bg-[#141414] text-[#ededed]"
                : "border-[#1f1f1f] bg-[#0a0a0a] text-[#737373] hover:text-[#ededed]"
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
              className={`inline-flex h-9 items-center gap-1.5 rounded-md px-3 text-xs font-semibold transition ${
                demoAutoTick
                  ? "border border-[#333333] bg-[#161616] text-white hover:bg-[#1f1f1f]"
                  : "bg-[#ededed] text-black hover:bg-white"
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
      </div>

      {/* Multi-class filtering tabs (compact Vercel pill bar) */}
      {classes.length > 0 && activeView === "timing" && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-[11px] font-medium text-[#666666]">
            Class:
          </span>
          <button
            type="button"
            onClick={() => setSelectedClass("ALL")}
            className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
              selectedClass === "ALL"
                ? "bg-[#ededed] text-black"
                : "border border-[#1f1f1f] bg-[#0a0a0a] text-[#888888] hover:border-[#333333] hover:text-[#ededed]"
            }`}
          >
            ALL ({totalCount})
          </button>
          {classes.map((clsName) => (
            <button
              key={clsName}
              type="button"
              onClick={() => setSelectedClass(clsName)}
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                selectedClass === clsName
                  ? "border border-white bg-[#1a1a1a] text-white"
                  : "border border-[#1f1f1f] bg-[#0a0a0a] text-[#888888] hover:border-[#333333] hover:text-[#ededed]"
              }`}
            >
              {clsName} ({classCounts[clsName] ?? 0})
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
