"use client";

import { Activity } from "lucide-react";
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
      className="flex items-center gap-2 overflow-x-auto pb-0.5"
    >
      <span className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-[#1f1f1f] bg-[#0a0a0a] px-2.5 py-1.5 font-mono text-[10px] font-medium tracking-wider text-emerald-400 uppercase">
        <Activity className="h-3 w-3" />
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
            className={`flex shrink-0 items-center gap-2 rounded-md border px-2.5 py-1.5 text-left text-xs transition ${
              active
                ? "border-[#404040] bg-[#141414] text-white"
                : "border-[#1f1f1f] bg-[#0a0a0a] text-[#a3a3a3] hover:border-[#333333] hover:text-white"
            }`}
          >
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: meta?.accent ?? "#666666" }}
            />
            <span className="font-semibold text-[#ededed]">
              {meta?.shortName ?? item.seriesId.toUpperCase()}
            </span>
            <span className="max-w-28 truncate text-[11px] text-[#737373]">
              {item.eventName}
            </span>
            <span
              className={`rounded border px-1 py-0.2 font-mono text-[9px] font-medium ${statusStyle.className}`}
            >
              {statusStyle.label}
            </span>
            <span className="font-mono text-[11px] text-[#888888] tabular-nums">
              {progressText}
            </span>
          </button>
        );
      })}
    </section>
  );
}
