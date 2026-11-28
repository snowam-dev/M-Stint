"use client";

import { Calendar, Globe } from "lucide-react";
import { SERIES_LIST } from "@/lib/format";
import {
  buildDemoWeekendSchedule,
  formatLocalSessionTime,
  formatRelativeSessionWindow,
  getBrowserTimezone,
  type HubScheduledSession,
} from "@/lib/hub";
import { useTimingStore } from "@/store/timing-store";

interface UpcomingCalendarProps {
  sessions?: HubScheduledSession[];
  timeZone?: string;
}

export function UpcomingCalendar({ sessions, timeZone }: UpcomingCalendarProps) {
  const sourceMode = useTimingStore((s) => s.sourceMode);
  const setSeries = useTimingStore((s) => s.setSeries);
  const setActiveView = useTimingStore((s) => s.setActiveView);

  const resolvedTz = timeZone ?? getBrowserTimezone();
  const items =
    sessions ?? (sourceMode === "demo" ? buildDemoWeekendSchedule() : []);

  return (
    <section
      aria-label="Upcoming This Weekend"
      className="rounded-xl border border-slate-800/90 bg-[#0c111d] p-4 shadow-xl"
    >
      <div className="mb-4 flex flex-col gap-2 border-b border-slate-800 pb-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2">
          <Calendar className="h-4 w-4 text-sky-400" />
          <h2 className="text-sm font-bold tracking-wider text-white uppercase">
            Upcoming This Weekend
          </h2>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs text-slate-300">
          <Globe className="h-3.5 w-3.5 text-emerald-400" />
          Local Timezone: <strong className="text-white">{resolvedTz}</strong>
        </span>
      </div>

      {items.length === 0 ? (
        <p className="py-8 text-center text-sm text-slate-500">
          No upcoming sessions scheduled on the backend calendar yet.
        </p>
      ) : (
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
          {items.map((sess) => {
            const meta = SERIES_LIST.find((s) => s.id === sess.seriesId);
            const relLabel = formatRelativeSessionWindow(sess.startsAt, sess.endsAt);
            const isLiveNow = relLabel === "LIVE NOW";

            return (
              <button
                key={sess.sessionId}
                type="button"
                onClick={() => {
                  setSeries(sess.seriesId);
                  setActiveView("timing");
                }}
                className="flex items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/75 p-3 text-left transition hover:border-slate-600 hover:bg-slate-900"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <span
                    className="h-9 w-1.5 shrink-0 rounded-full"
                    style={{ backgroundColor: meta?.accent ?? "#64748B" }}
                  />
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-bold text-white">
                        {meta?.shortName ?? sess.seriesId.toUpperCase()}
                      </span>
                      <span className="truncate text-sm font-semibold text-white">
                        {sess.eventName}
                      </span>
                    </div>
                    <p className="mt-0.5 truncate text-xs text-slate-400">
                      {sess.sessionName} · {formatLocalSessionTime(sess.startsAt, timeZone)}
                    </p>
                  </div>
                </div>

                <span
                  className={`shrink-0 rounded-md border px-2 py-1 text-[11px] font-bold tabular-nums ${
                    isLiveNow
                      ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                      : sess.isActiveWindow
                        ? "border-sky-500/40 bg-sky-500/15 text-sky-300"
                        : "border-slate-700 bg-slate-900 text-slate-300"
                  }`}
                >
                  {relLabel}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
