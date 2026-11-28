"""NASCAR live timing JSON polling adapter with imperial-to-metric unit normalization."""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from typing import Any

import httpx

from mstint.adapters.base import PollingAdapter
from mstint.adapters.resilience import BackoffPolicy
from mstint.replay.recorder import SessionRecorder
from mstint.schema.enums import (
    CompetitorStatus,
    CompetitorType,
    DriverRole,
    FlagSeverity,
    GapType,
    SeriesId,
    SessionType,
    SurfaceType,
    TimingFormat,
    TrackStatus,
    TyreCompound,
)
from mstint.schema.helpers import (
    compute_overall_best_lap,
    fahrenheit_to_celsius,
    mph_to_kph,
    normalize_country_code,
    normalize_hex_color,
    recalculate_class_positions,
)
from mstint.schema.models import (
    CompetitorEntry,
    DriverInfo,
    GapValue,
    LiveTimingSnapshot,
    NASCARExtra,
    PitInfo,
    RaceControlMessage,
    SessionState,
    StageInfo,
    TyreStintInfo,
    VenueInfo,
    WeatherState,
)

_NASCAR_FLAG_MAP: dict[int, TrackStatus] = {
    1: TrackStatus.GREEN,
    2: TrackStatus.CAUTION,
    3: TrackStatus.RED,
    4: TrackStatus.CHECKERED,
    5: TrackStatus.FINISHED,
    8: TrackStatus.YELLOW,
    9: TrackStatus.SCHEDULED,
}

_NASCAR_SERIES_CLASS_MAP: dict[int, str] = {
    1: "CUP",
    2: "XFINITY",
    3: "TRUCKS",
}

_MANUFACTURER_COLOR_MAP: dict[str, str] = {
    "CHEVROLET": "#FACC15",
    "FORD": "#2563EB",
    "TOYOTA": "#DC2626",
}

_MILES_TO_METERS = 1609.344


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "driver"


def _short_code(name: str, entry_number: str) -> str:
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


def _parse_nascar_gap(raw_delta: Any) -> GapValue:
    if raw_delta is None or raw_delta == "":
        return GapValue(type=GapType.NONE)
    if isinstance(raw_delta, str):
        cleaned = raw_delta.strip().upper()
        if cleaned in {"-", "--", "LEADER"}:
            return GapValue(type=GapType.NONE)
        if cleaned.endswith("L"):
            num = cleaned[:-1].lstrip("+- ")
            if num.isdigit() and int(num) >= 1:
                return GapValue(type=GapType.LAPS, laps_down=int(num))
        raw_delta = float(cleaned.lstrip("+"))

    val = float(raw_delta)
    if val < 0:
        laps = max(1, round(abs(val)))
        return GapValue(type=GapType.LAPS, laps_down=laps)
    return GapValue(type=GapType.TIME, time_ms=round(val * 1000))


class NASCARAdapter(PollingAdapter):
    """Polling adapter for NASCAR live-feed JSON endpoints."""

    series_id = SeriesId.NASCAR

    def __init__(
        self,
        *,
        endpoint_url: str = "https://cf.nascar.com/live/feeds/live-feed.json",
        poll_interval_sec: float = 3.0,
        request_timeout_sec: float = 10.0,
        min_poll_interval_sec: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        adapter_name: str = "nascar-live-poll",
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
        """Transform a NASCAR live-feed JSON document into a validated LiveTimingSnapshot."""
        self._sequence += 1
        now_ms = (
            int(raw_payload["timestamp_ms"])
            if raw_payload.get("timestamp_ms") is not None
            else (time.time_ns() // 1_000_000)
        )

        race_id = raw_payload.get("race_id") or "live"
        event_id = f"nascar-{race_id}"
        event_name = str(
            raw_payload.get("run_name") or raw_payload.get("race_name") or "NASCAR Race"
        )
        track_name = str(raw_payload.get("track_name") or "NASCAR Speedway")
        track_length_miles = raw_payload.get("track_length")
        length_meters = (
            round(float(track_length_miles) * _MILES_TO_METERS)
            if track_length_miles not in (None, 0, "")
            else None
        )
        surface_raw = str(raw_payload.get("track_surface") or "OVAL").upper()
        surface = (
            SurfaceType.ROAD_COURSE
            if hasattr(SurfaceType, "ROAD_COURSE") and "ROAD" in surface_raw
            else SurfaceType.ASPHALT
            if "ROAD" in surface_raw or "STREET" in surface_raw
            else SurfaceType.OVAL
        )

        venue = VenueInfo(
            name=track_name,
            country_code=normalize_country_code(raw_payload.get("country_code")) or "US",
            city=str(raw_payload["city"]) if raw_payload.get("city") else None,
            length_meters=length_meters,
            surface=surface,
        )

        run_type = int(raw_payload.get("run_type") or 3)
        session_type = (
            SessionType.PRACTICE
            if run_type == 1
            else SessionType.QUALIFYING
            if run_type == 2
            else SessionType.RACE
        )
        flag_state = int(raw_payload.get("flag_state") or 1)
        status = _NASCAR_FLAG_MAP.get(flag_state, TrackStatus.GREEN)

        current_lap = (
            int(raw_payload["lap_number"]) if raw_payload.get("lap_number") is not None else None
        )
        total_laps = (
            int(raw_payload["laps_in_race"])
            if raw_payload.get("laps_in_race") is not None
            else None
        )
        elapsed_sec = raw_payload.get("elapsed_time")
        elapsed_ms = round(float(elapsed_sec) * 1000) if elapsed_sec is not None else None

        stage_raw = raw_payload.get("stage")
        stage_info: StageInfo | None = None
        if isinstance(stage_raw, Mapping):
            stage_num = int(stage_raw.get("stage_num") or 1)
            total_stages = int(stage_raw.get("total_stages") or 3)
            end_lap = (
                int(stage_raw["finish_at_lap"])
                if stage_raw.get("finish_at_lap") is not None
                else None
            )
            is_overtime = bool(raw_payload.get("is_overtime")) or (
                current_lap is not None and total_laps is not None and current_lap > total_laps
            )
            stage_info = StageInfo(
                number=stage_num,
                name=f"Stage {stage_num}",
                total_stages=total_stages,
                end_lap=end_lap,
                is_overtime=is_overtime,
            )

        series_code = int(raw_payload.get("series_id") or 1)
        vehicle_class = _NASCAR_SERIES_CLASS_MAP.get(series_code, "CUP")

        raw_vehicles = raw_payload.get("vehicles") or []
        sortable: list[tuple[int, CompetitorEntry]] = []
        for idx, veh in enumerate(raw_vehicles, start=1):
            if not isinstance(veh, Mapping):
                continue
            pos = max(1, int(veh.get("running_position") or idx))
            number = str(veh.get("vehicle_number") or idx)
            driver_obj = veh.get("driver", {}) if isinstance(veh.get("driver"), Mapping) else {}
            driver_name = str(driver_obj.get("full_name") or f"Driver #{number}")
            country = normalize_country_code(driver_obj.get("country")) or "US"
            manufacturer = (
                str(veh["vehicle_manufacturer"]) if veh.get("vehicle_manufacturer") else None
            )
            team_name = str(
                veh.get("team_name") or veh.get("sponsor_name") or "NASCAR Team"
            )
            default_color = _MANUFACTURER_COLOR_MAP.get(
                (manufacturer or "").upper(), "#64748B"
            )
            team_color = normalize_hex_color(veh.get("team_color"), default=default_color)

            veh_status_code = int(veh.get("status") or 1)
            in_pit = bool(veh.get("in_pit", False))
            if veh_status_code == 4:
                comp_status = CompetitorStatus.DNF
                in_pit = False
            elif veh_status_code == 3:
                comp_status = CompetitorStatus.GARAGE
                in_pit = False
            elif veh_status_code == 5:
                comp_status = CompetitorStatus.FINISHED
                in_pit = False
            elif in_pit or veh_status_code == 2:
                comp_status = CompetitorStatus.IN_PIT
                in_pit = True
            else:
                comp_status = CompetitorStatus.RUNNING

            last_lap_sec = veh.get("last_lap_time")
            best_lap_sec = veh.get("best_lap_time")
            last_lap_ms = (
                round(float(last_lap_sec) * 1000)
                if last_lap_sec is not None and float(last_lap_sec) > 0
                else None
            )
            best_lap_ms = (
                round(float(best_lap_sec) * 1000)
                if best_lap_sec is not None and float(best_lap_sec) > 0
                else None
            )

            speed_mph = veh.get("last_lap_speed")
            speed_kph = (
                mph_to_kph(float(speed_mph))
                if speed_mph is not None and float(speed_mph) >= 0
                else None
            )

            gap = GapValue(type=GapType.LEADER) if pos == 1 else _parse_nascar_gap(veh.get("delta"))
            raw_interval = (
                veh.get("interval") if veh.get("interval") is not None else veh.get("delta")
            )
            interval = (
                GapValue(type=GapType.LEADER) if pos == 1 else _parse_nascar_gap(raw_interval)
            )

            pit_stops_raw = veh.get("pit_stops")
            stops_count = (
                len(pit_stops_raw)
                if isinstance(pit_stops_raw, list)
                else int(pit_stops_raw or 0)
            )

            laps_led_raw = veh.get("laps_led")
            if isinstance(laps_led_raw, list):
                laps_led = sum(
                    max(0, int(stint.get("end_lap", 0)) - int(stint.get("start_lap", 0)) + 1)
                    for stint in laps_led_raw
                    if isinstance(stint, Mapping)
                )
                times_led = len(laps_led_raw)
            else:
                laps_led = int(laps_led_raw or 0)
                times_led = int(veh.get("times_led") or 0)

            entry = CompetitorEntry(
                id=f"car-{number}",
                entry_number=number,
                competitor_type=CompetitorType.CAR,
                drivers=[
                    DriverInfo(
                        id=_slugify(driver_name),
                        name=driver_name,
                        short_name=_short_code(driver_name, number),
                        country_code=country,
                        role=DriverRole.PRIMARY,
                        is_active=True,
                    )
                ],
                active_driver_name=driver_name,
                team_name=team_name,
                team_color=team_color,
                manufacturer=manufacturer,
                vehicle_class=vehicle_class,
                position=pos,
                class_position=pos,
                grid_position=(
                    int(veh["starting_position"])
                    if veh.get("starting_position") is not None
                    else None
                ),
                status=comp_status,
                gap_to_leader=gap,
                interval=interval,
                laps_completed=int(veh.get("laps_completed") or 0),
                last_lap_ms=last_lap_ms,
                best_lap_ms=best_lap_ms,
                pit=PitInfo(in_pit=in_pit, stops=stops_count),
                tyres=TyreStintInfo(compound=TyreCompound.SLICK),
                speed_trap_kph=speed_kph,
                series_extra=NASCARExtra(
                    laps_led=laps_led,
                    times_led=times_led,
                    stage1_points=int(veh.get("stage_1_points") or 0),
                    stage2_points=int(veh.get("stage_2_points") or 0),
                    free_pass_eligible=bool(veh.get("is_free_pass", False)),
                    playoff_contender=bool(veh.get("is_playoff", False)),
                ),
            )
            sortable.append((pos, entry))

        sortable.sort(key=lambda item: item[0])
        competitors = recalculate_class_positions([item[1] for item in sortable])
        if competitors and competitors[0].gap_to_leader.type != GapType.LEADER:
            competitors[0] = competitors[0].model_copy(
                update={
                    "gap_to_leader": GapValue(type=GapType.LEADER),
                    "interval": GapValue(type=GapType.LEADER),
                }
            )

        weather_raw = raw_payload.get("weather")
        weather: WeatherState | None = None
        if isinstance(weather_raw, Mapping) and weather_raw:
            air_f = weather_raw.get("temp_f")
            track_f = weather_raw.get("track_temp_f")
            wind_mph = weather_raw.get("wind_mph")
            rainfall = bool(weather_raw.get("raining", False))
            weather = WeatherState(
                air_temp_c=fahrenheit_to_celsius(float(air_f)) if air_f is not None else None,
                track_temp_c=fahrenheit_to_celsius(float(track_f)) if track_f is not None else None,
                humidity_pct=(
                    float(weather_raw["humidity"])
                    if weather_raw.get("humidity") is not None
                    else None
                ),
                wind_speed_kph=(
                    mph_to_kph(float(wind_mph)) if wind_mph is not None else None
                ),
                rainfall=rainfall,
                condition="WET" if rainfall else "DRY",
            )

        race_control: list[RaceControlMessage] = []
        if status == TrackStatus.CAUTION:
            race_control.append(
                RaceControlMessage(
                    id=f"rc-nascar-flag-{self._sequence}",
                    timestamp_ms=now_ms,
                    category="CAUTION",
                    severity=FlagSeverity.YELLOW,
                    message=str(raw_payload.get("flag_reason") or "CAUTION ON TRACK"),
                    lap=current_lap,
                    entry_numbers=[],
                )
            )

        session_state = SessionState(
            session_id=f"{event_id}-{session_type.value.lower()}",
            name=f"{event_name} - {session_type.value.title()}",
            type=session_type,
            timing_format=TimingFormat.CIRCUIT_STAGE,
            status=status,
            elapsed_ms=elapsed_ms,
            current_lap=current_lap,
            total_laps=total_laps,
            stage=stage_info,
            overall_best_lap_ms=compute_overall_best_lap(competitors),
        )

        return LiveTimingSnapshot(
            series_id=SeriesId.NASCAR,
            event_id=event_id,
            event_name=event_name,
            venue=venue,
            timestamp_ms=now_ms,
            sequence=self._sequence,
            session=session_state,
            weather=weather,
            competitors=competitors,
            race_control=race_control,
            feed_health=self.health.to_feed_health(now_ms=now_ms),
        )
