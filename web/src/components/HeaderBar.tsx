"use client";

import { Calendar, CloudRain, Clock, Flag, Radio, Sun, Thermometer, Wind } from "lucide-react";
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

  const trackStyle = session ? getTrackStatusStyle(session.status) : null;

  const renderProgressClock = () => {
    if (!session) {
      return null;
    }
    if (session.timingFormat === "RALLY_STAGE" && session.stage) {
      const distKm = session.stage.distanceMeters
        ? `${(session.stage.distanceMeters / 1000).toFixed(2)} km`
        : null;
      return (
        <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-700/80 bg-slate-900 px-2.5 py-1 text-xs font-semibold text-slate-200 tabular-nums">
          <Flag className="h-3.5 w-3.5 text-orange-400" />
          SS{session.stage.number}
          {session.stage.totalStages ? `/${session.stage.totalStages}` : ""}
          {distKm ? ` · ${distKm}` : ""}
        </span>
      );
    }

    if (session.timingFormat === "CIRCUIT_TIMED") {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-700/80 bg-slate-900 px-2.5 py-1 text-xs font-semibold text-slate-200 tabular-nums">
          <Clock className="h-3.5 w-3.5 text-sky-400" />
          {session.timeRemainingMs !== null
            ? `${formatClockMs(session.timeRemainingMs)} REM`
            : formatClockMs(session.elapsedMs)}
          {session.currentLap !== null ? ` · LAP ${session.currentLap}` : ""}
        </span>
      );
    }

    if (session.timingFormat === "CIRCUIT_STAGE" && session.stage) {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-700/80 bg-slate-900 px-2.5 py-1 text-xs font-semibold text-slate-200 tabular-nums">
          <Flag className="h-3.5 w-3.5 text-yellow-400" />
          {session.stage.isOvertime ? "OT" : `STG ${session.stage.number}`}
          {session.currentLap !== null
            ? ` · LAP ${session.currentLap}${session.totalLaps ? `/${session.totalLaps}` : ""}`
            : ""}
        </span>
      );
    }

    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-700/80 bg-slate-900 px-2.5 py-1 text-xs font-semibold text-slate-200 tabular-nums">
        <Clock className="h-3.5 w-3.5 text-slate-400" />
        LAP {session.currentLap ?? "--"}
        {session.totalLaps ? `/${session.totalLaps}` : ""}
      </span>
    );
  };

  return (
    <header className="border-b border-slate-800/90 bg-[#0b101b]/95 backdrop-blur">
      <div className="mx-auto max-w-7xl px-3 py-3 sm:px-6">
        {/* Top brand + series switcher + source/connection controls */}
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-rose-600 to-amber-500 text-xs font-black tracking-tight text-white shadow">
                MS
              </div>
              <div>
                <h1 className="text-sm font-bold tracking-wider text-white uppercase">
                  M-Stint
                </h1>
                <p className="text-[10px] tracking-widest text-slate-400 uppercase">
                  Live Motorsport Timing
                </p>
              </div>
            </div>

            <nav
              aria-label="Championship selector"
              className="flex flex-wrap items-center gap-1 rounded-lg border border-slate-800 bg-slate-950/70 p-1"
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
                    className={`rounded-md px-2.5 py-1 text-xs font-semibold transition ${
                      active
                        ? "bg-slate-800 text-white shadow-sm ring-1 ring-slate-600"
                        : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
                    }`}
                    style={
                      active
                        ? { borderBottom: `2px solid ${series.accent}` }
                        : undefined
                    }
                  >
                    {series.shortName}
                  </button>
                );
              })}
            </nav>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950/80 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setActiveView("timing")}
                className={`rounded-md px-2.5 py-1 font-medium transition ${
                  activeView === "timing"
                    ? "bg-slate-800 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Timing Tower
              </button>
              <button
                type="button"
                onClick={() => setActiveView("hub")}
                className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium transition ${
                  activeView === "hub"
                    ? "bg-sky-500/20 text-sky-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Calendar className="h-3 w-3" />
                Weekend Hub
              </button>
            </div>

            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950/80 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setSourceMode("demo")}
                className={`rounded-md px-2.5 py-1 font-medium transition ${
                  sourceMode === "demo"
                    ? "bg-slate-800 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Demo Fixtures
              </button>
              <button
                type="button"
                onClick={() => setSourceMode("ws")}
                className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium transition ${
                  sourceMode === "ws"
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Radio className="h-3 w-3" />
                Live WS
              </button>
            </div>

            {sourceMode === "ws" && (
              <input
                type="url"
                aria-label="Backend API URL"
                value={backendUrl}
                onChange={(e) => setBackendUrl(e.target.value)}
                className="w-44 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-slate-200 outline-none focus:border-sky-500"
                placeholder="http://127.0.0.1:8000"
              />
            )}

            <ConnectionBadge state={connectionState} autoTick={demoAutoTick} />
          </div>
        </div>

        {/* Event metadata + session clock + weather */}
        <div className="mt-3 flex flex-col gap-2 border-t border-slate-800/80 pt-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-white">{eventName}</span>
            {session && (
              <span className="text-xs font-medium text-slate-400">
                — {session.name}
              </span>
            )}
            {venue && (
              <span className="hidden text-xs text-slate-500 md:inline">
                ({venue.name}, {venue.countryCode})
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {trackStyle && (
              <span
                className={`rounded-md border px-2.5 py-1 text-xs font-bold tracking-wider uppercase ${trackStyle.className}`}
              >
                {trackStyle.label}
              </span>
            )}

            {renderProgressClock()}

            {weather && (
              <div className="hidden items-center gap-2.5 rounded-md border border-slate-800 bg-slate-900/70 px-2.5 py-1 text-xs text-slate-300 tabular-nums md:inline-flex">
                <span className="inline-flex items-center gap-1">
                  {weather.rainfall ? (
                    <CloudRain className="h-3.5 w-3.5 text-sky-400" />
                  ) : (
                    <Sun className="h-3.5 w-3.5 text-amber-400" />
                  )}
                  {weather.condition ?? (weather.rainfall ? "WET" : "DRY")}
                </span>
                {weather.airTempC !== null && (
                  <span className="inline-flex items-center gap-1">
                    <Thermometer className="h-3.5 w-3.5 text-slate-400" />
                    Air {weather.airTempC.toFixed(1)}°C
                  </span>
                )}
                {weather.trackTempC !== null && (
                  <span>Track {weather.trackTempC.toFixed(1)}°C</span>
                )}
                {weather.windSpeedKph !== null && (
                  <span className="inline-flex items-center gap-1">
                    <Wind className="h-3.5 w-3.5 text-slate-400" />
                    {weather.windSpeedKph.toFixed(1)} km/h
                  </span>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
