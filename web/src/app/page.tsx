"use client";

import { HeaderBar } from "@/components/HeaderBar";
import { LiveNowBanner } from "@/components/LiveNowBanner";
import { OverviewGrid } from "@/components/OverviewGrid";
import { SidebarNav } from "@/components/SidebarNav";
import { SyncControlBar } from "@/components/SyncControlBar";
import { TelemetryRail } from "@/components/TelemetryRail";
import { TimingTower } from "@/components/TimingTower";
import { UpcomingCalendar } from "@/components/UpcomingCalendar";
import { useLiveTimingFeed } from "@/hooks/useLiveTimingFeed";
import { useTimingStore } from "@/store/timing-store";

export default function LiveTimingPage() {
  useLiveTimingFeed();
  const activeView = useTimingStore((s) => s.activeView);
  const hubData = useTimingStore((s) => s.hubData);

  return (
    <div className="flex min-h-screen bg-black text-[#ededed]">
      <SidebarNav />

      <div className="flex min-w-0 flex-1 flex-col">
        <HeaderBar />

        <main className="mx-auto flex w-full max-w-[1380px] flex-1 flex-col gap-4 px-3 py-4 sm:px-6">
          <SyncControlBar />
          <LiveNowBanner liveSessions={hubData?.liveNow} />

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-[296px_minmax(0,1fr)]">
            <div className="order-2 xl:order-1">
              <TelemetryRail />
            </div>

            <div className="order-1 min-w-0 xl:order-2">
              {activeView === "overview" ? (
                <OverviewGrid />
              ) : activeView === "hub" ? (
                <UpcomingCalendar sessions={hubData?.upcomingWeekend} />
              ) : (
                <TimingTower />
              )}
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}
