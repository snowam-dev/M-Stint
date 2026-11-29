"use client";

import { useState } from "react";
import {
  Calendar,
  Clock,
  CloudRain,
  Flag,
  LayoutGrid,
  Menu,
  Radio,
  Server,
  Sun,
  Thermometer,
  Wind,
} from "lucide-react";
import { ConnectionBadge } from "@/components/ConnectionBadge";
import { formatClockMs, getTrackStatusStyle, SERIES_LIST } from "@/lib/format";
import { useTimingStore } from "@/store/timing-store";

export function HeaderBar() {
  const selectedSeries = useTimingStore((s) => s.selectedSeries);
  const activeView = useTimingStore((s) => s.activeView);
  const sourceMode = useTimingStore((s) => s.sourceMode);
  const backendUrl = useTimingStore((s) => s.backendUrl);
  const connectionState = useTimingStore((s) => s.connectionState);
  const demoAutoTick = useTimingStore((s) => s.demoAutoTick);
  const eventName = useTimingStore((s) => s.eventName);
  const venue = useTimingStore((s) => s.venue);
  const session = useTimingStore((s) => s.session);
  const weather = useTimingStore((s) => s.weather);

  const setSeries = useTimingStore((s) => s.setSeries);
  const setActiveView = useTimingStore((s) => s.setActiveView);
  const setSourceMode = useTimingStore((s) => s.setSourceMode);
  const setBackendUrl = useTimingStore((s) => s.setBackendUrl);
  const setMobileMenuOpen = useTimingStore((s) => s.setMobileMenuOpen);
  const [showApiConfig, setShowApiConfig] = useState(false);

  const trackStyle = session ? getTrackStatusStyle(session.status) : null;
  const activeSeriesMeta = SERIES_LIST.find((s) => s.id === selectedSeries);

  const renderProgressClock = () => {
    if (!session) {
      return null;
    }
    if (session.timingFormat === "RALLY_STAGE" && session.stage) {
      const distKm = session.stage.distanceMeters
        ? `${(session.stage.distanceMeters / 1000).toFixed(2)} km`
        : null;
      return (
        <span className="inline-flex items-center gap-1.5 rounded-md border border-[#1f1f1f] bg-[#0a0a0a] px-2 py-0.5 font-mono text-[11px] font-medium text-[#ededed] tabular-nums">
          <Flag className="h-3 w-3 text-orange-400" />
          SS{session.stage.number}
          {session.stage.totalStages ? `/${session.stage.totalStages}` : ""}
          {distKm ? ` · ${distKm}` : ""}
        </span>
      );
    }

    if (session.timingFormat === "CIRCUIT_TIMED") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-md border border-[#1f1f1f] bg-[#0a0a0a] px-2 py-0.5 font-mono text-[11px] font-medium text-[#ededed] tabular-nums">
          <Clock className="h-3 w-3 text-sky-400" />
          {session.timeRemainingMs !== null
            ? `${formatClockMs(session.timeRemainingMs)} REM`
            : formatClockMs(session.elapsedMs)}
          {session.currentLap !== null ? ` · L${session.currentLap}` : ""}
        </span>
      );
    }

    if (session.timingFormat === "CIRCUIT_STAGE" && session.stage) {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-md border border-[#1f1f1f] bg-[#0a0a0a] px-2 py-0.5 font-mono text-[11px] font-medium text-[#ededed] tabular-nums">
          <Flag className="h-3 w-3 text-amber-400" />
          {session.stage.isOvertime ? "OT" : `STG ${session.stage.number}`}
          {session.currentLap !== null
            ? ` · L${session.currentLap}${session.totalLaps ? `/${session.totalLaps}` : ""}`
            : ""}
        </span>
      );
    }

    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-[#1f1f1f] bg-[#0a0a0a] px-2 py-0.5 font-mono text-[11px] font-medium text-[#ededed] tabular-nums">
        <Clock className="h-3 w-3 text-[#737373]" />
        LAP {session.currentLap ?? "--"}
        {session.totalLaps ? `/${session.totalLaps}` : ""}
      </span>
    );
  };

  return (
    <header className="sticky top-0 z-30 border-b border-[#1f1f1f] bg-black/95 backdrop-blur-md">
      {/* Top 48px Vercel Chrome Bar */}
      <div className="flex min-h-12 flex-wrap items-center justify-between gap-2 px-3 py-2 sm:px-6">
        <div className="flex min-w-0 items-center gap-2.5">
          <button
            type="button"
            aria-label="Open navigation menu"
            onClick={() => setMobileMenuOpen(true)}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-[#1f1f1f] bg-[#0a0a0a] text-[#ededed] hover:border-[#333333] lg:hidden"
          >
            <Menu className="h-4 w-4" />
          </button>

          <div className="flex min-w-0 items-center gap-2 text-sm">
            <span className="font-semibold text-[#ededed]">
              {activeView === "overview"
                ? "Overview"
                : activeView === "hub"
                  ? "Weekend Hub"
                  : activeSeriesMeta?.shortName ?? selectedSeries.toUpperCase()}
            </span>
            {activeView === "timing" && (
              <>
                <span className="text-[#404040]">/</span>
                <span className="truncate font-medium text-[#d4d4d4]">
                  {eventName}
                </span>
                {session && (
                  <span className="hidden text-xs text-[#737373] sm:inline">
                    — {session.name}
                  </span>
                )}
              </>
            )}
          </div>
        </div>

        {/* Right utility actions */}
        <div className="flex flex-wrap items-center gap-1.5">
          {/* Primary views */}
          <div className="inline-flex rounded-md border border-[#1f1f1f] bg-[#0a0a0a] p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setActiveView("overview")}
              className={`inline-flex items-center gap-1 rounded px-2 py-1 font-medium transition ${
                activeView === "overview"
                  ? "bg-[#1c1c1c] text-white"
                  : "text-[#888888] hover:text-[#ededed]"
              }`}
            >
              <LayoutGrid className="h-3 w-3" />
              <span className="hidden sm:inline">Overview</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveView("timing")}
              className={`rounded px-2 py-1 font-medium transition ${
                activeView === "timing"
                  ? "bg-[#1c1c1c] text-white"
                  : "text-[#888888] hover:text-[#ededed]"
              }`}
            >
              Timing Tower
            </button>
            <button
              type="button"
              onClick={() => setActiveView("hub")}
              className={`inline-flex items-center gap-1 rounded px-2 py-1 font-medium transition ${
                activeView === "hub"
                  ? "bg-[#1c1c1c] text-white"
                  : "text-[#888888] hover:text-[#ededed]"
              }`}
            >
              <Calendar className="h-3 w-3" />
              Weekend Hub
            </button>
          </div>

          {/* Data source switch */}
          <div className="inline-flex rounded-md border border-[#1f1f1f] bg-[#0a0a0a] p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setSourceMode("demo")}
              className={`rounded px-2 py-1 font-medium transition ${
                sourceMode === "demo"
                  ? "bg-[#1c1c1c] text-white"
                  : "text-[#888888] hover:text-[#ededed]"
              }`}
            >
              Demo Fixtures
            </button>
            <button
              type="button"
              onClick={() => setSourceMode("ws")}
              className={`inline-flex items-center gap-1 rounded px-2 py-1 font-medium transition ${
                sourceMode === "ws"
                  ? "bg-emerald-500/15 text-emerald-300"
                  : "text-[#888888] hover:text-[#ededed]"
              }`}
            >
              <Radio className="h-3 w-3" />
              Live WS
            </button>
          </div>

          {sourceMode === "ws" && (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                aria-label="Toggle custom backend URL"
                aria-expanded={showApiConfig}
                onClick={() => setShowApiConfig((prev) => !prev)}
                className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs font-medium transition ${
                  showApiConfig
                    ? "border-[#404040] bg-[#161616] text-white"
                    : "border-[#1f1f1f] bg-[#0a0a0a] text-[#888888] hover:text-[#ededed]"
                }`}
              >
                <Server className="h-3 w-3" />
                <span className="hidden sm:inline">API</span>
              </button>
              {showApiConfig && (
                <input
                  type="url"
                  aria-label="Backend API URL"
                  value={backendUrl}
                  onChange={(e) => setBackendUrl(e.target.value)}
                  className="w-44 rounded-md border border-[#2e2e2e] bg-[#0a0a0a] px-2.5 py-1 text-xs text-[#ededed] outline-none focus:border-[#666666]"
                  placeholder="https://your-api.herokuapp.com"
                />
              )}
            </div>
          )}

          <ConnectionBadge state={connectionState} autoTick={demoAutoTick} />
        </div>
      </div>

      {/* Sub-bar: concise Championship tabs + Session Clock + Track Status + Weather */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#141414] bg-[#050505] px-3 py-1.5 sm:px-6">
        <nav
          aria-label="Championship selector"
          className="flex flex-wrap items-center gap-1"
        >
          {SERIES_LIST.map((series) => {
            const active = selectedSeries === series.id;
            return (
              <button
                key={series.id}
                type="button"
                onClick={() => {
                  setSeries(series.id);
                  setActiveView("timing");
                }}
                className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                  active
                    ? "border border-[#2e2e2e] bg-[#141414] text-white"
                    : "border border-transparent text-[#888888] hover:bg-[#0d0d0d] hover:text-[#ededed]"
                }`}
                style={
                  active
                    ? { boxShadow: `inset 0 -2px 0 0 ${series.accent}` }
                    : undefined
                }
              >
                {series.shortName}
              </button>
            );
          })}
        </nav>

        <div className="flex flex-wrap items-center gap-2">
          {venue && (
            <span className="hidden text-[11px] text-[#737373] xl:inline">
              {venue.name}, {venue.countryCode}
            </span>
          )}
          {trackStyle && (
            <span
              className={`rounded border px-2 py-0.5 font-mono text-[10px] font-semibold tracking-wider uppercase ${trackStyle.className}`}
            >
              {trackStyle.label}
            </span>
          )}
          {renderProgressClock()}
          {weather && (
            <div className="hidden items-center gap-2 rounded-md border border-[#1f1f1f] bg-[#0a0a0a] px-2 py-0.5 text-[11px] text-[#a3a3a3] tabular-nums md:inline-flex">
              <span className="inline-flex items-center gap-1">
                {weather.rainfall ? (
                  <CloudRain className="h-3 w-3 text-sky-400" />
                ) : (
                  <Sun className="h-3 w-3 text-amber-400" />
                )}
                {weather.condition ?? (weather.rainfall ? "WET" : "DRY")}
              </span>
              {weather.airTempC !== null && (
                <span className="inline-flex items-center gap-1">
                  <Thermometer className="h-3 w-3 text-[#666666]" />
                  {weather.airTempC.toFixed(1)}°C
                </span>
              )}
              {weather.trackTempC !== null && (
                <span className="text-[#737373]">
                  TRK {weather.trackTempC.toFixed(1)}°C
                </span>
              )}
              {weather.windSpeedKph !== null && (
                <span className="inline-flex items-center gap-1 text-[#737373]">
                  <Wind className="h-3 w-3" />
                  {weather.windSpeedKph.toFixed(0)} km/h
                </span>
              )}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
