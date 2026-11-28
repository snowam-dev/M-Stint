import f1Fixture from "@fixtures/f1_monaco_race.json";
import f2Fixture from "@fixtures/f2_silverstone_feature.json";
import f3Fixture from "@fixtures/f3_spa_sprint.json";
import motogpFixture from "@fixtures/motogp_mugello_race.json";
import nascarFixture from "@fixtures/nascar_daytona_cup.json";
import wecFixture from "@fixtures/wec_lemans_race.json";
import wrcFixture from "@fixtures/wrc_finland_ss4.json";
import type { LiveTimingSnapshot, SeriesId } from "@mstint/types";

export const DEMO_SNAPSHOTS: Record<SeriesId, LiveTimingSnapshot> = {
  f1: f1Fixture as LiveTimingSnapshot,
  f2: f2Fixture as LiveTimingSnapshot,
  f3: f3Fixture as LiveTimingSnapshot,
  motogp: motogpFixture as LiveTimingSnapshot,
  wec: wecFixture as LiveTimingSnapshot,
  wrc: wrcFixture as LiveTimingSnapshot,
  nascar: nascarFixture as LiveTimingSnapshot,
};

/**
 * Produce an offline demo tick simulating live sector/gap activity and periodic P1/P2 overtakes
 * so the timing tower and TV sync buffer can be previewed without starting a backend process.
 */
export function buildDemoTickSnapshot(
  current: LiveTimingSnapshot,
  tick: number,
): LiveTimingSnapshot {
  const competitors = current.competitors.map((comp) => ({
    ...comp,
    sectors: comp.sectors.map((seg) => ({ ...seg })),
  }));

  if (competitors.length >= 2) {
    const p1 = competitors[0];
    const p2 = competitors[1];

    // Update P2's S1 time so only P2's row updates on even ticks, and swap P1/P2 every 4th tick.
    if (tick % 4 === 0 && p1.vehicleClass === p2.vehicleClass) {
      competitors[0] = {
        ...p2,
        position: 1,
        classPosition: 1,
        gapToLeader: { type: "LEADER", timeMs: null, lapsDown: null },
        interval: { type: "LEADER", timeMs: null, lapsDown: null },
      };
      competitors[1] = {
        ...p1,
        position: 2,
        classPosition: 2,
        gapToLeader: { type: "TIME", timeMs: 380, lapsDown: null },
        interval: { type: "TIME", timeMs: 380, lapsDown: null },
      };
    } else if (p2.gapToLeader.type === "TIME" && p2.gapToLeader.timeMs !== null) {
      const nextGap = Math.max(150, p2.gapToLeader.timeMs - 140);
      const nextSectors = p2.sectors.map((seg, idx) =>
        idx === 0 && seg.timeMs !== null
          ? {
              ...seg,
              timeMs: Math.max(5000, seg.timeMs - 45),
              status: "OVERALL_BEST" as const,
            }
          : seg,
      );
      competitors[1] = {
        ...p2,
        gapToLeader: { type: "TIME", timeMs: nextGap, lapsDown: null },
        interval: { type: "TIME", timeMs: nextGap, lapsDown: null },
        sectors: nextSectors,
      };
    }
  }

  return {
    ...current,
    timestampMs: current.timestampMs + 1000,
    sequence: current.sequence + 1,
    session: {
      ...current.session,
      elapsedMs:
        current.session.elapsedMs !== null ? current.session.elapsedMs + 1000 : null,
      timeRemainingMs:
        current.session.timeRemainingMs !== null
          ? Math.max(0, current.session.timeRemainingMs - 1000)
          : null,
    },
    competitors,
  };
}
