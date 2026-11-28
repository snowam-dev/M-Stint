import type {
  CompetitorEntry,
  LiveTimingDelta,
  LiveTimingSnapshot,
  RaceControlMessage,
} from "@mstint/types";

export type WsTimingEnvelope =
  | {
      type: "snapshot";
      sequence: number;
      offsetMs?: number;
      payload: LiveTimingSnapshot;
    }
  | {
      type: "delta";
      sequence: number;
      offsetMs?: number;
      payload: LiveTimingDelta;
    };

/**
 * Apply a `LiveTimingDelta` patch onto a prior `LiveTimingSnapshot`, preserving
 * object references for untouched competitors so `React.memo` rows avoid re-rendering.
 */
export function applyTimingDelta(
  previous: LiveTimingSnapshot,
  delta: LiveTimingDelta,
): LiveTimingSnapshot {
  if (
    previous.seriesId !== delta.seriesId ||
    previous.session.sessionId !== delta.sessionId
  ) {
    return previous;
  }

  const nextSession =
    Object.keys(delta.sessionPatch).length > 0
      ? { ...previous.session, ...delta.sessionPatch }
      : previous.session;

  let nextWeather = previous.weather;
  if (delta.weatherPatch !== null) {
    if (delta.weatherPatch.__cleared__) {
      nextWeather = null;
    } else if (previous.weather === null) {
      nextWeather = delta.weatherPatch as unknown as LiveTimingSnapshot["weather"];
    } else {
      nextWeather = { ...previous.weather, ...delta.weatherPatch };
    }
  }

  const nextFeedHealth =
    Object.keys(delta.feedHealthPatch).length > 0
      ? { ...previous.feedHealth, ...delta.feedHealthPatch }
      : previous.feedHealth;

  let nextRaceControl = previous.raceControl;
  if (delta.raceControlAdded.length > 0) {
    const existingIds = new Set(previous.raceControl.map((msg) => msg.id));
    const additions = (delta.raceControlAdded as unknown as RaceControlMessage[]).filter(
      (msg) => !existingIds.has(msg.id),
    );
    if (additions.length > 0) {
      nextRaceControl = [...previous.raceControl, ...additions];
    }
  }

  const removedSet = new Set(delta.competitorsRemoved);
  const byId = new Map<string, CompetitorEntry>();
  const currentOrder: string[] = [];

  for (const comp of previous.competitors) {
    if (!removedSet.has(comp.id)) {
      byId.set(comp.id, comp);
      currentOrder.push(comp.id);
    }
  }

  for (const patch of delta.competitorsUpserted) {
    const id = String(patch.id);
    const existing = byId.get(id);
    if (existing) {
      byId.set(id, { ...existing, ...patch } as CompetitorEntry);
    } else {
      byId.set(id, patch as unknown as CompetitorEntry);
      currentOrder.push(id);
    }
  }

  const finalOrder = delta.competitorOrder ?? currentOrder;
  const nextCompetitors = finalOrder
    .map((id) => byId.get(id))
    .filter((item): item is CompetitorEntry => item !== undefined);

  return {
    ...previous,
    timestampMs: delta.timestampMs,
    sequence: delta.sequence,
    session: nextSession,
    weather: nextWeather,
    feedHealth: nextFeedHealth,
    raceControl: nextRaceControl,
    competitors: nextCompetitors,
  };
}
