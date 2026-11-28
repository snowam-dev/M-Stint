"""MotoGP live timing adapter supporting 4 sectors, dual tyres, and Long Lap penalties."""

from __future__ import annotations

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
    MotoGPExtra,
    PitInfo,
    SegmentTime,
    SessionState,
    TyreStintInfo,
    VenueInfo,
)

_MOTOGP_FLAG_MAP: dict[str, TrackStatus] = {
    "GREEN": TrackStatus.GREEN,
    "YELLOW": TrackStatus.YELLOW,
    "RED": TrackStatus.RED,
    "CHECKERED": TrackStatus.CHECKERED,
    "FINISHED": TrackStatus.FINISHED,
}

_MOTOGP_STATUS_MAP: dict[str, CompetitorStatus] = {
    "RUN": CompetitorStatus.RUNNING,
    "RUNNING": CompetitorStatus.RUNNING,
    "PIT": CompetitorStatus.IN_PIT,
    "IN_PIT": CompetitorStatus.IN_PIT,
    "CR": CompetitorStatus.CRASHED,
    "CRASH": CompetitorStatus.CRASHED,
    "CRASHED": CompetitorStatus.CRASHED,
    "OUT": CompetitorStatus.DNF,
    "DNF": CompetitorStatus.DNF,
    "DNS": CompetitorStatus.DNS,
    "FIN": CompetitorStatus.FINISHED,
    "FINISHED": CompetitorStatus.FINISHED,
}

_MOTOGP_TYRE_MAP: dict[str, TyreCompound] = {
    "S": TyreCompound.SOFT,
    "SOFT": TyreCompound.SOFT,
    "M": TyreCompound.MEDIUM,
    "MEDIUM": TyreCompound.MEDIUM,
    "H": TyreCompound.HARD,
    "HARD": TyreCompound.HARD,
    "W": TyreCompound.WET,
    "WET": TyreCompound.WET,
}


def _parse_gap(raw_gap: Any, raw_laps: Any = None) -> GapValue:
    if raw_laps is not None and int(raw_laps) >= 1:
        return GapValue(type=GapType.LAPS, laps_down=int(raw_laps))
    if raw_gap is None:
        return GapValue(type=GapType.NONE)
    if isinstance(raw_gap, int):
        return GapValue(type=GapType.TIME, time_ms=max(0, raw_gap))
    text = str(raw_gap).strip()
    if not text or text in {"-", "--", "LEADER"}:
        return GapValue(type=GapType.NONE)
    if text.upper().endswith("L"):
        num = text[:-1].strip()
        if num.isdigit() and int(num) >= 1:
            return GapValue(type=GapType.LAPS, laps_down=int(num))
    ms = parse_lap_time_ms(text)
    if ms is None:
        return GapValue(type=GapType.NONE)
    return GapValue(type=GapType.TIME, time_ms=ms)


class MotoGPAdapter(PollingAdapter):
    """Dorna MotoGP live timing adapter normalizing T1-T4 sectors and front/rear compounds."""

    series_id = SeriesId.MOTOGP

    def __init__(
        self,
        *,
        endpoint_url: str = "https://api.motogp.pulselive.com/motogp/v1/timing-gateway/livetiming",
        poll_interval_sec: float = 2.0,
        request_timeout_sec: float = 10.0,
        min_poll_interval_sec: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        adapter_name: str = "dorna-motogp",
        backoff: BackoffPolicy | None = None,
        recorder: SessionRecorder | None = None,
    ) -> None:
        super().__init__(
            endpoint_url=endpoint_url,
            poll_interval_sec=poll_interval_sec,
            request_timeout_sec=request_timeout_sec,
            min_poll_interval_sec=min_poll_interval_sec,
            transport=transport,
            adapter_name=adapter_name,
            backoff=backoff,
            recorder=recorder,
        )
        self._sequence = 0

    async def normalize(self, raw_payload: Mapping[str, Any]) -> LiveTimingSnapshot:
        """Transform a MotoGP live timing JSON payload into a LiveTimingSnapshot."""
        self._sequence += 1
        ts_raw = raw_payload.get("timestamp_ms")
        now_ms = int(ts_raw) if ts_raw is not None else (time.time_ns() // 1_000_000)

        raw_head = raw_payload.get("head")
        head = raw_head if isinstance(raw_head, Mapping) else {}
        event_id = str(head.get("event_id") or "motogp-live")
        event_name = str(head.get("event_name") or "MotoGP Grand Prix")
        country_code = normalize_country_code(head.get("country_code")) or "IT"
        len_raw = head.get("length_meters")
        venue = VenueInfo(
            name=str(head.get("circuit_name") or "MotoGP Circuit"),
            country_code=country_code,
            city=str(head["city"]) if head.get("city") else None,
            length_meters=int(len_raw) if len_raw is not None else None,
            surface=SurfaceType.ASPHALT,
        )

        raw_type = str(head.get("session_type") or "RACE").upper()
        session_type = (
            SessionType(raw_type) if raw_type in SessionType.__members__ else SessionType.RACE
        )
        raw_status = str(head.get("status") or "GREEN").upper()
        track_status = _MOTOGP_FLAG_MAP.get(raw_status, TrackStatus.GREEN)
        tot_raw = head.get("total_laps")
        cur_raw = head.get("current_lap")
        total_laps = int(tot_raw) if tot_raw is not None else None
        current_lap = int(cur_raw) if cur_raw is not None else None
        if current_lap is not None and total_laps is not None and current_lap > total_laps:
            current_lap = total_laps

        raw_riders = raw_payload.get("riders") or []
        sortable: list[tuple[int, CompetitorEntry]] = []

        for idx, item in enumerate(raw_riders, start=1):
            if not isinstance(item, Mapping):
                continue
            pos = max(1, int(item.get("pos") or idx))
            number = str(item.get("rider_number") or idx)
            rider_name = str(item.get("rider_name") or f"Rider #{number}")
            rider_country = normalize_country_code(item.get("country")) or country_code
            status_key = str(item.get("status") or "RUNNING").upper()
            comp_status = _MOTOGP_STATUS_MAP.get(status_key, CompetitorStatus.RUNNING)
            in_pit = comp_status == CompetitorStatus.IN_PIT

            gap = (
                GapValue(type=GapType.LEADER)
                if pos == 1
                else _parse_gap(item.get("gap_first"), item.get("laps_down"))
            )
            interval = (
                GapValue(type=GapType.LEADER)
                if pos == 1
                else _parse_gap(item.get("gap_prev"), item.get("laps_down"))
            )

            sectors: list[SegmentTime] = []
            raw_sectors = item.get("sectors") or {}
            for sec_idx in (1, 2, 3, 4):
                raw_sec = (
                    raw_sectors.get(f"t{sec_idx}")
                    if isinstance(raw_sectors, Mapping)
                    else None
                )
                sec_ms = parse_lap_time_ms(raw_sec)
                if sec_ms is not None and sec_ms <= 0:
                    sec_ms = None
                sectors.append(
                    SegmentTime(
                        index=sec_idx,
                        label=f"T{sec_idx}",
                        time_ms=sec_ms,
                        status=SegmentStatus.NONE,
                    )
                )

            front_comp = _MOTOGP_TYRE_MAP.get(
                str(item.get("front_tyre") or "UNKNOWN").upper(),
                TyreCompound.UNKNOWN,
            )
            rear_comp = _MOTOGP_TYRE_MAP.get(
                str(item.get("rear_tyre") or "UNKNOWN").upper(),
                TyreCompound.UNKNOWN,
            )
            primary_comp = rear_comp if rear_comp != TyreCompound.UNKNOWN else front_comp
            tyre_age = item.get("tyre_age_laps")

            last_lap_ms = parse_lap_time_ms(item.get("last_lap"))
            best_lap_ms = parse_lap_time_ms(item.get("best_lap"))
            speed_raw = item.get("top_speed_kph")

            entry = CompetitorEntry(
                id=f"bike-{number}",
                entry_number=number,
                competitor_type=CompetitorType.MOTORCYCLE,
                drivers=[
                    DriverInfo(
                        id=slugify_id(rider_name, default="rider"),
                        name=rider_name,
                        short_name=short_driver_code(item.get("tla"), rider_name, number),
                        country_code=rider_country,
                        role=DriverRole.PRIMARY,
                        is_active=True,
                    )
                ],
                active_driver_name=rider_name,
                team_name=str(item.get("team") or "MotoGP Team"),
                team_color=normalize_hex_color(item.get("team_color"), default="#CC0000"),
                manufacturer=str(item["bike"]) if item.get("bike") else None,
                vehicle_class=str(head.get("category") or "MOTOGP").upper(),
                position=pos,
                class_position=pos,
                grid_position=int(item["grid"]) if item.get("grid") is not None else None,
                status=comp_status,
                gap_to_leader=gap,
                interval=interval,
                laps_completed=int(item.get("laps") or 0),
                last_lap_ms=last_lap_ms if last_lap_ms and last_lap_ms > 0 else None,
                best_lap_ms=best_lap_ms if best_lap_ms and best_lap_ms > 0 else None,
                sectors=sectors,
                pit=PitInfo(in_pit=in_pit, stops=int(item.get("pit_stops") or 0)),
                tyres=TyreStintInfo(
                    compound=primary_comp,
                    front_compound=front_comp,
                    rear_compound=rear_comp,
                    age_laps=int(tyre_age) if tyre_age is not None else None,
                ),
                speed_trap_kph=float(speed_raw) if speed_raw is not None else None,
                series_extra=MotoGPExtra(
                    long_lap_penalties_pending=int(item.get("long_lap_pending") or 0),
                    long_lap_penalties_served=int(item.get("long_lap_served") or 0),
                    engine_map=str(item["engine_map"]) if item.get("engine_map") else None,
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
        session_id_val = head.get("session_id") or f"{event_id}-{session_type.value.lower()}"
        session_name_val = (
            head.get("session_name") or f"{event_name} - {session_type.value.title()}"
        )

        session_state = SessionState(
            session_id=str(session_id_val),
            name=str(session_name_val),
            type=session_type,
            timing_format=(
                TimingFormat.CIRCUIT_LAP
                if session_type in (SessionType.RACE, SessionType.SPRINT)
                else TimingFormat.CIRCUIT_TIMED
            ),
            status=track_status,
            time_remaining_ms=parse_lap_time_ms(head.get("remaining_ms")),
            elapsed_ms=parse_lap_time_ms(head.get("elapsed_ms")),
            current_lap=current_lap,
            total_laps=total_laps,
            overall_best_lap_ms=compute_overall_best_lap(competitors),
            overall_best_sectors_ms=best_sectors,
        )

        return LiveTimingSnapshot(
            series_id=SeriesId.MOTOGP,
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
                id_prefix="rc-mgp",
                fallback_ms=now_ms,
            ),
            feed_health=self.health.to_feed_health(now_ms=now_ms),
        )
