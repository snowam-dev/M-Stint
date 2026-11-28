"use client";

import type { UiConnectionState } from "@/store/timing-store";

interface ConnectionBadgeProps {
  state: UiConnectionState;
  autoTick?: boolean;
}

export function ConnectionBadge({ state, autoTick = false }: ConnectionBadgeProps) {
  if (state === "LIVE") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-xs font-semibold tracking-wide text-emerald-300">
        <span className="relative flex h-2 w-2">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
          <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-400" />
        </span>
        LIVE
      </span>
    );
  }

  if (state === "REPLAY") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1 text-xs font-semibold tracking-wide text-cyan-300">
        <span className="h-2 w-2 rounded-full bg-cyan-400" />
        REPLAY
      </span>
    );
  }

  if (state === "RECONNECTING") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 text-xs font-semibold tracking-wide text-amber-300">
        <span className="h-2 w-2 animate-pulse rounded-full bg-amber-400" />
        RECONNECTING
      </span>
    );
  }

  if (state === "DEMO") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-600 bg-slate-800/80 px-2.5 py-1 text-xs font-semibold tracking-wide text-slate-200">
        <span
          className={`h-2 w-2 rounded-full ${
            autoTick ? "animate-pulse bg-emerald-400" : "bg-sky-400"
          }`}
        />
        {autoTick ? "DEMO SIM" : "DEMO"}
      </span>
    );
  }

  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-red-500/40 bg-red-500/15 px-2.5 py-1 text-xs font-semibold tracking-wide text-red-300">
      <span className="h-2 w-2 rounded-full bg-red-400" />
      OFFLINE
    </span>
  );
}
