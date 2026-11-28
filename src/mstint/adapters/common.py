"""Shared normalization helpers reused across championship feed adapters."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from mstint.schema.enums import FlagSeverity
from mstint.schema.helpers import classify_segment_status, compute_overall_best_sectors
from mstint.schema.models import CompetitorEntry, RaceControlMessage, WeatherState


def slugify_id(value: str, *, default: str = "driver") -> str:
    """Build a stable lowercase URL/ID slug from a driver or crew name."""
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or default


def short_driver_code(tla: str | None, name: str, entry_number: str) -> str:
    """Derive a 2-4 char uppercase broadcast code from TLA, surname, or car number."""
    if tla:
        cleaned = re.sub(r"[^A-Za-z0-9]", "", tla).upper()[:4]
        if len(cleaned) >= 2:
            return cleaned
    parts = [p for p in re.split(r"\s+", name.strip()) if p]
    if parts:
        surname = re.sub(r"[^A-Za-z]", "", parts[-1]).upper()
        if len(surname) >= 3:
            return surname[:3]
    alpha = re.sub(r"[^A-Za-z]", "", name).upper()
    if len(alpha) >= 3:
        return alpha[:3]
    num_clean = re.sub(r"[^A-Za-z0-9]", "", entry_number).upper()
    return (num_clean + "XX")[:3]


def parse_standard_weather(weather_raw: Any) -> WeatherState | None:
    """Normalize metric weather dictionaries shared by WEC, MotoGP, and WRC adapters."""
    if not isinstance(weather_raw, Mapping) or not weather_raw:
        return None
    rainfall = bool(weather_raw.get("rainfall", False))
    air_raw = weather_raw.get("air_temp")
    track_raw = weather_raw.get("track_temp")
    humidity_raw = weather_raw.get("humidity")
    wind_raw = weather_raw.get("wind_kph")
    return WeatherState(
        air_temp_c=float(air_raw) if air_raw is not None else None,
        track_temp_c=float(track_raw) if track_raw is not None else None,
        humidity_pct=float(humidity_raw) if humidity_raw is not None else None,
        wind_speed_kph=float(wind_raw) if wind_raw is not None else None,
        rainfall=rainfall,
        condition=str(weather_raw.get("condition") or ("WET" if rainfall else "DRY")),
    )


def parse_standard_race_control(
    raw_messages: Any,
    *,
    id_prefix: str,
    fallback_ms: int,
) -> list[RaceControlMessage]:
    """Normalize generic race-control lists into RaceControlMessage models."""
    messages: list[RaceControlMessage] = []
    for idx, msg in enumerate(raw_messages or [], start=1):
        if not isinstance(msg, Mapping) or not msg.get("message"):
            continue
        sev_raw = str(msg.get("severity") or "INFO").upper()
        severity = (
            FlagSeverity(sev_raw)
            if sev_raw in FlagSeverity.__members__
            else FlagSeverity.INFO
        )
        lap_raw = msg.get("lap")
        sector_raw = msg.get("sector")
        messages.append(
            RaceControlMessage(
                id=str(msg.get("id") or f"{id_prefix}-{idx}"),
                timestamp_ms=int(msg.get("timestamp_ms") or fallback_ms),
                category=str(msg.get("category") or "INFO").upper(),
                severity=severity,
                message=str(msg["message"]),
                lap=int(lap_raw) if lap_raw is not None else None,
                sector=int(sector_raw) if sector_raw is not None else None,
                entry_numbers=[str(num) for num in msg.get("entry_numbers") or []],
            )
        )
    return messages


def apply_computed_segment_statuses(
    competitors: Sequence[CompetitorEntry],
) -> tuple[list[CompetitorEntry], list[int | None]]:
    """Compute overall-best sector/split benchmarks and color-code each entry's segments."""
    best_sectors = compute_overall_best_sectors(competitors)
    updated: list[CompetitorEntry] = []
    for comp in competitors:
        new_sectors = [
            seg.model_copy(
                update={
                    "status": classify_segment_status(
                        seg.time_ms,
                        seg.time_ms,
                        best_sectors[seg.index - 1]
                        if seg.index - 1 < len(best_sectors)
                        else None,
                    )
                }
            )
            for seg in comp.sectors
        ]
        updated.append(comp.model_copy(update={"sectors": new_sectors}))
    return updated, best_sectors
