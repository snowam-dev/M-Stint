"""FIA World Rally Championship (WRC) stage timing and overall standings adapter."""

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
    PitInfo,
    SegmentTime,
    SessionState,
    StageInfo,
    TyreStintInfo,
    VenueInfo,
    WRCExtra,
)

_WRC_STATUS_MAP: dict[str, TrackStatus] = {
    "RUNNING": TrackStatus.GREEN,
    "GREEN": TrackStatus.GREEN,
    "INTERRUPTED": TrackStatus.RED,
    "RED": TrackStatus.RED,
    "SUSPENDED": TrackStatus.SUSPENDED,
    "FINISHED": TrackStatus.FINISHED,
    "COMPLETED": TrackStatus.FINISHED,
    "SCHEDULED": TrackStatus.SCHEDULED,
}

_WRC_CREW_STATUS_MAP: dict[str, CompetitorStatus] = {
    "ON_STAGE": CompetitorStatus.ON_STAGE,
    "RUNNING": CompetitorStatus.ON_STAGE,
    "FINISHED": CompetitorStatus.STAGE_FINISHED,
    "STAGE_FINISHED": CompetitorStatus.STAGE_FINISHED,
    "NOT_STARTED": CompetitorStatus.NOT_STARTED,
    "WAIT": CompetitorStatus.NOT_STARTED,
    "RETIRED": CompetitorStatus.DNF,
    "DNF": CompetitorStatus.DNF,
    "DNS": CompetitorStatus.DNS,
}

_WRC_TYRE_MAP: dict[str, TyreCompound] = {
    "GRAVEL_SOFT": TyreCompound.GRAVEL_SOFT,
    "GRAVEL_HARD": TyreCompound.GRAVEL_HARD,
    "TARMAC_SOFT": TyreCompound.TARMAC_SOFT,
    "TARMAC_HARD": TyreCompound.TARMAC_HARD,
    "SNOW": TyreCompound.SNOW,
}


class WRCAdapter(PollingAdapter):
    """WRC live stage timing adapter mapping point-to-point splits and rally overall gaps."""

    series_id = SeriesId.WRC

    def __init__(
        self,
        *,
        endpoint_url: str = "https://api.wrc.com/content/result/stageTimes",
        poll_interval_sec: float = 4.0,
        request_timeout_sec: float = 10.0,
        min_poll_interval_sec: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        adapter_name: str = "wrc-live-timing",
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
        """Transform a WRC stage timing + rally standings JSON payload into LiveTimingSnapshot."""
        self._sequence += 1
        ts_raw = raw_payload.get("timestamp_ms")
        now_ms = int(ts_raw) if ts_raw is not None else (time.time_ns() // 1_000_000)

        raw_rally = raw_payload.get("rally")
        rally = raw_rally if isinstance(raw_rally, Mapping) else {}
        raw_stage = raw_payload.get("stage")
        stage_raw = raw_stage if isinstance(raw_stage, Mapping) else {}

        event_id = str(rally.get("event_id") or "wrc-live")
        event_name = str(rally.get("name") or "FIA WRC Rally")
        country_code = normalize_country_code(rally.get("country_code")) or "FI"
        surface_raw = str(rally.get("surface") or "GRAVEL").upper()
        surface = (
            SurfaceType(surface_raw)
            if surface_raw in SurfaceType.__members__
            else SurfaceType.GRAVEL
        )
        dist_m = stage_raw.get("distance_meters")
        dist_km = stage_raw.get("distance_km")
        distance_meters = (
            int(dist_m)
            if dist_m is not None
            else round(float(dist_km) * 1000)
            if dist_km is not None
            else None
        )
        venue = VenueInfo(
            name=str(rally.get("location") or event_name),
            country_code=country_code,
            city=str(rally["city"]) if rally.get("city") else None,
            length_meters=distance_meters,
            surface=surface,
        )

        stage_num = max(1, int(stage_raw.get("number") or 1))
        stage_name = str(stage_raw.get("name") or f"SS{stage_num}")
        tot_stages = stage_raw.get("total_stages")
        stage_info = StageInfo(
            number=stage_num,
            name=stage_name,
            total_stages=int(tot_stages) if tot_stages is not None else None,
            distance_meters=distance_meters,
            is_power_stage=bool(stage_raw.get("is_power_stage", False)),
        )
        raw_stage_status = str(stage_raw.get("status") or "GREEN").upper()
        track_status = _WRC_STATUS_MAP.get(raw_stage_status, TrackStatus.GREEN)

        raw_crews = raw_payload.get("crews") or []
        sortable: list[tuple[int, CompetitorEntry]] = []

        for idx, item in enumerate(raw_crews, start=1):
            if not isinstance(item, Mapping):
                continue
            pos = max(1, int(item.get("overall_pos") or idx))
            number = str(item.get("car_number") or idx)
            driver_name = str(item.get("driver") or f"Driver #{number}")
            driver_country = normalize_country_code(item.get("driver_country")) or country_code

            drivers = [
                DriverInfo(
                    id=slugify_id(driver_name, default="crew"),
                    name=driver_name,
                    short_name=short_driver_code(item.get("tla"), driver_name, number),
                    country_code=driver_country,
                    role=DriverRole.PRIMARY,
                    is_active=True,
                    rating=str(item["priority"]).upper() if item.get("priority") else None,
                )
            ]
            if codriver_name := item.get("codriver"):
                codrv_country = (
                    normalize_country_code(item.get("codriver_country")) or driver_country
                )
                drivers.append(
                    DriverInfo(
                        id=slugify_id(str(codriver_name), default="codriver"),
                        name=str(codriver_name),
                        short_name=short_driver_code(None, str(codriver_name), number),
                        country_code=codrv_country,
                        role=DriverRole.CODRIVER,
                        is_active=True,
                    )
                )

            crew_status = _WRC_CREW_STATUS_MAP.get(
                str(item.get("status") or "NOT_STARTED").upper(),
                CompetitorStatus.NOT_STARTED,
            )

            overall_gap_ms = parse_lap_time_ms(item.get("overall_gap"))
            interval_ms = parse_lap_time_ms(item.get("overall_diff_prev"))
            gap = (
                GapValue(type=GapType.LEADER)
                if pos == 1
                else GapValue(type=GapType.TIME, time_ms=overall_gap_ms)
                if overall_gap_ms is not None
                else GapValue(type=GapType.NONE)
            )
            interval = (
                GapValue(type=GapType.LEADER)
                if pos == 1
                else GapValue(type=GapType.TIME, time_ms=interval_ms)
                if interval_ms is not None
                else GapValue(type=GapType.NONE)
            )

            raw_splits = item.get("splits") or []
            sectors: list[SegmentTime] = []
            has_stage_finish = item.get("stage_time") is not None
            for split_idx, split_val in enumerate(raw_splits, start=1):
                split_ms = parse_lap_time_ms(split_val)
                if split_ms is not None and split_ms <= 0:
                    split_ms = None
                is_final = split_idx == len(raw_splits) and has_stage_finish
                label = "Finish" if is_final else f"Split {split_idx}"
                sectors.append(
                    SegmentTime(
                        index=split_idx,
                        label=label,
                        time_ms=split_ms,
                        is_cumulative=True,
                        status=SegmentStatus.NONE,
                    )
                )

            stage_time_ms = parse_lap_time_ms(item.get("stage_time"))
            overall_time_ms = parse_lap_time_ms(item.get("overall_time"))
            penalty_ms = parse_lap_time_ms(item.get("penalty_ms")) or 0
            tyre_key = str(item.get("tyre_compound") or "UNKNOWN").upper()
            road_order_raw = item.get("road_order")
            stage_pos_raw = item.get("stage_pos")
            speed_raw = item.get("top_speed_kph")

            entry = CompetitorEntry(
                id=f"crew-{number}",
                entry_number=number,
                competitor_type=CompetitorType.RALLY_CREW,
                drivers=drivers,
                active_driver_name=driver_name,
                team_name=str(item.get("team") or "WRC Team"),
                team_color=normalize_hex_color(item.get("team_color"), default="#F97316"),
                manufacturer=str(item["manufacturer"]) if item.get("manufacturer") else None,
                vehicle_class=str(item.get("class") or "RALLY1").upper(),
                position=pos,
                class_position=max(1, int(item.get("class_pos") or pos)),
                grid_position=int(road_order_raw) if road_order_raw is not None else None,
                status=crew_status,
                gap_to_leader=gap,
                interval=interval,
                laps_completed=int(item.get("stages_completed") or 0),
                last_lap_ms=stage_time_ms if stage_time_ms and stage_time_ms > 0 else None,
                best_lap_ms=stage_time_ms if stage_time_ms and stage_time_ms > 0 else None,
                total_time_ms=overall_time_ms,
                penalty_time_ms=penalty_ms,
                sectors=sectors,
                pit=PitInfo(in_pit=False, stops=0),
                tyres=TyreStintInfo(
                    compound=_WRC_TYRE_MAP.get(tyre_key, TyreCompound.UNKNOWN),
                ),
                speed_trap_kph=float(speed_raw) if speed_raw is not None else None,
                series_extra=WRCExtra(
                    rally_overall_time_ms=overall_time_ms,
                    rally_gap_to_leader_ms=0 if pos == 1 else overall_gap_ms,
                    stage_time_ms=stage_time_ms,
                    stage_position=int(stage_pos_raw) if stage_pos_raw is not None else None,
                    super_rally=bool(item.get("super_rally", False)),
                    road_position=int(road_order_raw) if road_order_raw is not None else None,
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

        competitors, best_splits = apply_computed_segment_statuses(competitors)

        session_state = SessionState(
            session_id=str(stage_raw.get("session_id") or f"{event_id}-ss{stage_num}"),
            name=f"SS{stage_num} {stage_name}",
            type=SessionType.STAGE,
            timing_format=TimingFormat.RALLY_STAGE,
            status=track_status,
            elapsed_ms=parse_lap_time_ms(stage_raw.get("elapsed_ms")),
            stage=stage_info,
            overall_best_lap_ms=compute_overall_best_lap(competitors),
            overall_best_sectors_ms=best_splits,
        )

        return LiveTimingSnapshot(
            series_id=SeriesId.WRC,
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
                id_prefix="rc-wrc",
                fallback_ms=now_ms,
            ),
            feed_health=self.health.to_feed_health(now_ms=now_ms),
        )
