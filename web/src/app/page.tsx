"use client";

import { HeaderBar } from "@/components/HeaderBar";
import { LiveNowBanner } from "@/components/LiveNowBanner";
import { RaceControlFeed } from "@/components/RaceControlFeed";
import { SyncControlBar } from "@/components/SyncControlBar";
import { TimingTower } from "@/components/TimingTower";
import { UpcomingCalendar } from "@/components/UpcomingCalendar";
import { useLiveTimingFeed } from "@/hooks/useLiveTimingFeed";
import { useTimingStore } from "@/store/timing-store";

export default function LiveTimingPage() {
  useLiveTimingFeed();
  const activeView = useTimingStore((s) => s.activeView);
  const hubData = useTimingStore((s) => s.hubData);

  return (
    <div className="min-h-screen bg-[#070a10] text-slate-100">
      <HeaderBar />
      <LiveNowBanner liveSessions={hubData?.liveNow} />
      <main className="mx-auto flex max-w-7xl flex-col gap-3 px-3 py-4 sm:px-6">
        {activeView === "hub" ? (
          <UpcomingCalendar sessions={hubData?.upcomingWeekend} />
        ) : (
          <>
            <SyncControlBar />
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_20rem]">
              <TimingTower />
              <RaceControlFeed />
            </div>
          </>
        )}
      </main>
    </div>
  );
}
