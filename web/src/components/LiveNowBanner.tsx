"use client";

import { Radio } from "lucide-react";
import type { SeriesId } from "@mstint/types";
import { DEMO_SNAPSHOTS } from "@/lib/fixtures";
import { formatClockMs, getTrackStatusStyle, SERIES_LIST } from "@/lib/format";
import type { HubLiveSession } from "@/lib/hub";
import { useTimingStore } from "@/store/timing-store";

interface LiveNowBannerProps {
  liveSessions?: HubLiveSession[];
}

function buildDemoLiveSessions(): HubLiveSession[] {
  const demoIds: SeriesId[] = ["f1", "wec", "motogp", "wrc", "nascar"];
  return demoIds.map((id) => {
    const snap = DEMO_SNAPSHOTS[id];
    return {
      seriesId: id,
      eventId: snap.eventId,
      eventName: snap.eventName,
      sessionId: snap.session.sessionId,
      sessionName: snap.session.name,
      status: snap.session.status,
      timingFormat: snap.session.timingFormat,
      currentLap: snap.session.currentLap,
      totalLaps: snap.session.totalLaps,
      timeRemainingMs: snap.session.timeRemainingMs,
      leaderName: snap.competitors[0]?.activeDriverName ?? null,
      leaderTeamColor: snap.competitors[0]?.teamColor ?? null,
      competitorCount: snap.competitors.length,
      timestampMs: snap.timestampMs,
    };
  });
}

export function LiveNowBanner({ liveSessions }: LiveNowBannerProps) {
  const selectedSeries = useTimingStore((s) => s.selectedSeries);
  const sourceMode = useTimingStore((s) => s.sourceMode);
  const setSeries = useTimingStore((s) => s.setSeries);
  const setActiveView = useTimingStore((s) => s.setActiveView);

  const items =
    liveSessions ?? (sourceMode === "demo" ? buildDemoLiveSessions() : []);

  if (items.length === 0) {
    return null;
  }

  return (
    <section
      aria-label="Live Now across global motorsport"
      className="border-b border-slate-800/80 bg-[#090d16]"
    >
      <div className="mx-auto flex max-w-7xl items-center gap-2.5 overflow-x-auto px-3 py-2 sm:px-6">
        <span className="inline-flex shrink-0 items-center gap-1.5 rounded bg-emerald-500/15 px-2 py-1 text-[10px] font-bold tracking-wider text-emerald-300 uppercase">
          <Radio className="h-3 w-3 animate-pulse" />
          Live Now
        </span>

        {items.map((item) => {
          const meta = SERIES_LIST.find((s) => s.id === item.seriesId);
          const statusStyle = getTrackStatusStyle(item.status);
          const active = selectedSeries === item.seriesId;
          const progressText =
            item.timingFormat === "CIRCUIT_TIMED"
              ? formatClockMs(item.timeRemainingMs)
              : item.currentLap !== null
                ? `L${item.currentLap}${item.totalLaps ? `/${item.totalLaps}` : ""}`
                : "STAGE";

          return (
            <button
              key={item.sessionId}
              type="button"
              onClick={() => {
                setSeries(item.seriesId);
                setActiveView("timing");
              }}
              className={`flex shrink-0 items-center gap-2 rounded-lg border px-2.5 py-1 text-left text-xs transition ${
                active
                  ? "border-slate-500 bg-slate-800/90 text-white"
                  : "border-slate-800 bg-slate-900/70 text-slate-300 hover:border-slate-700 hover:bg-slate-800/60"
              }`}
            >
              <span
                className="h-3.5 w-1 rounded-full"
                style={{ backgroundColor: meta?.accent ?? "#64748B" }}
              />
              <span className="font-bold text-white">
                {meta?.shortName ?? item.seriesId.toUpperCase()}
              </span>
              <span className="max-w-32 truncate text-[11px] text-slate-400">
                {item.eventName}
              </span>
              <span
                className={`rounded border px-1 py-0.2 text-[9px] font-bold ${statusStyle.className}`}
              >
                {statusStyle.label}
              </span>
              <span className="text-[11px] font-semibold text-slate-300 tabular-nums">
                {progressText}
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
