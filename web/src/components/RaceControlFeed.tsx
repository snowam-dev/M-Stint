"use client";

import { Bell } from "lucide-react";
import type { FlagSeverity } from "@mstint/types";
import { useTimingStore } from "@/store/timing-store";

function severityBadgeClass(severity: FlagSeverity): string {
  switch (severity) {
    case "RED":
      return "border-red-500/40 bg-red-500/10 text-red-300";
    case "PENALTY":
      return "border-rose-500/40 bg-rose-500/10 text-rose-300";
    case "SAFETY":
      return "border-orange-500/40 bg-orange-500/10 text-orange-300";
    case "YELLOW":
    case "WARNING":
      return "border-amber-500/40 bg-amber-500/10 text-amber-300";
    case "INFO":
    default:
      return "border-[#262626] bg-[#141414] text-[#a3a3a3]";
  }
}

export function RaceControlFeed() {
  const raceControl = useTimingStore((s) => s.raceControl);
  const feedHealth = useTimingStore((s) => s.feedHealth);

  return (
    <aside aria-label="Race Control">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-xs font-medium text-[#888888]">Alerts &amp; Race Control</h2>
        {feedHealth && (
          <span className="font-mono text-[10px] text-[#666666] tabular-nums">
            {feedHealth.adapterName}
            {feedHealth.upstreamLatencyMs !== null
              ? ` · ${feedHealth.upstreamLatencyMs}ms`
              : ""}
          </span>
        )}
      </div>

      <div className="rounded-lg border border-[#1f1f1f] bg-[#0a0a0a] p-3.5">
        {raceControl.length === 0 ? (
          <div className="flex flex-col items-center py-5 text-center">
            <span className="mb-2.5 flex h-8 w-8 items-center justify-center rounded-full border border-[#262626] bg-[#141414] text-[#737373]">
              <Bell className="h-4 w-4" />
            </span>
            <p className="max-w-52 text-xs leading-relaxed text-[#737373]">
              No active steward or race control bulletins for this session.
            </p>
          </div>
        ) : (
          <ul className="space-y-2">
            {[...raceControl].reverse().map((msg) => (
              <li
                key={msg.id}
                className="rounded-md border border-[#1a1a1a] bg-black/70 p-2.5 text-xs"
              >
                <div className="mb-1 flex flex-wrap items-center gap-1.5">
                  <span
                    className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-medium ${severityBadgeClass(
                      msg.severity,
                    )}`}
                  >
                    {msg.category}
                  </span>
                  {msg.lap !== null && (
                    <span className="font-mono text-[10px] text-[#737373] tabular-nums">
                      L{msg.lap}
                    </span>
                  )}
                  {msg.entryNumbers.map((num) => (
                    <span
                      key={num}
                      className="rounded border border-[#262626] bg-[#141414] px-1.5 py-0.5 font-mono text-[10px] text-[#d4d4d4] tabular-nums"
                    >
                      #{num}
                    </span>
                  ))}
                </div>
                <p className="leading-relaxed text-[#d4d4d4]">{msg.message}</p>
              </li>
            ))}
          </ul>
        )}
      </div>
    </aside>
  );
}
