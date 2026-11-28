import { create } from "zustand";
import type {
  CompetitorEntry,
  FeedHealth,
  LiveTimingDelta,
  LiveTimingSnapshot,
  RaceControlMessage,
  SeriesId,
  SessionState,
  VenueInfo,
  WeatherState,
} from "@mstint/types";
import { applyTimingDelta } from "@/lib/delta";
import { DEMO_SNAPSHOTS } from "@/lib/fixtures";
import type { HubResponse } from "@/lib/hub";

export type UiConnectionState = "LIVE" | "REPLAY" | "RECONNECTING" | "DEMO" | "OFFLINE";
export type DataSourceMode = "demo" | "ws";
export type ActiveViewMode = "timing" | "hub";

export interface TimingStoreState {
  selectedSeries: SeriesId;
  selectedClass: string;
  activeView: ActiveViewMode;
  sourceMode: DataSourceMode;
  backendUrl: string;
  connectionState: UiConnectionState;
  syncDelaySec: number;
  bufferedCount: number;
  animateRows: boolean;
  demoAutoTick: boolean;
  expandedIds: Record<string, boolean>;
  hubData: HubResponse | null;

  // Snapshot metadata kept independent from per-competitor map for fine-grained selectors.
  snapshot: LiveTimingSnapshot | null;
  session: SessionState | null;
  venue: VenueInfo | null;
  weather: WeatherState | null;
  raceControl: RaceControlMessage[];
  feedHealth: FeedHealth | null;
  eventName: string;
  classes: string[];
  classCounts: Record<string, number>;
  competitorOrder: string[];
  competitorsById: Record<string, CompetitorEntry>;

  setSeries: (seriesId: SeriesId) => void;
  setSelectedClass: (vehicleClass: string) => void;
  setActiveView: (view: ActiveViewMode) => void;
  setSourceMode: (mode: DataSourceMode) => void;
  setBackendUrl: (url: string) => void;
  setConnectionState: (state: UiConnectionState) => void;
  setSyncDelaySec: (seconds: number) => void;
  setBufferedCount: (count: number) => void;
  setAnimateRows: (enabled: boolean) => void;
  setDemoAutoTick: (enabled: boolean) => void;
  setHubData: (hub: HubResponse | null) => void;
  toggleExpanded: (competitorId: string) => void;
  applySnapshot: (snapshot: LiveTimingSnapshot) => void;
  applyDelta: (delta: LiveTimingDelta) => void;
}

const DEFAULT_BACKEND_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export function resolveDefaultSourceMode(
  apiUrl: string | undefined = process.env.NEXT_PUBLIC_API_URL,
  explicitSource: string | undefined = process.env.NEXT_PUBLIC_DEFAULT_SOURCE,
): DataSourceMode {
  if (explicitSource === "ws" || explicitSource === "demo") {
    return explicitSource;
  }
  return apiUrl && apiUrl.trim().length > 0 ? "ws" : "demo";
}

function competitorShallowEqual(a: CompetitorEntry, b: CompetitorEntry): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

function buildNormalizedFields(
  snapshot: LiveTimingSnapshot,
  prevById: Record<string, CompetitorEntry>,
  prevOrder: string[],
) {
  const nextById: Record<string, CompetitorEntry> = {};
  const nextOrder: string[] = [];
  const nextClasses: string[] = [];
  const nextClassCounts: Record<string, number> = {};

  for (const comp of snapshot.competitors) {
    const existing = prevById[comp.id];
    // Preserve exact object reference when a competitor's fields did not change.
    nextById[comp.id] =
      existing && competitorShallowEqual(existing, comp) ? existing : comp;
    nextOrder.push(comp.id);
    if (!nextClasses.includes(comp.vehicleClass)) {
      nextClasses.push(comp.vehicleClass);
    }
    nextClassCounts[comp.vehicleClass] = (nextClassCounts[comp.vehicleClass] ?? 0) + 1;
  }

  const orderUnchanged =
    prevOrder.length === nextOrder.length &&
    prevOrder.every((id, idx) => id === nextOrder[idx]);

  return {
    snapshot,
    session: snapshot.session,
    venue: snapshot.venue,
    weather: snapshot.weather,
    raceControl: snapshot.raceControl,
    feedHealth: snapshot.feedHealth,
    eventName: snapshot.eventName,
    classes: nextClasses,
    classCounts: nextClassCounts,
    competitorOrder: orderUnchanged ? prevOrder : nextOrder,
    competitorsById: nextById,
  };
}

const initialSnapshot = DEMO_SNAPSHOTS.f1;
const initialNormalized = buildNormalizedFields(initialSnapshot, {}, []);
const initialSourceMode = resolveDefaultSourceMode();

export const useTimingStore = create<TimingStoreState>((set, get) => ({
  selectedSeries: "f1",
  selectedClass: "ALL",
  activeView: "timing",
  sourceMode: initialSourceMode,
  backendUrl: DEFAULT_BACKEND_URL,
  connectionState: initialSourceMode === "ws" ? "RECONNECTING" : "DEMO",
  syncDelaySec: 0,
  bufferedCount: 0,
  animateRows: true,
  demoAutoTick: false,
  expandedIds: {},
  hubData: null,
  ...initialNormalized,

  setSeries: (seriesId) =>
    set(() => {
      const fallback = DEMO_SNAPSHOTS[seriesId];
      const normalized = buildNormalizedFields(fallback, {}, []);
      return {
        selectedSeries: seriesId,
        selectedClass: "ALL",
        expandedIds: {},
        bufferedCount: 0,
        ...normalized,
      };
    }),

  setSelectedClass: (vehicleClass) => set({ selectedClass: vehicleClass }),
  setActiveView: (activeView) => set({ activeView }),
  setSourceMode: (sourceMode) =>
    set({
      sourceMode,
      hubData: null,
      connectionState: sourceMode === "demo" ? "DEMO" : "RECONNECTING",
    }),
  setBackendUrl: (backendUrl) => set({ backendUrl }),
  setConnectionState: (connectionState) => set({ connectionState }),
  setSyncDelaySec: (syncDelaySec) =>
    set({ syncDelaySec: Math.max(0, Math.min(90, syncDelaySec)) }),
  setBufferedCount: (bufferedCount) => set({ bufferedCount }),
  setAnimateRows: (animateRows) => set({ animateRows }),
  setDemoAutoTick: (demoAutoTick) => set({ demoAutoTick }),
  setHubData: (hubData) => set({ hubData }),

  toggleExpanded: (competitorId) =>
    set((state) => ({
      expandedIds: {
        ...state.expandedIds,
        [competitorId]: !state.expandedIds[competitorId],
      },
    })),

  applySnapshot: (snapshot) =>
    set((state) => {
      const normalized = buildNormalizedFields(
        snapshot,
        state.competitorsById,
        state.competitorOrder,
      );
      const nextConnection =
        snapshot.feedHealth.status === "REPLAY"
          ? "REPLAY"
          : state.sourceMode === "ws"
            ? "LIVE"
            : state.connectionState;
      return {
        ...normalized,
        connectionState: nextConnection,
      };
    }),

  applyDelta: (delta) => {
    const current = get().snapshot;
    if (!current) {
      return;
    }
    const nextSnapshot = applyTimingDelta(current, delta);
    get().applySnapshot(nextSnapshot);
  },
}));
