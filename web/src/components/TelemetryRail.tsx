"use client";

import { useState } from "react";
import { ChevronDown, ChevronUp, Clock, Gauge, Layers } from "lucide-react";
import { RaceControlFeed } from "@/components/RaceControlFeed";
import { formatClockMs, formatDurationMs } from "@/lib/format";
import { useTimingStore } from "@/store/timing-store";

function RingGauge({ pct, color = "#3b82f6" }: { pct: number; color?: string }) {
  const clamped = Math.max(4, Math.min(100, pct));
  const r = 6;
  const c = 2 * Math.PI * r;
  const offset = c - (clamped / 100) * c;

  return (
    <svg viewBox="0 0 16 16" className="h-4 w-4 shrink-0 -rotate-90" aria-hidden="true">
      <circle
        cx="8"
        cy="8"
        r={r}
        fill="none"
        stroke="#262626"
        strokeWidth="2"
      />
      <circle
        cx="8"
        cy="8"
        r={r}
        fill="none"
        stroke={color}
        strokeWidth="2"
        strokeDasharray={c}
        strokeDashoffset={offset}
        strokeLinecap="round"
      />
    </svg>
  );
}

export function TelemetryRail() {
  const session = useTimingStore((s) => s.session);
  const venue = useTimingStore((s) => s.venue);
  const weather = useTimingStore((s) => s.weather);
  const feedHealth = useTimingStore((s) => s.feedHealth);
  const classes = useTimingStore((s) => s.classes);
  const classCounts = useTimingStore((s) => s.classCounts);
  const competitorCount = useTimingStore((s) => s.competitorOrder.length);
  const syncDelaySec = useTimingStore((s) => s.syncDelaySec);
  const sourceMode = useTimingStore((s) => s.sourceMode);

  const setActiveView = useTimingStore((s) => s.setActiveView);
  const setSyncDelaySec = useTimingStore((s) => s.setSyncDelaySec);
  const [expandedMetrics, setExpandedMetrics] = useState(false);

  const progressPct = (() => {
    if (!session) {
      return 0;
    }
    if (session.currentLap !== null && session.totalLaps) {
      return Math.round((session.currentLap / session.totalLaps) * 100);
    }
    if (session.elapsedMs !== null && session.timeRemainingMs !== null) {
      const total = session.elapsedMs + session.timeRemainingMs;
      return total > 0 ? Math.round((session.elapsedMs / total) * 100) : 50;
    }
    return 65;
  })();

  const progressText = (() => {
    if (!session) {
      return "--";
    }
    if (session.timingFormat === "RALLY_STAGE" && session.stage) {
      return `SS${session.stage.number}${session.stage.totalStages ? ` / ${session.stage.totalStages}` : ""}`;
    }
    if (session.timingFormat === "CIRCUIT_TIMED") {
      return session.timeRemainingMs !== null
        ? formatClockMs(session.timeRemainingMs)
        : formatClockMs(session.elapsedMs);
    }
    return `${session.currentLap ?? "--"}${session.totalLaps ? ` / ${session.totalLaps}` : ""} Laps`;
  })();

  return (
    <div className="space-y-4">
      {/* Telemetry Usage-style card */}
      <section aria-label="Session telemetry summary">
        <div className="mb-2 text-xs font-medium text-[#888888]">
          Session Telemetry
        </div>
        <div className="rounded-lg border border-[#1f1f1f] bg-[#0a0a0a]">
          <div className="flex items-center justify-between border-b border-[#161616] px-3.5 py-2.5">
            <span className="inline-flex items-center gap-1.5 text-xs text-[#a3a3a3]">
              <Clock className="h-3.5 w-3.5 text-[#737373]" />
              {session ? session.type : sourceMode === "ws" ? "Live Feed" : "Demo"}
            </span>
            <button
              type="button"
              onClick={() =>
                syncDelaySec > 0 ? setSyncDelaySec(0) : setActiveView("overview")
              }
              className="rounded-md bg-[#ededed] px-2.5 py-1 text-[11px] font-semibold text-black transition hover:bg-white"
            >
              {syncDelaySec > 0 ? "Jump Live" : "Overview"}
            </button>
          </div>

          <div className="space-y-3 px-3.5 py-3 text-xs">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-2 text-[#a3a3a3]">
                <RingGauge pct={progressPct} color="#3b82f6" />
                Session Progress
              </span>
              <span className="font-mono text-[#ededed] tabular-nums">
                {progressText}
              </span>
            </div>

            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-2 text-[#a3a3a3]">
                <RingGauge
                  pct={session?.overallBestLapMs ? 88 : 12}
                  color="#a855f7"
                />
                Fastest Lap
              </span>
              <span className="font-mono text-[#ededed] tabular-nums">
                {formatDurationMs(session?.overallBestLapMs)}
              </span>
            </div>

            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-2 text-[#a3a3a3]">
                <RingGauge
                  pct={feedHealth ? 95 : 15}
                  color={
                    feedHealth?.status === "DISCONNECTED"
                      ? "#ef4444"
                      : feedHealth?.status === "DEGRADED" ||
                          feedHealth?.status === "RECONNECTING"
                        ? "#f59e0b"
                        : "#10b981"
                  }
                />
                Entries / Grid
              </span>
              <span className="font-mono text-[#ededed] tabular-nums">
                {competitorCount} cars
              </span>
            </div>

            {expandedMetrics && (
              <div className="space-y-2 border-t border-[#161616] pt-2.5 text-[11px] text-[#888888]">
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5">
                    <Gauge className="h-3 w-3" />
                    Circuit Length
                  </span>
                  <span className="font-mono text-[#d4d4d4] tabular-nums">
                    {venue?.lengthMeters
                      ? `${(venue.lengthMeters / 1000).toFixed(3)} km`
                      : "--"}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span>Track Temperature</span>
                  <span className="font-mono text-[#d4d4d4] tabular-nums">
                    {weather?.trackTempC !== null && weather?.trackTempC !== undefined
                      ? `${weather.trackTempC.toFixed(1)}°C`
                      : "--"}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span>Feed Adapter</span>
                  <span className="font-mono text-[#d4d4d4]">
                    {feedHealth?.adapterName ?? "local"}
                  </span>
                </div>
              </div>
            )}
          </div>

          <button
            type="button"
            aria-label="Toggle extended telemetry"
            onClick={() => setExpandedMetrics((v) => !v)}
            className="flex w-full items-center justify-center border-t border-[#161616] py-1.5 text-[#737373] transition hover:bg-[#111111] hover:text-[#ededed]"
          >
            {expandedMetrics ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </button>
        </div>
      </section>

      {/* Race Control Alerts card */}
      <RaceControlFeed />

      {/* Class Splits card matching Vercel Recent Previews */}
      <section aria-label="Grid classes summary">
        <div className="mb-2 text-xs font-medium text-[#888888]">
          Class Grid
        </div>
        <div className="rounded-lg border border-[#1f1f1f] bg-[#0a0a0a] p-3.5">
          {classes.length === 0 ? (
            <div className="flex flex-col items-center py-4 text-center">
              <Layers className="mb-2 h-4 w-4 text-[#525252]" />
              <p className="text-xs text-[#737373]">
                Class breakdown appears once a live timing frame loads.
              </p>
            </div>
          ) : (
            <div className="space-y-2 text-xs">
              {classes.map((cls) => (
                <div
                  key={cls}
                  className="flex items-center justify-between rounded-md border border-[#161616] bg-black/60 px-2.5 py-1.5"
                >
                  <span className="font-mono text-[11px] font-medium text-[#d4d4d4]">
                    {cls}
                  </span>
                  <span className="font-mono text-[11px] text-[#737373] tabular-nums">
                    {classCounts[cls] ?? 0} entries
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
