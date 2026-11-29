"use client";

import { Activity, ArrowUpRight, Calendar, GitBranch, List } from "lucide-react";
import { DEMO_SNAPSHOTS } from "@/lib/fixtures";
import { formatClockMs, formatDurationMs, getTrackStatusStyle, SERIES_LIST } from "@/lib/format";
import { useTimingStore } from "@/store/timing-store";

export function OverviewGrid() {
  const selectedSeries = useTimingStore((s) => s.selectedSeries);
  const sourceMode = useTimingStore((s) => s.sourceMode);
  const hubData = useTimingStore((s) => s.hubData);
  const searchQuery = useTimingStore((s) => s.searchQuery);

  const setSeries = useTimingStore((s) => s.setSeries);
  const setActiveView = useTimingStore((s) => s.setActiveView);

  const query = searchQuery.trim().toLowerCase();
  const liveBySeries = new Map(
    (hubData?.liveNow ?? []).map((item) => [item.seriesId, item]),
  );

  const visibleSeries = SERIES_LIST.filter((series) => {
    if (!query) {
      return true;
    }
    const demo = DEMO_SNAPSHOTS[series.id];
    const live = liveBySeries.get(series.id);
    const haystack = [
      series.shortName,
      series.name,
      live?.eventName ?? demo.eventName,
      live?.leaderName ?? demo.competitors[0]?.activeDriverName ?? "",
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(query);
  });

  return (
    <section aria-label="Championships overview grid" className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-medium text-[#888888]">
          Championships ({visibleSeries.length})
        </h2>
        <span className="font-mono text-[11px] text-[#666666]">
          Click any feed card to inspect full telemetry tower
        </span>
      </div>

      {visibleSeries.length === 0 ? (
        <div className="rounded-lg border border-[#1f1f1f] bg-[#0a0a0a] px-4 py-12 text-center text-xs text-[#737373]">
          No championships match &ldquo;{searchQuery}&rdquo;.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {visibleSeries.map((series) => {
            const live = liveBySeries.get(series.id);
            const demo = sourceMode === "demo" ? DEMO_SNAPSHOTS[series.id] : null;
            const isSelected = selectedSeries === series.id;

            const eventTitle = live?.eventName ?? demo?.eventName ?? "Standby Window";
            const leaderName =
              live?.leaderName ??
              demo?.competitors[0]?.activeDriverName ??
              "Awaiting session start";
            const status = live?.status ?? demo?.session.status ?? "SCHEDULED";
            const statusStyle = getTrackStatusStyle(status);

            const timingFormat = live?.timingFormat ?? demo?.session.timingFormat;
            const currentLap = live?.currentLap ?? demo?.session.currentLap ?? null;
            const totalLaps = live?.totalLaps ?? demo?.session.totalLaps ?? null;
            const timeRemMs =
              live?.timeRemainingMs ?? demo?.session.timeRemainingMs ?? null;
            const count = live?.competitorCount ?? demo?.competitors.length ?? 0;
            const bestLap = demo?.session.overallBestLapMs;

            const progressText =
              timingFormat === "CIRCUIT_TIMED"
                ? formatClockMs(timeRemMs)
                : currentLap !== null
                  ? `Lap ${currentLap}${totalLaps ? `/${totalLaps}` : ""}`
                  : demo?.session.stage
                    ? `SS${demo.session.stage.number}`
                    : "Scheduled";

            const activeRingColor =
              live || demo ? "#3b82f6" : "#333333";

            return (
              <button
                key={series.id}
                type="button"
                aria-label={`Inspect ${series.name} dashboard card`}
                onClick={() => {
                  setSeries(series.id);
                  setActiveView("timing");
                }}
                className={`group flex flex-col justify-between rounded-lg border p-4 text-left transition ${
                  isSelected
                    ? "border-[#404040] bg-[#111111]"
                    : "border-[#1f1f1f] bg-[#0a0a0a] hover:border-[#363636] hover:bg-[#0e0e0e]"
                }`}
              >
                {/* Card top header matching Vercel Project card */}
                <div className="flex items-start justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-3">
                    <span
                      className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-[#262626] bg-black font-mono text-[11px] font-bold text-white"
                      style={{ boxShadow: `inset 0 0 0 1px ${series.accent}44` }}
                    >
                      {series.shortName.slice(0, 3)}
                    </span>
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="truncate text-sm font-semibold text-[#ededed] group-hover:text-white">
                          {series.name}
                        </span>
                        <ArrowUpRight className="h-3.5 w-3.5 text-[#525252] opacity-0 transition group-hover:opacity-100" />
                      </div>
                      <p className="truncate text-xs text-[#737373]">
                        {eventTitle}
                      </p>
                    </div>
                  </div>

                  {/* Right telemetry ring icon */}
                  <span
                    className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[#262626] bg-black"
                    title={statusStyle.label}
                  >
                    <Activity className="h-3.5 w-3.5" style={{ color: activeRingColor }} />
                  </span>
                </div>

                {/* Middle leader / session readout */}
                <div className="mt-4 flex items-center justify-between gap-2 rounded-md border border-[#161616] bg-black/60 px-2.5 py-1.5 text-xs">
                  <span className="truncate font-medium text-[#d4d4d4]">
                    {leaderName}
                  </span>
                  <span className="shrink-0 font-mono text-[11px] text-[#888888] tabular-nums">
                    {bestLap ? formatDurationMs(bestLap) : statusStyle.label}
                  </span>
                </div>

                {/* Footer metadata matching Vercel commit/date footer */}
                <div className="mt-3 flex items-center justify-between text-[11px] text-[#737373]">
                  <span className="inline-flex items-center gap-1.5 font-mono tabular-nums">
                    <GitBranch className="h-3 w-3 text-[#525252]" />
                    {progressText}
                    {count > 0 ? ` · ${count} cars` : ""}
                  </span>
                  <span
                    className={`rounded border px-1.5 py-0.2 font-mono text-[10px] font-medium ${statusStyle.className}`}
                  >
                    {statusStyle.label}
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Bottom full-width Vercel-style "Show More" action bar */}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <button
          type="button"
          onClick={() => setActiveView("timing")}
          className="inline-flex items-center justify-center gap-2 rounded-lg border border-[#1f1f1f] bg-[#0a0a0a] py-2.5 text-xs font-medium text-[#ededed] transition hover:border-[#363636] hover:bg-[#121212]"
        >
          <List className="h-3.5 w-3.5 text-[#888888]" />
          Open Active Timing Tower
        </button>
        <button
          type="button"
          onClick={() => setActiveView("hub")}
          className="inline-flex items-center justify-center gap-2 rounded-lg border border-[#1f1f1f] bg-[#0a0a0a] py-2.5 text-xs font-medium text-[#ededed] transition hover:border-[#363636] hover:bg-[#121212]"
        >
          <Calendar className="h-3.5 w-3.5 text-[#888888]" />
          Open Weekend Schedule
        </button>
      </div>
    </section>
  );
}
