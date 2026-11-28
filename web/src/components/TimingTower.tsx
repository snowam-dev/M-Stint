"use client";

import { LayoutGroup } from "framer-motion";
import { useShallow } from "zustand/react/shallow";
import { TimingRow } from "@/components/TimingRow";
import { useTimingStore } from "@/store/timing-store";

interface TimingTowerProps {
  onRowRender?: (competitorId: string) => void;
}

export function TimingTower({ onRowRender }: TimingTowerProps) {
  const competitorOrder = useTimingStore(useShallow((s) => s.competitorOrder));
  const selectedClass = useTimingStore((s) => s.selectedClass);
  const animateRows = useTimingStore((s) => s.animateRows);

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
    <div className="overflow-hidden rounded-xl border border-slate-800/90 bg-[#0c111d] shadow-2xl">
      {/* Header row */}
      <div className="grid grid-cols-[2.5rem_minmax(0,1fr)_4.75rem_5.25rem_3.75rem_1.5rem] items-center gap-2 border-b border-slate-800 bg-slate-950/90 px-3 py-2 text-[11px] font-bold tracking-wider text-slate-400 uppercase md:grid-cols-[3rem_minmax(0,1.4fr)_5.25rem_5.25rem_5.75rem_5.75rem_minmax(11rem,1.2fr)_4.5rem_4.5rem_1.75rem]">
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

      {/* Rows */}
      {competitorOrder.length === 0 ? (
        <div className="px-4 py-10 text-center text-sm text-slate-500">
          Waiting for timing feed snapshot...
        </div>
      ) : animateRows ? (
        <LayoutGroup>{rows}</LayoutGroup>
      ) : (
        rows
      )}

      {/* Color legend footer */}
      <div className="flex flex-wrap items-center gap-4 border-t border-slate-800/80 bg-slate-950/70 px-3.5 py-2 text-[11px] text-slate-400">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-purple-400" />
          Overall Best
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-emerald-400" />
          Personal Best
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm bg-amber-400" />
          Slower
        </span>
        <span className="ml-auto hidden text-slate-500 sm:inline">
          Tap any row for crew &amp; telemetry details
        </span>
      </div>
    </div>
  );
}
