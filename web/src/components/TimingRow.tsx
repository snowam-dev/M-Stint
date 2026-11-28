"use client";

import React from "react";
import { ChevronDown, ChevronRight, Gauge, Users } from "lucide-react";
import { motion } from "framer-motion";
import type { CompetitorEntry } from "@mstint/types";
import {
  formatDurationMs,
  formatGap,
  formatTyreBadge,
  getCompetitorStatusBadge,
  getSegmentColorClass,
} from "@/lib/format";
import { useTimingStore } from "@/store/timing-store";

interface TimingRowProps {
  competitorId: string;
  selectedClass: string;
  animateRows: boolean;
  onRenderNotify?: (competitorId: string) => void;
}

function renderSeriesExtraDetails(comp: CompetitorEntry) {
  const extra = comp.seriesExtra;
  if (!extra) {
    return null;
  }

  switch (extra.series) {
    case "f1":
      return (
        <div className="flex flex-wrap gap-2 text-xs text-slate-300 tabular-nums">
          <span>
            DRS:{" "}
            <strong className={extra.drsEnabled ? "text-emerald-300" : "text-slate-400"}>
              {extra.drsEnabled ? "OPEN" : "CLOSED"}
            </strong>
          </span>
          {extra.batteryPct !== null && <span>ERS: {extra.batteryPct.toFixed(0)}%</span>}
          <span>Track Limits: {extra.trackLimitsWarnings}</span>
        </div>
      );
    case "f2":
      return (
        <div className="flex flex-wrap gap-2 text-xs text-slate-300 tabular-nums">
          <span>
            Mandatory Pit:{" "}
            <strong className={extra.mandatoryPitDone ? "text-emerald-300" : "text-amber-300"}>
              {extra.mandatoryPitDone ? "DONE" : "PENDING"}
            </strong>
          </span>
          <span>Track Limits: {extra.trackLimitsWarnings}</span>
        </div>
      );
    case "f3":
      return (
        <div className="text-xs text-slate-300 tabular-nums">
          Track Limits Warnings: {extra.trackLimitsWarnings}
        </div>
      );
    case "motogp":
      return (
        <div className="flex flex-wrap gap-3 text-xs text-slate-300 tabular-nums">
          <span>Long Lap Pending: {extra.longLapPenaltiesPending}</span>
          <span>Served: {extra.longLapPenaltiesServed}</span>
          {extra.engineMap && <span>Map: {extra.engineMap}</span>}
        </div>
      );
    case "wec":
      return (
        <div className="flex flex-wrap gap-3 text-xs text-slate-300 tabular-nums">
          {extra.virtualEnergyPct !== null && (
            <span>Virtual Energy: {extra.virtualEnergyPct.toFixed(1)}%</span>
          )}
          {extra.driverStintTimeMs !== null && (
            <span>Stint: {formatDurationMs(extra.driverStintTimeMs)}</span>
          )}
          {extra.categoryHomologation && <span>Spec: {extra.categoryHomologation}</span>}
        </div>
      );
    case "wrc":
      return (
        <div className="flex flex-wrap gap-3 text-xs text-slate-300 tabular-nums">
          {extra.rallyOverallTimeMs !== null && (
            <span>Overall: {formatDurationMs(extra.rallyOverallTimeMs)}</span>
          )}
          {extra.stagePosition !== null && <span>Stage Pos: P{extra.stagePosition}</span>}
          {extra.roadPosition !== null && <span>Road Order: #{extra.roadPosition}</span>}
          {extra.superRally && <span className="text-amber-300">SuperRally</span>}
        </div>
      );
    case "nascar":
      return (
        <div className="flex flex-wrap gap-3 text-xs text-slate-300 tabular-nums">
          <span>Laps Led: {extra.lapsLed}</span>
          <span>Times Led: {extra.timesLed}</span>
          <span>Stage Pts: S1={extra.stage1Points} · S2={extra.stage2Points}</span>
          {extra.freePassEligible && (
            <span className="text-sky-300">Free Pass Eligible</span>
          )}
        </div>
      );
  }
}

export const TimingRow = React.memo(function TimingRow({
  competitorId,
  selectedClass,
  animateRows,
  onRenderNotify,
}: TimingRowProps) {
  const comp = useTimingStore((s) => s.competitorsById[competitorId]);
  const isExpanded = useTimingStore((s) => Boolean(s.expandedIds[competitorId]));
  const toggleExpanded = useTimingStore((s) => s.toggleExpanded);

  onRenderNotify?.(competitorId);

  if (!comp) {
    return null;
  }
  if (selectedClass !== "ALL" && comp.vehicleClass !== selectedClass) {
    return null;
  }

  const displayPos =
    selectedClass === "ALL" ? comp.position : comp.classPosition;
  const statusBadge = getCompetitorStatusBadge(comp.status);
  const tyreBadge = formatTyreBadge(comp.tyres);
  const isRetired =
    comp.status === "DNF" ||
    comp.status === "DNS" ||
    comp.status === "DSQ" ||
    comp.status === "CRASHED";

  const rowBody = (
    <div
      className={`border-b border-slate-800/80 transition-colors ${
        isRetired ? "bg-slate-950/60 opacity-65" : "hover:bg-slate-800/35"
      }`}
    >
      <div
        role="button"
        tabIndex={0}
        onClick={() => toggleExpanded(comp.id)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            toggleExpanded(comp.id);
          }
        }}
        className="grid cursor-pointer grid-cols-[2.5rem_minmax(0,1fr)_4.75rem_5.25rem_3.75rem_1.5rem] items-center gap-2 px-3 py-2.5 md:grid-cols-[3rem_minmax(0,1.4fr)_5.25rem_5.25rem_5.75rem_5.75rem_minmax(11rem,1.2fr)_4.5rem_4.5rem_1.75rem]"
      >
        {/* Position */}
        <div className="flex flex-col items-center justify-center tabular-nums">
          <span className="text-sm font-extrabold text-white">{displayPos}</span>
          {selectedClass === "ALL" && comp.classPosition !== comp.position && (
            <span className="text-[10px] font-semibold text-sky-400">
              C{comp.classPosition}
            </span>
          )}
        </div>

        {/* Driver / Team / Car Number */}
        <div className="flex min-w-0 items-center gap-2.5">
          <span
            className="h-8 w-1 shrink-0 rounded-full"
            style={{ backgroundColor: comp.teamColor }}
          />
          <span className="inline-flex h-6 min-w-7 shrink-0 items-center justify-center rounded bg-slate-800 px-1.5 text-xs font-bold text-slate-200 tabular-nums">
            {comp.entryNumber}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1.5">
              <span className="truncate text-sm font-semibold text-white">
                {comp.activeDriverName}
              </span>
              {statusBadge && (
                <span
                  className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-bold ${statusBadge.className}`}
                >
                  {statusBadge.label}
                </span>
              )}
              {comp.penaltyTimeMs > 0 && (
                <span className="shrink-0 rounded border border-red-500/40 bg-red-500/15 px-1 py-0.5 text-[10px] font-semibold text-red-300 tabular-nums">
                  +{(comp.penaltyTimeMs / 1000).toFixed(0)}s
                </span>
              )}
            </div>
            <div className="flex items-center gap-1.5 truncate text-[11px] text-slate-400">
              <span className="truncate">{comp.teamName}</span>
              {comp.vehicleClass && (
                <span className="hidden rounded bg-slate-800/90 px-1 py-0.2 text-[10px] text-slate-300 sm:inline">
                  {comp.vehicleClass}
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Gap */}
        <div
          className={`text-right text-xs font-semibold tabular-nums ${
            comp.gapToLeader.type === "LEADER"
              ? "text-amber-300"
              : "text-slate-200"
          }`}
        >
          {formatGap(comp.gapToLeader)}
        </div>

        {/* Interval (Desktop) */}
        <div className="hidden text-right text-xs text-slate-400 tabular-nums md:block">
          {formatGap(comp.interval)}
        </div>

        {/* Last Lap */}
        <div className="text-right text-xs font-semibold text-slate-100 tabular-nums">
          {formatDurationMs(comp.lastLapMs)}
        </div>

        {/* Best Lap (Desktop) */}
        <div className="hidden text-right text-xs text-slate-300 tabular-nums md:block">
          {formatDurationMs(comp.bestLapMs)}
        </div>

        {/* Sectors / Splits (Desktop) */}
        <div className="hidden items-center justify-end gap-1 md:flex">
          {comp.sectors.length === 0 ? (
            <span className="text-xs text-slate-600">--</span>
          ) : (
            comp.sectors.map((seg) => (
              <span
                key={seg.index}
                title={`${seg.label}: ${formatDurationMs(seg.timeMs)}`}
                className={`min-w-12 rounded border px-1.5 py-0.5 text-center text-[11px] font-medium tabular-nums ${getSegmentColorClass(
                  seg.status,
                )}`}
              >
                {formatDurationMs(seg.timeMs)}
              </span>
            ))
          )}
        </div>

        {/* Speed Trap (Desktop) */}
        <div className="hidden text-right text-xs text-slate-400 tabular-nums md:block">
          {comp.speedTrapKph !== null ? `${comp.speedTrapKph.toFixed(1)}` : "--"}
        </div>

        {/* Tyre + Pit */}
        <div className="flex items-center justify-end gap-1.5 tabular-nums">
          <span
            className={`inline-flex items-center justify-center rounded border px-1.5 py-0.5 text-[10px] font-bold ${tyreBadge.colorClass}`}
            title={tyreBadge.ageText ? `Age: ${tyreBadge.ageText}` : undefined}
          >
            {tyreBadge.label}
          </span>
          <span className="hidden text-[11px] text-slate-400 sm:inline">
            {comp.pit.inPit ? "PIT" : `${comp.pit.stops}P`}
          </span>
        </div>

        {/* Expand chevron */}
        <div className="flex justify-end text-slate-500">
          {isExpanded ? (
            <ChevronDown className="h-4 w-4" />
          ) : (
            <ChevronRight className="h-4 w-4" />
          )}
        </div>
      </div>

      {/* Expandable drawer for mobile columns, multi-driver crews, and series extras */}
      {isExpanded && (
        <div className="space-y-2.5 border-t border-slate-800/60 bg-slate-950/70 px-4 py-3 text-xs">
          {/* Mobile-only hidden stats */}
          <div className="grid grid-cols-3 gap-2 md:hidden">
            <div className="rounded bg-slate-900/90 p-2">
              <div className="text-[10px] text-slate-400 uppercase">Interval</div>
              <div className="font-semibold text-slate-200 tabular-nums">
                {formatGap(comp.interval)}
              </div>
            </div>
            <div className="rounded bg-slate-900/90 p-2">
              <div className="text-[10px] text-slate-400 uppercase">Best Lap</div>
              <div className="font-semibold text-slate-200 tabular-nums">
                {formatDurationMs(comp.bestLapMs)}
              </div>
            </div>
            <div className="rounded bg-slate-900/90 p-2">
              <div className="text-[10px] text-slate-400 uppercase">Speed</div>
              <div className="font-semibold text-slate-200 tabular-nums">
                {comp.speedTrapKph !== null ? `${comp.speedTrapKph.toFixed(1)} kph` : "--"}
              </div>
            </div>
          </div>

          {comp.sectors.length > 0 && (
            <div className="flex flex-wrap gap-1.5 md:hidden">
              {comp.sectors.map((seg) => (
                <span
                  key={seg.index}
                  className={`rounded border px-2 py-0.5 text-[11px] font-medium tabular-nums ${getSegmentColorClass(
                    seg.status,
                  )}`}
                >
                  {seg.label}: {formatDurationMs(seg.timeMs)}
                </span>
              ))}
            </div>
          )}

          {/* Multi-driver / rally crew */}
          {comp.drivers.length > 1 && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1 text-slate-400">
                <Users className="h-3.5 w-3.5" />
                Crew:
              </span>
              {comp.drivers.map((drv) => (
                <span
                  key={drv.id}
                  className={`rounded-md border px-2 py-0.5 text-[11px] ${
                    drv.name === comp.activeDriverName
                      ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200"
                      : "border-slate-700 bg-slate-900 text-slate-300"
                  }`}
                >
                  {drv.name}
                  {drv.role === "CODRIVER" ? " (Co-Drv)" : ""}
                  {drv.rating ? ` · ${drv.rating}` : ""}
                </span>
              ))}
            </div>
          )}

          {/* Series-specific details & telemetry */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            {renderSeriesExtraDetails(comp)}
            {comp.telemetry && (
              <div className="inline-flex items-center gap-2 text-[11px] text-sky-300 tabular-nums">
                <Gauge className="h-3.5 w-3.5" />
                {comp.telemetry.speedKph !== null && (
                  <span>{comp.telemetry.speedKph.toFixed(0)} kph</span>
                )}
                {comp.telemetry.gear !== null && <span>G{comp.telemetry.gear}</span>}
                {comp.telemetry.rpm !== null && <span>{comp.telemetry.rpm} rpm</span>}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );

  if (animateRows) {
    return (
      <motion.div
        layout="position"
        transition={{ type: "spring", stiffness: 500, damping: 38 }}
      >
        {rowBody}
      </motion.div>
    );
  }

  return rowBody;
});
