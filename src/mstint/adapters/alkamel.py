"""Al Kamel Systems timing adapter supporting FIA WEC multi-class endurance racing."""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from typing import Any

import httpx

from mstint.adapters.base import PollingAdapter
from mstint.adapters.common import (
    apply_computed_segment_statuses,
    parse_standard_race_control,
    parse_standard_weather,
    short_driver_code,
    slugify_id,
)
from mstint.adapters.resilience import BackoffPolicy
from mstint.replay.recorder import SessionRecorder
from mstint.schema.enums import (
    CompetitorStatus,
    CompetitorType,
    DriverRole,
    GapType,
    SegmentStatus,
    SeriesId,
    SessionType,
    SurfaceType,
    TimingFormat,
    TrackStatus,
    TyreCompound,
)
from mstint.schema.helpers import (
    compute_overall_best_lap,
    normalize_country_code,
    normalize_hex_color,
    parse_lap_time_ms,
    recalculate_class_positions,
)
from mstint.schema.models import (
    CompetitorEntry,
    DriverInfo,
    GapValue,
    LiveTimingSnapshot,
    PitInfo,
    SegmentTime,
    SessionState,
    TyreStintInfo,
    VenueInfo,
    WECExtra,
)

_ALKAMEL_FLAG_MAP: dict[str, TrackStatus] = {
    "GREEN": TrackStatus.GREEN,
    "YELLOW": TrackStatus.YELLOW,
    "FCY": TrackStatus.FCY,
    "FULL COURSE YELLOW": TrackStatus.FCY,
    "SLOW_ZONE": TrackStatus.SLOW_ZONE,
    "SLOW ZONE": TrackStatus.SLOW_ZONE,
    "SC": TrackStatus.SC,
    "SAFETY CAR": TrackStatus.SC,
    "RED": TrackStatus.RED,
    "CHECKERED": TrackStatus.CHECKERED,
    "CHEQUERED": TrackStatus.CHECKERED,
    "FINISHED": TrackStatus.FINISHED,
}

_ALKAMEL_STATE_MAP: dict[str, CompetitorStatus] = {
    "RUN": CompetitorStatus.RUNNING,
    "RUNNING": CompetitorStatus.RUNNING,
    "PIT": CompetitorStatus.IN_PIT,
    "IN_PIT": CompetitorStatus.IN_PIT,
    "OUT": CompetitorStatus.PIT_OUT,
    "STOP": CompetitorStatus.GARAGE,
    "GARAGE": CompetitorStatus.GARAGE,
    "RET": CompetitorStatus.DNF,
    "DNF": CompetitorStatus.DNF,
    "DNS": CompetitorStatus.DNS,
    "DSQ": CompetitorStatus.DSQ,
    "FIN": CompetitorStatus.FINISHED,
    "FINISHED": CompetitorStatus.FINISHED,
}

_ALKAMEL_TYRE_MAP: dict[str, TyreCompound] = {
    "SOFT": TyreCompound.SOFT,
    "MEDIUM": TyreCompound.MEDIUM,
    "HARD": TyreCompound.HARD,
    "INTERMEDIATE": TyreCompound.INTERMEDIATE,
    "WET": TyreCompound.WET,
}

_LAPS_RE = re.compile(r"^\+?(\d+)\s*L(?:AP|APS)?$", re.IGNORECASE)


def _parse_alkamel_gap(raw_gap: Any, raw_laps: Any) -> GapValue:
    if raw_laps is not None and int(raw_laps) >= 1:
        return GapValue(type=GapType.LAPS, laps_down=int(raw_laps))
    if raw_gap is None:
        return GapValue(type=GapType.NONE)
    if isinstance(raw_gap, int):
        return GapValue(type=GapType.TIME, time_ms=max(0, raw_gap))

    text = str(raw_gap).strip()
    if not text or text in {"-", "--", "LEADER"}:
        return GapValue(type=GapType.NONE)
    if match := _LAPS_RE.match(text):
        laps = int(match.group(1))
        return (
            GapValue(type=GapType.LAPS, laps_down=laps)
            if laps >= 1
            else GapValue(type=GapType.NONE)
        )
    ms = parse_lap_time_ms(text)
    if ms is None:
        return GapValue(type=GapType.NONE)
    return GapValue(type=GapType.TIME, time_ms=ms)


def _normalize_crew(
    raw_drivers: Any,
    *,
    number: str,
    fallback_country: str,
    fallback_driver_name: Any,
) -> list[DriverInfo]:
    crew: list[DriverInfo] = []
    for drv_idx, drv in enumerate(raw_drivers or []):
        if not isinstance(drv, Mapping):
            continue
        drv_name = str(drv.get("name") or f"Driver {drv_idx + 1}")
        crew.append(
            DriverInfo(
                id=slugify_id(drv_name),
                name=drv_name,
                short_name=short_driver_code(drv.get("tla"), drv_name, number),
                country_code=normalize_country_code(drv.get("country")) or fallback_country,
                role=DriverRole.CREW_MEMBER if len(raw_drivers) > 1 else DriverRole.PRIMARY,
                is_active=bool(drv.get("active", drv_idx == 0)),
                rating=str(drv["rating"]).upper() if drv.get("rating") else None,
            )
        )

    if not crew:
        name = str(fallback_driver_name or f"Car #{number}")
        return [
            DriverInfo(
                id=slugify_id(name),
                name=name,
                short_name=short_driver_code(None, name, number),
                country_code=fallback_country,
                role=DriverRole.PRIMARY,
                is_active=True,
            )
        ]

    active_count = sum(1 for drv in crew if drv.is_active)
    if active_count == 0:
        crew[0] = crew[0].model_copy(update={"is_active": True})
    elif active_count > 1:
        first_seen = False
        normalized: list[DriverInfo] = []
        for drv in crew:
            keep = drv.is_active and not first_seen
            if keep:
                first_seen = True
            normalized.append(drv if keep else drv.model_copy(update={"is_active": False}))
        crew = normalized
    return crew


class AlKamelAdapter(PollingAdapter):
    """Al Kamel Systems timing adapter (WEC, Le Mans, and endurance championships)."""

    series_id = SeriesId.WEC

    def __init__(
        self,
        *,
        endpoint_url: str = "https://live.fiawec.com/api/live-timing.json",
        series_id: SeriesId = SeriesId.WEC,
        poll_interval_sec: float = 3.0,
        request_timeout_sec: float = 10.0,
        min_poll_interval_sec: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        adapter_name: str | None = None,
        backoff: BackoffPolicy | None = None,
        recorder: SessionRecorder | None = None,
    ) -> None:
        self.series_id = series_id
        super().__init__(
            endpoint_url=endpoint_url,
            poll_interval_sec=poll_interval_sec,
            request_timeout_sec=request_timeout_sec,
            min_poll_interval_sec=min_poll_interval_sec,
            transport=transport,
            adapter_name=adapter_name or f"alkamel-{series_id.value}",
            backoff=backoff,
            recorder=recorder,
        )
        self._sequence = 0

    async def normalize(self, raw_payload: Mapping[str, Any]) -> LiveTimingSnapshot:
        """Transform an Al Kamel JSON snapshot into a multi-class LiveTimingSnapshot."""
        self._sequence += 1
        ts_raw = raw_payload.get("timestamp_ms")
        now_ms = int(ts_raw) if ts_raw is not None else (time.time_ns() // 1_000_000)

        raw_event = raw_payload.get("event")
        event_raw = raw_event if isinstance(raw_event, Mapping) else {}
        raw_session = raw_payload.get("session")
        session_raw = raw_session if isinstance(raw_session, Mapping) else {}

        event_id = str(event_raw.get("event_id") or f"{self.series_id.value}-live")
        event_name = str(event_raw.get("name") or "FIA WEC Endurance Race")
        circuit_name = str(event_raw.get("circuit") or "Circuit de la Sarthe")
        country_code = normalize_country_code(event_raw.get("country_code")) or "FR"
        surface_raw = str(event_raw.get("surface") or "ASPHALT").upper()
        surface = (
            SurfaceType(surface_raw)
            if surface_raw in SurfaceType.__members__
            else SurfaceType.ASPHALT
        )
        len_raw = event_raw.get("length_meters")
        venue = VenueInfo(
            name=circuit_name,
            country_code=country_code,
            city=str(event_raw["city"]) if event_raw.get("city") else None,
            length_meters=int(len_raw) if len_raw is not None else None,
            surface=surface,
        )

        raw_type = str(session_raw.get("type") or "RACE").upper()
        session_type = (
            SessionType(raw_type) if raw_type in SessionType.__members__ else SessionType.RACE
        )
        flag_str = str(session_raw.get("status") or "GREEN").upper()
        track_status = _ALKAMEL_FLAG_MAP.get(flag_str, TrackStatus.GREEN)

        rem_raw = session_raw.get("remaining_ms") or session_raw.get("remaining")
        elap_raw = session_raw.get("elapsed_ms") or session_raw.get("elapsed")
        time_remaining_ms = parse_lap_time_ms(rem_raw)
        elapsed_ms = parse_lap_time_ms(elap_raw)
        tot_raw = session_raw.get("total_laps")
        cur_raw = session_raw.get("current_lap")
        total_laps = int(tot_raw) if tot_raw is not None else None
        current_lap = int(cur_raw) if cur_raw is not None else None
        timing_format = (
            TimingFormat.CIRCUIT_LAP
            if total_laps is not None and time_remaining_ms is None
            else TimingFormat.CIRCUIT_TIMED
        )

        raw_entries = raw_payload.get("entries") or raw_payload.get("cars") or []
        sortable: list[tuple[int, CompetitorEntry]] = []

        for idx, item in enumerate(raw_entries, start=1):
            if not isinstance(item, Mapping):
                continue
            pos = max(1, int(item.get("position") or idx))
            number = str(item.get("number") or idx)
            crew = _normalize_crew(
                item.get("drivers"),
                number=number,
                fallback_country=country_code,
                fallback_driver_name=item.get("driver_name"),
            )
            active_driver = next(drv for drv in crew if drv.is_active)

            state_key = str(item.get("state") or "RUN").upper()
            comp_status = _ALKAMEL_STATE_MAP.get(state_key, CompetitorStatus.RUNNING)
            in_pit = comp_status == CompetitorStatus.IN_PIT

            gap = (
                GapValue(type=GapType.LEADER)
                if pos == 1
                else _parse_alkamel_gap(item.get("gap"), item.get("gap_laps"))
            )
            interval = (
                GapValue(type=GapType.LEADER)
                if pos == 1
                else _parse_alkamel_gap(item.get("interval"), item.get("interval_laps"))
            )

            sectors: list[SegmentTime] = []
            for sec_idx in (1, 2, 3):
                sec_ms = parse_lap_time_ms(item.get(f"s{sec_idx}"))
                if sec_ms is not None and sec_ms <= 0:
                    sec_ms = None
                sectors.append(
                    SegmentTime(
                        index=sec_idx,
                        label=f"S{sec_idx}",
                        time_ms=sec_ms,
                        status=SegmentStatus.NONE,
                    )
                )

            compound_key = str(item.get("tyre_compound") or "UNKNOWN").upper()
            tyre_age = item.get("tyre_age_laps")
            tyres = TyreStintInfo(
                compound=_ALKAMEL_TYRE_MAP.get(compound_key, TyreCompound.UNKNOWN),
                age_laps=int(tyre_age) if tyre_age is not None else None,
            )

            last_lap_ms = parse_lap_time_ms(item.get("last_lap"))
            best_lap_ms = parse_lap_time_ms(item.get("best_lap"))
            grid_raw = item.get("grid_position")
            speed_raw = item.get("top_speed_kph")
            energy_raw = item.get("virtual_energy_pct")
            homolog_raw = item.get("homologation")

            entry = CompetitorEntry(
                id=f"car-{number}",
                entry_number=number,
                competitor_type=CompetitorType.CAR,
                drivers=crew,
                active_driver_name=active_driver.name,
                team_name=str(item.get("team") or "WEC Team"),
                team_color=normalize_hex_color(item.get("team_color"), default="#2563EB"),
                manufacturer=str(item["manufacturer"]) if item.get("manufacturer") else None,
                vehicle_class=str(item.get("class") or item.get("category") or "HYPERCAR").upper(),
                position=pos,
                class_position=max(1, int(item.get("class_position") or pos)),
                grid_position=int(grid_raw) if grid_raw is not None else None,
                status=comp_status,
                gap_to_leader=gap,
                interval=interval,
                laps_completed=int(item.get("laps") or 0),
                last_lap_ms=last_lap_ms if last_lap_ms and last_lap_ms > 0 else None,
                best_lap_ms=best_lap_ms if best_lap_ms and best_lap_ms > 0 else None,
                total_time_ms=parse_lap_time_ms(item.get("total_time_ms")),
                sectors=sectors,
                pit=PitInfo(
                    in_pit=in_pit,
                    stops=int(item.get("pit_stops") or 0),
                    last_stop_duration_ms=parse_lap_time_ms(item.get("last_pit_ms")),
                ),
                tyres=tyres,
                speed_trap_kph=float(speed_raw) if speed_raw is not None else None,
                series_extra=WECExtra(
                    virtual_energy_pct=float(energy_raw) if energy_raw is not None else None,
                    driver_stint_time_ms=parse_lap_time_ms(item.get("driver_stint_ms")),
                    category_homologation=str(homolog_raw) if homolog_raw else None,
                ),
            )
            sortable.append((pos, entry))

        sortable.sort(key=lambda pair: pair[0])
        competitors = recalculate_class_positions([pair[1] for pair in sortable])
        if competitors and competitors[0].gap_to_leader.type != GapType.LEADER:
            competitors[0] = competitors[0].model_copy(
                update={
                    "gap_to_leader": GapValue(type=GapType.LEADER),
                    "interval": GapValue(type=GapType.LEADER),
                }
            )

        competitors, best_sectors = apply_computed_segment_statuses(competitors)
        session_id_val = session_raw.get("session_id") or f"{event_id}-{session_type.value.lower()}"
        session_name_val = session_raw.get("name") or f"{event_name} - {session_type.value.title()}"

        session_state = SessionState(
            session_id=str(session_id_val),
            name=str(session_name_val),
            type=session_type,
            timing_format=timing_format,
            status=track_status,
            time_remaining_ms=time_remaining_ms,
            elapsed_ms=elapsed_ms,
            current_lap=current_lap,
            total_laps=total_laps,
            overall_best_lap_ms=compute_overall_best_lap(competitors),
            overall_best_sectors_ms=best_sectors,
        )

        return LiveTimingSnapshot(
            series_id=self.series_id,
            event_id=event_id,
            event_name=event_name,
            venue=venue,
            timestamp_ms=now_ms,
            sequence=self._sequence,
            session=session_state,
            weather=parse_standard_weather(raw_payload.get("weather")),
            competitors=competitors,
            race_control=parse_standard_race_control(
                raw_payload.get("race_control"),
                id_prefix="rc-wec",
                fallback_ms=now_ms,
            ),
            feed_health=self.health.to_feed_health(now_ms=now_ms),
        )


class WECAdapter(AlKamelAdapter):
    """FIA World Endurance Championship adapter built on Al Kamel timing."""

    series_id = SeriesId.WEC
