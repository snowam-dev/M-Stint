"use client";

import { LayoutGroup } from "framer-motion";
import { Calendar, Play } from "lucide-react";
import { useShallow } from "zustand/react/shallow";
import { TimingRow } from "@/components/TimingRow";
import { SERIES_LIST } from "@/lib/format";
import { useTimingStore } from "@/store/timing-store";

interface TimingTowerProps {
  onRowRender?: (competitorId: string) => void;
}

export function TimingTower({ onRowRender }: TimingTowerProps) {
  const competitorOrder = useTimingStore(useShallow((s) => s.competitorOrder));
  const selectedClass = useTimingStore((s) => s.selectedClass);
  const animateRows = useTimingStore((s) => s.animateRows);
  const sourceMode = useTimingStore((s) => s.sourceMode);
  const wsStatusMessage = useTimingStore((s) => s.wsStatusMessage);
  const hubData = useTimingStore((s) => s.hubData);

  const setSeries = useTimingStore((s) => s.setSeries);
  const setSourceMode = useTimingStore((s) => s.setSourceMode);
  const setActiveView = useTimingStore((s) => s.setActiveView);

  const rows = competitorOrder.map((id) => (
    <TimingRow
      key={id}
      competitorId={id}
      selectedClass={selectedClass}
      animateRows={animateRows}
      onRenderNotify={onRowRender}
    />
  ));

  return (
    <div className="overflow-hidden rounded-lg border border-[#1f1f1f] bg-[#0a0a0a]">
      {/* Table column headers */}
      <div className="grid grid-cols-[2.5rem_minmax(0,1fr)_4.75rem_5.25rem_3.75rem_1.5rem] items-center gap-2 border-b border-[#1f1f1f] bg-[#050505] px-3.5 py-2.5 font-mono text-[10px] font-medium tracking-wider text-[#737373] uppercase md:grid-cols-[3rem_minmax(0,1.4fr)_5.25rem_5.25rem_5.75rem_5.75rem_minmax(11rem,1.2fr)_4.5rem_4.5rem_1.75rem]">
        <div className="text-center">Pos</div>
        <div>Driver / Team</div>
        <div className="text-right">Gap</div>
        <div className="hidden text-right md:block">Int</div>
        <div className="text-right">Last</div>
        <div className="hidden text-right md:block">Best</div>
        <div className="hidden text-right md:block">Sectors / Splits</div>
        <div className="hidden text-right md:block">KPH</div>
        <div className="text-right">Tyre</div>
        <div />
      </div>

      {/* Rows or clean standby empty state */}
      {competitorOrder.length === 0 ? (
        <div className="flex flex-col items-center gap-3.5 px-4 py-14 text-center">
          <p className="text-xs font-medium text-[#a3a3a3]">
            {wsStatusMessage ?? "Waiting for timing feed snapshot..."}
          </p>
          {sourceMode === "ws" && (
            <div className="flex flex-wrap items-center justify-center gap-2">
              {hubData?.liveNow.map((live) => {
                const meta = SERIES_LIST.find((s) => s.id === live.seriesId);
                return (
                  <button
                    key={live.sessionId}
                    type="button"
                    onClick={() => setSeries(live.seriesId)}
                    className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-300 transition hover:bg-emerald-500/20"
                  >
                    Watch {meta?.shortName ?? live.seriesId.toUpperCase()} Live
                  </button>
                );
              })}
              <button
                type="button"
                onClick={() => setActiveView("hub")}
                className="inline-flex items-center gap-1.5 rounded-md border border-[#262626] bg-black px-3 py-1.5 text-xs font-medium text-[#ededed] transition hover:border-[#404040]"
              >
                <Calendar className="h-3.5 w-3.5 text-[#888888]" />
                Weekend Hub
              </button>
              <button
                type="button"
                onClick={() => setSourceMode("demo")}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#ededed] px-3 py-1.5 text-xs font-semibold text-black transition hover:bg-white"
              >
                <Play className="h-3.5 w-3.5" />
                Preview Demo Simulation
              </button>
            </div>
          )}
        </div>
      ) : animateRows ? (
        <LayoutGroup>{rows}</LayoutGroup>
      ) : (
        rows
      )}

      {/* Legend footer */}
      <div className="flex flex-wrap items-center gap-4 border-t border-[#1f1f1f] bg-[#050505] px-3.5 py-2 text-[11px] text-[#737373]">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-xs bg-purple-400" />
          Overall Best
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-xs bg-emerald-400" />
          Personal Best
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-xs bg-amber-400" />
          Slower
        </span>
        <span className="ml-auto hidden font-mono text-[10px] text-[#525252] sm:inline">
          Click any row to inspect crew &amp; telemetry
        </span>
      </div>
    </div>
  );
}
