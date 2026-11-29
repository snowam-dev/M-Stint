"use client";

import { useState } from "react";
import {
  Activity,
  Calendar,
  Flag,
  LayoutGrid,
  Radio,
  Search,
  Sliders,
  X,
} from "lucide-react";
import { ConnectionBadge } from "@/components/ConnectionBadge";
import { SERIES_LIST } from "@/lib/format";
import { useTimingStore } from "@/store/timing-store";

export function SidebarNav() {
  const selectedSeries = useTimingStore((s) => s.selectedSeries);
  const activeView = useTimingStore((s) => s.activeView);
  const sourceMode = useTimingStore((s) => s.sourceMode);
  const connectionState = useTimingStore((s) => s.connectionState);
  const demoAutoTick = useTimingStore((s) => s.demoAutoTick);
  const syncDelaySec = useTimingStore((s) => s.syncDelaySec);
  const hubData = useTimingStore((s) => s.hubData);
  const mobileMenuOpen = useTimingStore((s) => s.mobileMenuOpen);

  const setSeries = useTimingStore((s) => s.setSeries);
  const setActiveView = useTimingStore((s) => s.setActiveView);
  const setSourceMode = useTimingStore((s) => s.setSourceMode);
  const setMobileMenuOpen = useTimingStore((s) => s.setMobileMenuOpen);

  const [navFilter, setNavFilter] = useState("");
  const query = navFilter.trim().toLowerCase();

  const filteredSeries = SERIES_LIST.filter(
    (s) =>
      !query ||
      s.shortName.toLowerCase().includes(query) ||
      s.name.toLowerCase().includes(query),
  );

  const liveSet = new Set(hubData?.liveNow.map((item) => item.seriesId) ?? []);

  const navBody = (
    <div className="flex h-full w-[232px] flex-col bg-black text-[13px] text-[#888888]">
      {/* Brand header */}
      <div className="flex h-12 shrink-0 items-center justify-between border-b border-[#1f1f1f] px-3.5">
        <button
          type="button"
          onClick={() => setActiveView("overview")}
          className="flex items-center gap-2.5 text-left transition hover:opacity-90"
        >
          <span className="flex h-6 w-6 items-center justify-center rounded-md border border-[#2e2e2e] bg-[#0a0a0a]">
            <svg viewBox="0 0 24 24" className="h-3.5 w-3.5 fill-white" aria-hidden="true">
              <polygon points="12,3 22,20 2,20" />
            </svg>
          </span>
          <span className="font-semibold tracking-tight text-[#ededed]">
            m-stint
          </span>
        </button>

        <button
          type="button"
          aria-label="Close navigation drawer"
          onClick={() => setMobileMenuOpen(false)}
          className="rounded-md p-1 text-[#737373] hover:bg-[#141414] hover:text-white lg:hidden"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Quick find inside sidebar */}
      <div className="p-2.5">
        <div className="flex h-8 items-center gap-2 rounded-md border border-[#1f1f1f] bg-[#0a0a0a] px-2.5 focus-within:border-[#383838]">
          <Search className="h-3.5 w-3.5 shrink-0 text-[#666666]" />
          <input
            type="text"
            aria-label="Find championship"
            value={navFilter}
            onChange={(e) => setNavFilter(e.target.value)}
            placeholder="Find..."
            className="w-full bg-transparent text-xs text-[#ededed] placeholder-[#666666] outline-none"
          />
          <kbd className="rounded border border-[#262626] bg-[#141414] px-1 py-0.5 font-mono text-[10px] text-[#737373]">
            F
          </kbd>
        </div>
      </div>

      {/* Primary sections */}
      <div className="flex-1 space-y-5 overflow-y-auto px-2.5 pb-4">
        <div className="space-y-0.5">
          <button
            type="button"
            onClick={() => setActiveView("overview")}
            className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-left font-medium transition ${
              activeView === "overview"
                ? "bg-[#161616] text-white"
                : "text-[#888888] hover:bg-[#0d0d0d] hover:text-[#ededed]"
            }`}
          >
            <LayoutGrid className="h-4 w-4 shrink-0" />
            <span>Overview</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveView("timing")}
            className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-left font-medium transition ${
              activeView === "timing"
                ? "bg-[#161616] text-white"
                : "text-[#888888] hover:bg-[#0d0d0d] hover:text-[#ededed]"
            }`}
          >
            <Activity className="h-4 w-4 shrink-0" />
            <span>Live Timing</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveView("hub")}
            className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-left font-medium transition ${
              activeView === "hub"
                ? "bg-[#161616] text-white"
                : "text-[#888888] hover:bg-[#0d0d0d] hover:text-[#ededed]"
            }`}
          >
            <Calendar className="h-4 w-4 shrink-0" />
            <span>Schedule</span>
          </button>
        </div>

        {/* Championships */}
        <div>
          <div className="mb-1.5 px-2.5 text-[11px] font-medium text-[#666666]">
            Championships
          </div>
          <div className="space-y-0.5">
            {filteredSeries.map((series) => {
              const active = selectedSeries === series.id && activeView === "timing";
              const isLive = sourceMode === "demo" || liveSet.has(series.id);
              return (
                <button
                  key={series.id}
                  type="button"
                  aria-label={`Open ${series.name} feed`}
                  onClick={() => {
                    setSeries(series.id);
                    setActiveView("timing");
                  }}
                  className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left transition ${
                    active
                      ? "bg-[#161616] font-medium text-white"
                      : "text-[#888888] hover:bg-[#0d0d0d] hover:text-[#ededed]"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Flag
                      className="h-3.5 w-3.5 shrink-0"
                      style={{ color: active ? series.accent : "#666666" }}
                    />
                    <span>{series.name}</span>
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        isLive ? "bg-emerald-400" : "bg-[#333333]"
                      }`}
                    />
                    <span className="font-mono text-[10px] text-[#666666]">
                      {series.shortName}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Stream Telemetry Meta */}
        <div>
          <div className="mb-1.5 px-2.5 text-[11px] font-medium text-[#666666]">
            Telemetry
          </div>
          <div className="space-y-1 px-2.5 text-xs">
            <div className="flex items-center justify-between py-1">
              <span className="inline-flex items-center gap-2 text-[#737373]">
                <Radio className="h-3.5 w-3.5" />
                Feed Mode
              </span>
              <button
                type="button"
                onClick={() => setSourceMode(sourceMode === "ws" ? "demo" : "ws")}
                className="rounded border border-[#262626] bg-[#0a0a0a] px-1.5 py-0.5 font-mono text-[10px] text-[#ededed] hover:border-[#404040]"
              >
                {sourceMode === "ws" ? "WS" : "DEMO"}
              </button>
            </div>
            <div className="flex items-center justify-between py-1">
              <span className="inline-flex items-center gap-2 text-[#737373]">
                <Sliders className="h-3.5 w-3.5" />
                TV Sync Delay
              </span>
              <span className="font-mono text-[11px] text-[#d4d4d4] tabular-nums">
                {syncDelaySec > 0 ? `-${syncDelaySec}s` : "0s"}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Bottom status footer */}
      <div className="flex items-center justify-between border-t border-[#1f1f1f] px-3 py-2.5">
        <div className="flex items-center gap-2">
          <span className="flex h-6 w-6 items-center justify-center rounded-full border border-[#2e2e2e] bg-[#141414] text-[10px] font-bold text-[#ededed]">
            MS
          </span>
          <div className="leading-tight">
            <div className="text-xs font-medium text-[#ededed]">Public Feed</div>
            <div className="text-[10px] text-[#666666]">7 Series Engine</div>
          </div>
        </div>
        <ConnectionBadge state={connectionState} autoTick={demoAutoTick} />
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop rail */}
      <aside
        aria-label="Primary navigation"
        className="hidden shrink-0 border-r border-[#1f1f1f] lg:block"
      >
        <div className="sticky top-0 h-screen">{navBody}</div>
      </aside>

      {/* Mobile slide-over drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/80 backdrop-blur-xs"
            onClick={() => setMobileMenuOpen(false)}
          />
          <div className="relative z-10 border-r border-[#1f1f1f] shadow-2xl">
            {navBody}
          </div>
        </div>
      )}
    </>
  );
}
