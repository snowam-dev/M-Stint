import type {
  CompetitorStatus,
  GapValue,
  SegmentStatus,
  SeriesId,
  TrackStatus,
  TyreCompound,
  TyreStintInfo,
} from "@mstint/types";

export interface SeriesMeta {
  id: SeriesId;
  shortName: string;
  name: string;
  accent: string;
}

export const SERIES_LIST: SeriesMeta[] = [
  { id: "f1", shortName: "F1", name: "Formula 1", accent: "#E10600" },
  { id: "f2", shortName: "F2", name: "Formula 2", accent: "#0090D0" },
  { id: "f3", shortName: "F3", name: "Formula 3", accent: "#DC2626" },
  { id: "motogp", shortName: "MotoGP", name: "MotoGP", accent: "#E11D48" },
  { id: "wec", shortName: "WEC", name: "FIA WEC", accent: "#2563EB" },
  { id: "wrc", shortName: "WRC", name: "FIA WRC", accent: "#F97316" },
  { id: "nascar", shortName: "NASCAR", name: "NASCAR Cup", accent: "#FACC15" },
];

export function formatDurationMs(
  ms: number | null | undefined,
  options?: { includeHours?: boolean; compact?: boolean },
): string {
  if (ms === null || ms === undefined || ms < 0) {
    return "--";
  }
  const totalSeconds = Math.floor(ms / 1000);
  const millis = ms % 1000;
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  const hours = Math.floor(minutes / 60);
  const remMinutes = minutes % 60;

  const millisStr = options?.compact
    ? String(Math.floor(millis / 10)).padStart(2, "0")
    : String(millis).padStart(3, "0");

  if (options?.includeHours || hours > 0) {
    return `${hours}:${String(remMinutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}.${millisStr}`;
  }
  if (minutes > 0) {
    return `${minutes}:${String(seconds).padStart(2, "0")}.${millisStr}`;
  }
  return `${seconds}.${millisStr}`;
}

export function formatClockMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || ms < 0) {
    return "--:--";
  }
  const totalSeconds = Math.floor(ms / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
  }
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

export function formatGap(gap: GapValue): string {
  switch (gap.type) {
    case "LEADER":
      return "LEADER";
    case "NONE":
      return "--";
    case "LAPS": {
      const laps = gap.lapsDown ?? 1;
      return `+${laps} ${laps === 1 ? "LAP" : "LAPS"}`;
    }
    case "TIME":
      return gap.timeMs === null ? "--" : `+${formatDurationMs(gap.timeMs)}`;
  }
}

export function getSegmentColorClass(status: SegmentStatus): string {
  switch (status) {
    case "OVERALL_BEST":
      return "bg-purple-500/20 text-purple-300 border-purple-500/50";
    case "PERSONAL_BEST":
      return "bg-emerald-500/20 text-emerald-300 border-emerald-500/50";
    case "SLOWER":
      return "bg-amber-500/15 text-amber-300 border-amber-500/40";
    case "INVALID":
      return "bg-red-500/20 text-red-300 border-red-500/50 line-through";
    case "NONE":
    default:
      return "bg-slate-800/60 text-slate-400 border-slate-700/60";
  }
}

export function getTrackStatusStyle(status: TrackStatus): {
  label: string;
  className: string;
} {
  switch (status) {
    case "GREEN":
      return {
        label: "GREEN",
        className: "bg-emerald-500/20 text-emerald-300 border-emerald-500/50",
      };
    case "YELLOW":
    case "CAUTION":
    case "FCY":
    case "SLOW_ZONE":
      return {
        label: status.replace("_", " "),
        className: "bg-amber-500/20 text-amber-300 border-amber-500/50",
      };
    case "VSC":
    case "SC":
      return {
        label: status,
        className: "bg-orange-500/20 text-orange-300 border-orange-500/50",
      };
    case "RED":
    case "SUSPENDED":
      return {
        label: status,
        className: "bg-red-500/25 text-red-300 border-red-500/60",
      };
    case "CHECKERED":
    case "FINISHED":
      return {
        label: status,
        className: "bg-slate-200/15 text-slate-100 border-slate-400/50",
      };
    case "SCHEDULED":
    default:
      return {
        label: status,
        className: "bg-slate-700/30 text-slate-300 border-slate-600",
      };
  }
}

export function getCompetitorStatusBadge(status: CompetitorStatus): {
  label: string;
  className: string;
} | null {
  switch (status) {
    case "IN_PIT":
      return { label: "IN PIT", className: "bg-sky-500/20 text-sky-300 border-sky-500/50" };
    case "PIT_OUT":
      return { label: "OUT", className: "bg-sky-500/15 text-sky-300 border-sky-500/40" };
    case "GARAGE":
      return { label: "GARAGE", className: "bg-orange-500/20 text-orange-300 border-orange-500/50" };
    case "DNF":
    case "DNS":
    case "DSQ":
    case "CRASHED":
      return { label: status, className: "bg-red-500/20 text-red-300 border-red-500/50" };
    case "ON_STAGE":
      return { label: "ON STAGE", className: "bg-emerald-500/20 text-emerald-300 border-emerald-500/50" };
    case "STAGE_FINISHED":
      return { label: "STAGE FIN", className: "bg-slate-600/30 text-slate-200 border-slate-500/50" };
    case "NOT_STARTED":
      return { label: "WAIT", className: "bg-slate-700/40 text-slate-400 border-slate-600" };
    case "FINISHED":
      return { label: "FIN", className: "bg-slate-200/15 text-slate-200 border-slate-400/50" };
    case "RUNNING":
    default:
      return null;
  }
}

const COMPOUND_SHORT: Record<TyreCompound, { code: string; colorClass: string }> = {
  SOFT: { code: "S", colorClass: "text-red-400 border-red-500/60 bg-red-500/10" },
  SUPERSOFT: { code: "SS", colorClass: "text-pink-400 border-pink-500/60 bg-pink-500/10" },
  MEDIUM: { code: "M", colorClass: "text-amber-300 border-amber-400/60 bg-amber-400/10" },
  HARD: { code: "H", colorClass: "text-slate-100 border-slate-300/60 bg-slate-200/10" },
  PRIME: { code: "PRI", colorClass: "text-slate-100 border-slate-300/60 bg-slate-200/10" },
  OPTION: { code: "OPT", colorClass: "text-red-400 border-red-500/60 bg-red-500/10" },
  INTERMEDIATE: { code: "I", colorClass: "text-emerald-400 border-emerald-500/60 bg-emerald-500/10" },
  WET: { code: "W", colorClass: "text-sky-400 border-sky-500/60 bg-sky-500/10" },
  GRAVEL_SOFT: { code: "GS", colorClass: "text-orange-300 border-orange-500/60 bg-orange-500/10" },
  GRAVEL_HARD: { code: "GH", colorClass: "text-amber-200 border-amber-500/60 bg-amber-500/10" },
  TARMAC_SOFT: { code: "TS", colorClass: "text-red-300 border-red-500/60 bg-red-500/10" },
  TARMAC_HARD: { code: "TH", colorClass: "text-slate-200 border-slate-400/60 bg-slate-400/10" },
  SNOW: { code: "SNW", colorClass: "text-cyan-300 border-cyan-400/60 bg-cyan-400/10" },
  SLICK: { code: "SLK", colorClass: "text-yellow-300 border-yellow-500/60 bg-yellow-500/10" },
  UNKNOWN: { code: "?", colorClass: "text-slate-400 border-slate-600 bg-slate-800/40" },
};

export function formatTyreBadge(tyres: TyreStintInfo | null): {
  label: string;
  colorClass: string;
  ageText: string | null;
} {
  if (!tyres) {
    return {
      label: "--",
      colorClass: "text-slate-500 border-slate-700 bg-slate-900/40",
      ageText: null,
    };
  }

  if (tyres.frontCompound && tyres.rearCompound) {
    const front = COMPOUND_SHORT[tyres.frontCompound] ?? COMPOUND_SHORT.UNKNOWN;
    const rear = COMPOUND_SHORT[tyres.rearCompound] ?? COMPOUND_SHORT.UNKNOWN;
    return {
      label: `${front.code}/${rear.code}`,
      colorClass: front.colorClass,
      ageText: tyres.ageLaps !== null ? `${tyres.ageLaps}L` : null,
    };
  }

  const meta = COMPOUND_SHORT[tyres.compound] ?? COMPOUND_SHORT.UNKNOWN;
  return {
    label: meta.code,
    colorClass: meta.colorClass,
    ageText: tyres.ageLaps !== null ? `${tyres.ageLaps}L` : null,
  };
}
