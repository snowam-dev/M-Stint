"""Pure timing math, parsing, unit normalization, and formatting helpers for M-Stint."""

from __future__ import annotations

import re
from collections.abc import Sequence

from mstint.schema.enums import GapType, SegmentStatus
from mstint.schema.models import CompetitorEntry, GapValue, LiveTimingSnapshot

_EMPTY_TIME_MARKERS = {"", "-", "--", "---", "N/A", "NA", "NONE", "NO TIME", "NT", "DNS", "DNF"}
_TIME_STR_RE = re.compile(r"^\+?(?:(\d+):)?(?:(\d+):)?(\d+)(?:\.(\d+))?$")
_HEX_RE = re.compile(r"^#?[0-9A-Fa-f]{6}$")

_ALPHA3_TO_ALPHA2: dict[str, str] = {
    "ARG": "AR",
    "AUS": "AU",
    "AUT": "AT",
    "BEL": "BE",
    "BRA": "BR",
    "CAN": "CA",
    "CHE": "CH",
    "CHN": "CN",
    "COL": "CO",
    "CZE": "CZ",
    "DEN": "DK",
    "DEU": "DE",
    "ESP": "ES",
    "EST": "EE",
    "FIN": "FI",
    "FRA": "FR",
    "GBR": "GB",
    "GER": "DE",
    "GRE": "GR",
    "HUN": "HU",
    "IND": "IN",
    "IRL": "IE",
    "ITA": "IT",
    "JPN": "JP",
    "KOR": "KR",
    "LVA": "LV",
    "MEX": "MX",
    "MCO": "MC",
    "MON": "MC",
    "NED": "NL",
    "NLD": "NL",
    "NOR": "NO",
    "NZL": "NZ",
    "POL": "PL",
    "POR": "PT",
    "PRT": "PT",
    "RSA": "ZA",
    "SUI": "CH",
    "SWE": "SE",
    "THA": "TH",
    "TUR": "TR",
    "UKR": "UA",
    "USA": "US",
}


def parse_lap_time_ms(raw: str | int | float | None) -> int | None:
    """Parse a raw motorsport time string or numeric duration into integer milliseconds."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValueError(f"boolean is not a valid duration: {raw!r}")
    if isinstance(raw, int):
        if raw < 0:
            raise ValueError("duration milliseconds cannot be negative")
        return raw
    if isinstance(raw, float):
        if raw < 0:
            raise ValueError("duration milliseconds cannot be negative")
        return round(raw)

    cleaned = raw.strip()
    if cleaned.upper() in _EMPTY_TIME_MARKERS:
        return None

    match = _TIME_STR_RE.match(cleaned)
    if not match:
        raise ValueError(f"unrecognized motorsport time format: {raw!r}")

    g1, g2, sec_str, frac_str = match.groups()
    if g1 is not None and g2 is not None:
        hours = int(g1)
        minutes = int(g2)
    elif g1 is not None:
        hours = 0
        minutes = int(g1)
    else:
        hours = 0
        minutes = 0

    seconds = int(sec_str)
    ms = int((frac_str + "000")[:3]) if frac_str else 0
    return ((hours * 3600) + (minutes * 60) + seconds) * 1000 + ms


def format_duration_ms(ms: int | None, *, include_hours: bool = False) -> str:
    """Format integer milliseconds into standard motorsport `M:SS.mmm` or `H:MM:SS.mmm`."""
    if ms is None:
        return "--"
    if ms < 0:
        raise ValueError("duration milliseconds cannot be negative")

    total_seconds, millis = divmod(ms, 1000)
    minutes, seconds = divmod(total_seconds, 60)
    hours, rem_minutes = divmod(minutes, 60)

    if include_hours or hours > 0:
        return f"{hours}:{rem_minutes:02d}:{seconds:02d}.{millis:03d}"
    if minutes > 0:
        return f"{minutes}:{seconds:02d}.{millis:03d}"
    return f"{seconds}.{millis:03d}"


def format_gap(gap: GapValue) -> str:
    """Format a structured GapValue for display in CLI or logs."""
    if gap.type == GapType.LEADER:
        return "LEADER"
    if gap.type == GapType.NONE:
        return "--"
    if gap.type == GapType.LAPS:
        assert gap.laps_down is not None
        unit = "LAP" if gap.laps_down == 1 else "LAPS"
        return f"+{gap.laps_down} {unit}"
    assert gap.time_ms is not None
    return f"+{format_duration_ms(gap.time_ms)}"


def mph_to_kph(mph: float) -> float:
    """Convert miles per hour (e.g., NASCAR feed speed) to km/h."""
    if mph < 0:
        raise ValueError("speed in mph cannot be negative")
    return round(mph * 1.609344, 2)


def fahrenheit_to_celsius(temp_f: float) -> float:
    """Convert degrees Fahrenheit to degrees Celsius."""
    return round((temp_f - 32.0) * 5.0 / 9.0, 1)


def normalize_hex_color(color: str | None, default: str = "#64748B") -> str:
    """Normalize a hex color string to uppercase '#RRGGBB', falling back to default."""
    if not color:
        return default
    cleaned = color.strip()
    if not _HEX_RE.match(cleaned):
        return default
    if not cleaned.startswith("#"):
        cleaned = f"#{cleaned}"
    return cleaned.upper()


def normalize_country_code(code: str | None) -> str | None:
    """Map 2-letter ISO or common 3-letter FIA/IOC nationality codes to ISO alpha-2."""
    if code is None:
        return None
    cleaned = code.strip().upper()
    if not cleaned:
        return None
    if len(cleaned) == 2 and cleaned.isalpha():
        return cleaned
    return _ALPHA3_TO_ALPHA2.get(cleaned)


def compute_overall_best_lap(competitors: Sequence[CompetitorEntry]) -> int | None:
    """Return the fastest valid best_lap_ms across all competitors."""
    valid_laps = [comp.best_lap_ms for comp in competitors if comp.best_lap_ms is not None]
    return min(valid_laps) if valid_laps else None


def compute_overall_best_sectors(competitors: Sequence[CompetitorEntry]) -> list[int | None]:
    """Return the minimum time_ms for each 1-based sector/split index across competitors."""
    if not competitors:
        return []
    max_sectors = max((len(comp.sectors) for comp in competitors), default=0)
    if max_sectors == 0:
        return []

    best_by_index: list[int | None] = [None] * max_sectors
    for comp in competitors:
        for seg in comp.sectors:
            if seg.time_ms is None or seg.status == SegmentStatus.INVALID:
                continue
            idx = seg.index - 1
            current_best = best_by_index[idx]
            if current_best is None or seg.time_ms < current_best:
                best_by_index[idx] = seg.time_ms
    return best_by_index


def classify_segment_status(
    time_ms: int | None,
    personal_best_ms: int | None,
    overall_best_ms: int | None,
) -> SegmentStatus:
    """Determine standard Purple / Green / Yellow segment status from millisecond times."""
    if time_ms is None:
        return SegmentStatus.NONE
    if overall_best_ms is not None and time_ms <= overall_best_ms:
        return SegmentStatus.OVERALL_BEST
    if personal_best_ms is not None and time_ms <= personal_best_ms:
        return SegmentStatus.PERSONAL_BEST
    return SegmentStatus.SLOWER


def recalculate_class_positions(competitors: Sequence[CompetitorEntry]) -> list[CompetitorEntry]:
    """Re-index overall `position` and per-class `class_position` preserving input order."""
    class_counts: dict[str, int] = {}
    reindexed: list[CompetitorEntry] = []

    for overall_pos, comp in enumerate(competitors, start=1):
        next_class_pos = class_counts.get(comp.vehicle_class, 0) + 1
        class_counts[comp.vehicle_class] = next_class_pos
        reindexed.append(
            comp.model_copy(
                update={
                    "position": overall_pos,
                    "class_position": next_class_pos,
                }
            )
        )
    return reindexed


def validate_snapshot_json(raw_json: str | bytes) -> LiveTimingSnapshot:
    """Parse and strictly validate a raw JSON snapshot payload."""
    return LiveTimingSnapshot.model_validate_json(raw_json)
