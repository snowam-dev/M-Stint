"use client";

import type { UiConnectionState } from "@/store/timing-store";

interface ConnectionBadgeProps {
  state: UiConnectionState;
  autoTick?: boolean;
}

export function ConnectionBadge({ state, autoTick = false }: ConnectionBadgeProps) {
  if (state === "LIVE") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-0.5 font-mono text-[11px] font-medium text-emerald-300">
        <span className="relative flex h-1.5 w-1.5">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
          <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-emerald-400" />
        </span>
        LIVE
      </span>
    );
  }

  if (state === "REPLAY") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-sky-500/35 bg-sky-500/10 px-2.5 py-0.5 font-mono text-[11px] font-medium text-sky-300">
        <span className="h-1.5 w-1.5 rounded-full bg-sky-400" />
        REPLAY
      </span>
    );
  }

  if (state === "STANDBY") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-[#2e2e2e] bg-[#141414] px-2.5 py-0.5 font-mono text-[11px] font-medium text-[#a3a3a3]">
        <span className="h-1.5 w-1.5 rounded-full bg-[#737373]" />
        STANDBY
      </span>
    );
  }

  if (state === "RECONNECTING") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/35 bg-amber-500/10 px-2.5 py-0.5 font-mono text-[11px] font-medium text-amber-300">
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-amber-400" />
        RECONNECTING
      </span>
    );
  }

  if (state === "DEMO") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-[#262626] bg-[#0a0a0a] px-2.5 py-0.5 font-mono text-[11px] font-medium text-[#d4d4d4]">
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            autoTick ? "animate-pulse bg-emerald-400" : "bg-sky-400"
          }`}
        />
        {autoTick ? "DEMO SIM" : "DEMO"}
      </span>
    );
  }

  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-red-500/35 bg-red-500/10 px-2.5 py-0.5 font-mono text-[11px] font-medium text-red-300">
      <span className="h-1.5 w-1.5 rounded-full bg-red-400" />
      OFFLINE
    </span>
  );
}
