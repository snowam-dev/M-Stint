"use client";

import { AlertTriangle } from "lucide-react";
import type { FlagSeverity } from "@mstint/types";
import { useTimingStore } from "@/store/timing-store";

function severityBadgeClass(severity: FlagSeverity): string {
  switch (severity) {
    case "RED":
      return "border-red-500/40 bg-red-500/15 text-red-300";
    case "PENALTY":
      return "border-rose-500/40 bg-rose-500/15 text-rose-300";
    case "SAFETY":
      return "border-orange-500/40 bg-orange-500/15 text-orange-300";
    case "YELLOW":
    case "WARNING":
      return "border-amber-500/40 bg-amber-500/15 text-amber-300";
    case "INFO":
    default:
      return "border-slate-700 bg-slate-900 text-slate-300";
  }
}

export function RaceControlFeed() {
  const raceControl = useTimingStore((s) => s.raceControl);
  const feedHealth = useTimingStore((s) => s.feedHealth);

  return (
    <aside className="flex flex-col gap-3 rounded-xl border border-slate-800/90 bg-[#0c111d] p-3.5">
      <div className="flex items-center justify-between border-b border-slate-800/80 pb-2">
        <div className="flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-amber-400" />
          <h2 className="text-xs font-bold tracking-wider text-slate-200 uppercase">
            Race Control
          </h2>
        </div>
        {feedHealth && (
          <span className="text-[11px] text-slate-500 tabular-nums">
            {feedHealth.adapterName}
            {feedHealth.upstreamLatencyMs !== null
              ? ` · ${feedHealth.upstreamLatencyMs}ms`
              : ""}
          </span>
        )}
      </div>

      {raceControl.length === 0 ? (
        <p className="py-4 text-center text-xs text-slate-500">
          No active steward or race control bulletins.
        </p>
      ) : (
        <ul className="space-y-2">
          {[...raceControl].reverse().map((msg) => (
            <li
              key={msg.id}
              className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5 text-xs"
            >
              <div className="mb-1 flex flex-wrap items-center gap-1.5">
                <span
                  className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${severityBadgeClass(
                    msg.severity,
                  )}`}
                >
                  {msg.category}
                </span>
                {msg.lap !== null && (
                  <span className="text-[10px] font-semibold text-slate-400 tabular-nums">
                    LAP {msg.lap}
                  </span>
                )}
                {msg.entryNumbers.map((num) => (
                  <span
                    key={num}
                    className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-bold text-slate-200 tabular-nums"
                  >
                    #{num}
                  </span>
                ))}
              </div>
              <p className="leading-relaxed text-slate-200">{msg.message}</p>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}
