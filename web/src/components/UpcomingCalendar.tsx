"use client";

import { useEffect, useState } from "react";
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
  const searchQuery = useTimingStore((s) => s.searchQuery);
  const setSeries = useTimingStore((s) => s.setSeries);
  const setActiveView = useTimingStore((s) => s.setActiveView);

  const [hasMounted, setHasMounted] = useState(false);
  const [nowMs, setNowMs] = useState<number>(0);

  useEffect(() => {
    setHasMounted(true);
    setNowMs(Date.now());
    const timer = window.setInterval(() => setNowMs(Date.now()), 30000);
    return () => window.clearInterval(timer);
  }, []);

  const resolvedTz =
    timeZone ?? (hasMounted ? getBrowserTimezone() : "UTC");
  const effectiveNow = hasMounted ? nowMs : 0;

  const rawItems =
    sessions ??
    (sourceMode === "demo" && hasMounted
      ? buildDemoWeekendSchedule(effectiveNow)
      : []);

  const query = searchQuery.trim().toLowerCase();
  const items = query
    ? rawItems.filter(
        (sess) =>
          sess.eventName.toLowerCase().includes(query) ||
          sess.sessionName.toLowerCase().includes(query) ||
          sess.seriesId.toLowerCase().includes(query),
      )
    : rawItems;

  return (
    <section
      aria-label="Upcoming This Weekend"
      className="rounded-lg border border-[#1f1f1f] bg-[#0a0a0a] p-4"
    >
      <div className="mb-4 flex flex-col gap-2 border-b border-[#161616] pb-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2">
          <Calendar className="h-4 w-4 text-[#a3a3a3]" />
          <h2 className="text-xs font-semibold tracking-wider text-[#ededed] uppercase">
            Upcoming This Weekend
          </h2>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-md border border-[#1f1f1f] bg-black px-2.5 py-1 text-xs text-[#888888]">
          <Globe className="h-3.5 w-3.5 text-emerald-400" />
          Local Timezone: <strong className="font-mono text-[#ededed]">{resolvedTz}</strong>
        </span>
      </div>

      {items.length === 0 ? (
        <p className="py-10 text-center text-xs text-[#737373]">
          No upcoming sessions scheduled on the backend calendar yet.
        </p>
      ) : (
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
          {items.map((sess) => {
            const meta = SERIES_LIST.find((s) => s.id === sess.seriesId);
            const relLabel = hasMounted
              ? formatRelativeSessionWindow(sess.startsAt, sess.endsAt, effectiveNow)
              : sess.isActiveWindow
                ? "LIVE NOW"
                : "SCHEDULED";
            const isLiveNow = relLabel === "LIVE NOW";

            return (
              <button
                key={sess.sessionId}
                type="button"
                onClick={() => {
                  setSeries(sess.seriesId);
                  setActiveView("timing");
                }}
                className="flex items-center justify-between gap-3 rounded-lg border border-[#1f1f1f] bg-black/70 p-3.5 text-left transition hover:border-[#363636] hover:bg-[#111111]"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <span
                    className="h-8 w-1 shrink-0 rounded-full"
                    style={{ backgroundColor: meta?.accent ?? "#666666" }}
                  />
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="rounded border border-[#262626] bg-[#141414] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#ededed]">
                        {meta?.shortName ?? sess.seriesId.toUpperCase()}
                      </span>
                      <span className="truncate text-sm font-medium text-[#ededed]">
                        {sess.eventName}
                      </span>
                    </div>
                    <p className="mt-0.5 truncate text-xs text-[#737373]">
                      {sess.sessionName} · {formatLocalSessionTime(sess.startsAt, resolvedTz)}
                    </p>
                  </div>
                </div>

                <span
                  className={`shrink-0 rounded-md border px-2 py-1 font-mono text-[10px] font-medium tabular-nums ${
                    isLiveNow
                      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                      : sess.isActiveWindow
                        ? "border-sky-500/40 bg-sky-500/10 text-sky-300"
                        : "border-[#262626] bg-[#0a0a0a] text-[#a3a3a3]"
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
