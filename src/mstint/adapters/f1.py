"""Formula 1 SignalR live timing adapter with .z decompression and patch merging."""

from __future__ import annotations

import json
import re
import time
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Any
from urllib.parse import urlencode

import httpx
import websockets.asyncio.client as ws_client

from mstint.adapters.base import SeriesAdapter
from mstint.adapters.resilience import BackoffPolicy
from mstint.adapters.state import decompress_zlib_stream, deep_merge_patch
from mstint.replay.recorder import SessionRecorder
from mstint.schema.enums import (
    CompetitorStatus,
    CompetitorType,
    DriverRole,
    FlagSeverity,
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
    compute_overall_best_sectors,
    normalize_country_code,
    normalize_hex_color,
    parse_lap_time_ms,
    recalculate_class_positions,
)
from mstint.schema.models import (
    CompetitorEntry,
    CompetitorTelemetry,
    DriverInfo,
    F1Extra,
    GapValue,
    LiveTimingSnapshot,
    PitInfo,
    RaceControlMessage,
    SegmentTime,
    SeriesExtra,
    SessionState,
    TyreStintInfo,
    VenueInfo,
    WeatherState,
)

F1_SIGNALR_TOPICS: tuple[str, ...] = (
    "Heartbeat",
    "SessionInfo",
    "SessionData",
    "TrackStatus",
    "WeatherData",
    "DriverList",
    "TimingData",
    "TimingAppData",
    "TimingStats",
    "RaceControlMessages",
    "LapCount",
    "CarData.z",
    "Position.z",
)

_F1_NEGOTIATE_URL = "https://livetiming.formula1.com/signalr/negotiate"
_F1_CONNECT_URL = "wss://livetiming.formula1.com/signalr/connect"
_LAPS_DOWN_RE = re.compile(r"^\+?(\d+)\s*L(?:AP|APS)?$", re.IGNORECASE)

_F1_TRACK_STATUS_MAP: dict[str, TrackStatus] = {
    "1": TrackStatus.GREEN,
    "2": TrackStatus.YELLOW,
    "4": TrackStatus.SC,
    "5": TrackStatus.RED,
    "6": TrackStatus.VSC,
    "7": TrackStatus.VSC,
}

_F1_COMPOUND_MAP: dict[str, TyreCompound] = {
    "SOFT": TyreCompound.SOFT,
    "MEDIUM": TyreCompound.MEDIUM,
    "HARD": TyreCompound.HARD,
    "PRIME": TyreCompound.PRIME,
    "OPTION": TyreCompound.OPTION,
    "INTERMEDIATE": TyreCompound.INTERMEDIATE,
    "WET": TyreCompound.WET,
    "HYPERSOFT": TyreCompound.SUPERSOFT,
    "ULTRASOFT": TyreCompound.SUPERSOFT,
    "SUPERSOFT": TyreCompound.SUPERSOFT,
}

_STREET_CIRCUITS = {
    "monaco",
    "monte carlo",
    "baku",
    "jeddah",
    "singapore",
    "miami",
    "las vegas",
    "albert park",
    "melbourne",
}

WsConnectFn = Callable[..., AbstractAsyncContextManager[Any]]


def _parse_iso_ms(value: str | None) -> int | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return round(dt.timestamp() * 1000)
    except ValueError:
        return None


def _to_indexed_items(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, Mapping):
        def _sort_key(pair: tuple[Any, Any]) -> tuple[int, str]:
            key = str(pair[0])
            return (0, f"{int(key):08d}") if key.isdigit() else (1, key)

        return [
            dict(val)
            for _, val in sorted(raw.items(), key=_sort_key)
            if isinstance(val, Mapping)
        ]
    return []


def _parse_f1_gap(raw_gap: Any) -> GapValue:
    if raw_gap is None:
        return GapValue(type=GapType.NONE)
    text = str(raw_gap).strip()
    if not text or text.upper().startswith("LAP"):
        return GapValue(type=GapType.NONE)

    laps_match = _LAPS_DOWN_RE.match(text)
    if laps_match:
        laps = int(laps_match.group(1))
        if laps >= 1:
            return GapValue(type=GapType.LAPS, laps_down=laps)
        return GapValue(type=GapType.NONE)

    try:
        ms = parse_lap_time_ms(text)
    except ValueError:
        return GapValue(type=GapType.NONE)
    if ms is None:
        return GapValue(type=GapType.NONE)
    return GapValue(type=GapType.TIME, time_ms=ms)


def _short_driver_code(tla: str | None, name: str, entry_number: str) -> str:
    if tla:
        cleaned = re.sub(r"[^A-Za-z0-9]", "", tla).upper()[:4]
        if len(cleaned) >= 2:
            return cleaned
    alpha = re.sub(r"[^A-Za-z]", "", name).upper()
    if len(alpha) >= 3:
        return alpha[:3]
    num_clean = re.sub(r"[^A-Za-z0-9]", "", entry_number).upper()
    return (num_clean + "XX")[:3]


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "driver"


class F1Adapter(SeriesAdapter):
    """FIA SignalR adapter supporting negotiation, .z decompression, and state merging."""

    series_id = SeriesId.F1
    vehicle_class = "F1"
    default_manufacturer: str | None = None
    default_event_title = "Formula 1 Grand Prix"
    default_adapter_name = "f1-signalr"

    def __init__(
        self,
        *,
        negotiate_url: str = _F1_NEGOTIATE_URL,
        ws_url: str = _F1_CONNECT_URL,
        topics: tuple[str, ...] = F1_SIGNALR_TOPICS,
        skip_negotiate: bool = False,
        http_transport: httpx.AsyncBaseTransport | None = None,
        ws_connect: WsConnectFn | None = None,
        adapter_name: str | None = None,
        backoff: BackoffPolicy | None = None,
        recorder: SessionRecorder | None = None,
    ) -> None:
        super().__init__(
            adapter_name=adapter_name or self.default_adapter_name,
            backoff=backoff,
            recorder=recorder,
        )
        self.negotiate_url = negotiate_url
        self.ws_url = ws_url
        self.topics = topics
        self.skip_negotiate = skip_negotiate
        self._http_transport = http_transport
        self._ws_connect = ws_connect or ws_client.connect

        self._ws_cm: AbstractAsyncContextManager[Any] | None = None
        self._ws: Any = None
        self._state: dict[str, Any] = {}
        self._sequence = 0
        self._last_upstream_ms: int | None = None

    def reset_state(self) -> None:
        """Clear accumulated F1 SignalR state (useful when switching sessions)."""
        self._state.clear()
        self._sequence = 0
        self._last_upstream_ms = None

    async def _negotiate(self) -> tuple[str, dict[str, str]]:
        connection_data = json.dumps([{"name": "Streaming"}])
        async with httpx.AsyncClient(
            timeout=10.0,
            transport=self._http_transport,
            headers={"User-Agent": "M-Stint/0.1"},
        ) as client:
            resp = await client.get(
                self.negotiate_url,
                params={"clientProtocol": "1.5", "connectionData": connection_data},
            )
            resp.raise_for_status()
            data = resp.json()
            token = data.get("ConnectionToken")
            if not token:
                raise ValueError("SignalR negotiate response missing ConnectionToken")

            headers: dict[str, str] = {}
            if resp.cookies:
                cookie_str = "; ".join(f"{k}={v}" for k, v in resp.cookies.items())
                headers["Cookie"] = cookie_str

            query = urlencode(
                {
                    "clientProtocol": "1.5",
                    "transport": "webSockets",
                    "connectionToken": token,
                    "connectionData": connection_data,
                }
            )
            sep = "&" if "?" in self.ws_url else "?"
            return f"{self.ws_url}{sep}{query}", headers

    async def connect(self) -> None:
        if self._ws is not None:
            return

        if self.skip_negotiate:
            target_url = self.ws_url
            headers: dict[str, str] = {}
        else:
            target_url, headers = await self._negotiate()

        connect_kwargs: dict[str, Any] = {}
        if headers:
            connect_kwargs["additional_headers"] = headers

        self._ws_cm = self._ws_connect(target_url, **connect_kwargs)
        self._ws = await self._ws_cm.__aenter__()

        subscribe_msg = json.dumps(
            {
                "H": "Streaming",
                "M": "Subscribe",
                "A": [list(self.topics)],
                "I": 1,
            }
        )
        await self._ws.send(subscribe_msg)

    async def disconnect(self) -> None:
        if self._ws_cm is not None:
            try:
                await self._ws_cm.__aexit__(None, None, None)
            finally:
                self._ws_cm = None
                self._ws = None

    async def iter_raw_messages(self) -> AsyncIterator[Mapping[str, Any]]:
        if self._ws is None:
            raise RuntimeError("F1Adapter must be connected before iterating messages")

        while True:
            raw_text = await self._ws.recv()
            if not raw_text:
                continue
            payload = json.loads(raw_text)
            if not isinstance(payload, dict) or not payload:
                continue
            yield payload

    def _merge_topic(self, topic: str, value: Any) -> None:
        base_topic = topic[:-2] if topic.endswith(".z") else topic
        decoded = value
        if topic.endswith(".z") and isinstance(value, str):
            decoded = decompress_zlib_stream(value)
        if isinstance(decoded, Mapping):
            existing = self._state.get(base_topic, {})
            self._state[base_topic] = deep_merge_patch(existing, decoded)
        else:
            self._state[base_topic] = decoded

    def apply_raw_frame(self, raw_payload: Mapping[str, Any]) -> None:
        """Merge a raw SignalR `R` snapshot, `M` patch list, or topic dict into internal state."""
        if isinstance(raw_payload.get("R"), Mapping):
            for topic, value in raw_payload["R"].items():
                self._merge_topic(str(topic), value)

        if isinstance(raw_payload.get("M"), list):
            for message in raw_payload["M"]:
                if not isinstance(message, Mapping):
                    continue
                args = message.get("A")
                if not isinstance(args, list) or len(args) < 2:
                    continue
                topic = str(args[0])
                patch = args[1]
                self._merge_topic(topic, patch)
                if len(args) >= 3 and isinstance(args[2], str):
                    parsed_ms = _parse_iso_ms(args[2])
                    if parsed_ms is not None:
                        self._last_upstream_ms = parsed_ms

        # Also support direct {topic: payload} frames for offline/test fixtures.
        reserved = {"C", "S", "G", "I", "M", "R", "H"}
        for key, value in raw_payload.items():
            if key not in reserved:
                self._merge_topic(str(key), value)

    async def normalize(self, raw_payload: Mapping[str, Any]) -> LiveTimingSnapshot:
        """Merge incoming F1 SignalR payload into state and return a LiveTimingSnapshot."""
        self.apply_raw_frame(raw_payload)
        self._sequence += 1
        return self._build_snapshot()

    def _parse_session_and_venue(self) -> tuple[str, str, VenueInfo, SessionState]:
        session_info = self._state.get("SessionInfo", {})
        meeting = session_info.get("Meeting", {}) if isinstance(session_info, Mapping) else {}
        circuit = meeting.get("Circuit", {}) if isinstance(meeting, Mapping) else {}
        country = meeting.get("Country", {}) if isinstance(meeting, Mapping) else {}

        meeting_key = meeting.get("Key") or session_info.get("Key") or "live"
        event_id = f"{self.series_id.value}-{meeting_key}"
        event_name = (
            meeting.get("OfficialName")
            or meeting.get("Name")
            or session_info.get("MeetingName")
            or self.default_event_title
        )
        circuit_name = circuit.get("ShortName") or meeting.get("Location") or "FIA Circuit"
        city = meeting.get("Location")
        country_code = normalize_country_code(country.get("Code")) or "GB"
        surface = (
            SurfaceType.STREET
            if any(name in circuit_name.lower() for name in _STREET_CIRCUITS)
            else SurfaceType.ASPHALT
        )
        venue = VenueInfo(
            name=str(circuit_name),
            country_code=country_code,
            city=str(city) if city else None,
            surface=surface,
        )

        raw_type = str(session_info.get("Type") or "Race").lower()
        raw_name = str(session_info.get("Name") or "Race")
        if "sprint" in raw_type and "qual" in raw_type:
            session_type = SessionType.SPRINT_QUALIFYING
        elif "sprint" in raw_type:
            session_type = SessionType.SPRINT
        elif "qual" in raw_type:
            session_type = SessionType.QUALIFYING
        elif "practice" in raw_type:
            session_type = SessionType.PRACTICE
        else:
            session_type = SessionType.RACE

        timing_format = (
            TimingFormat.CIRCUIT_LAP
            if session_type in (SessionType.RACE, SessionType.SPRINT)
            else TimingFormat.CIRCUIT_TIMED
        )

        track_raw = str(self._state.get("TrackStatus", {}).get("Status") or "1")
        status = _F1_TRACK_STATUS_MAP.get(track_raw, TrackStatus.GREEN)
        session_status_raw = str(session_info.get("SessionStatus") or "")
        if session_status_raw in {"Finished", "Finalised", "Ends"} and status != TrackStatus.RED:
            status = TrackStatus.FINISHED

        lap_count = self._state.get("LapCount", {})
        current_lap = (
            int(lap_count["CurrentLap"]) if lap_count.get("CurrentLap") is not None else None
        )
        total_laps = int(lap_count["TotalLaps"]) if lap_count.get("TotalLaps") is not None else None
        if current_lap is not None and total_laps is not None and current_lap > total_laps:
            current_lap = total_laps

        extrapolated = self._state.get("ExtrapolatedClock", {})
        time_remaining_ms = None
        if isinstance(extrapolated, Mapping) and extrapolated.get("Remaining"):
            time_remaining_ms = parse_lap_time_ms(str(extrapolated["Remaining"]))

        session_state = SessionState(
            session_id=f"{self.series_id.value}-{session_info.get('Key', 'session')}",
            name=raw_name,
            type=session_type,
            timing_format=timing_format,
            status=status,
            time_remaining_ms=time_remaining_ms,
            current_lap=current_lap,
            total_laps=total_laps,
        )
        return event_id, str(event_name), venue, session_state

    def _parse_weather(self) -> WeatherState | None:
        raw = self._state.get("WeatherData")
        if not isinstance(raw, Mapping) or not raw:
            return None

        def _float(key: str) -> float | None:
            val = raw.get(key)
            if val in (None, ""):
                return None
            return float(val)

        wind_ms = _float("WindSpeed")
        wind_kph = round(wind_ms * 3.6, 2) if wind_ms is not None else None
        raw_wind_dir = raw.get("WindDirection")
        wind_dir = int(float(raw_wind_dir)) if raw_wind_dir not in (None, "") else None
        rainfall = str(raw.get("Rainfall", "0")).lower() in {"1", "true", "yes"}
        return WeatherState(
            air_temp_c=_float("AirTemp"),
            track_temp_c=_float("TrackTemp"),
            humidity_pct=_float("Humidity"),
            wind_speed_kph=wind_kph,
            wind_direction_deg=wind_dir,
            rainfall=rainfall,
            condition="WET" if rainfall else "DRY",
        )

    def _latest_telemetry_maps(self) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        car_entries = self._state.get("CarData", {}).get("Entries", [])
        car_map: dict[str, dict[str, Any]] = {}
        if isinstance(car_entries, list) and car_entries:
            latest_cars = car_entries[-1].get("Cars", {})
            if isinstance(latest_cars, Mapping):
                for num, info in latest_cars.items():
                    if isinstance(info, Mapping):
                        car_map[str(num)] = dict(info.get("Channels", {}))

        pos_entries = self._state.get("Position", {}).get("Position", [])
        pos_map: dict[str, dict[str, Any]] = {}
        if isinstance(pos_entries, list) and pos_entries:
            latest_pos = pos_entries[-1].get("Entries", {})
            if isinstance(latest_pos, Mapping):
                for num, coords in latest_pos.items():
                    if isinstance(coords, Mapping):
                        pos_map[str(num)] = dict(coords)
        return car_map, pos_map

    def _build_series_extra(
        self,
        *,
        session_type: SessionType,
        telemetry: CompetitorTelemetry | None,
        stops: int,
        in_pit: bool,
        line: Mapping[str, Any],
    ) -> SeriesExtra:
        del session_type, stops, in_pit, line
        return F1Extra(
            drs_enabled=telemetry.drs_active if telemetry else None,
        )

    def _parse_competitors(self, session_type: SessionType) -> list[CompetitorEntry]:
        driver_list = self._state.get("DriverList", {})
        timing_lines = self._state.get("TimingData", {}).get("Lines", {})
        app_lines = self._state.get("TimingAppData", {}).get("Lines", {})
        car_map, pos_map = self._latest_telemetry_maps()

        all_numbers = set(timing_lines.keys()) | set(driver_list.keys())
        sortable: list[tuple[int, int, CompetitorEntry]] = []

        for fallback_idx, num in enumerate(sorted(all_numbers), start=1):
            driver = driver_list.get(num, {}) if isinstance(driver_list, Mapping) else {}
            line = timing_lines.get(num, {}) if isinstance(timing_lines, Mapping) else {}
            app = app_lines.get(num, {}) if isinstance(app_lines, Mapping) else {}

            raw_pos = line.get("Position") or driver.get("Line") or fallback_idx
            pos = max(1, int(raw_pos))

            full_name = str(
                driver.get("FullName")
                or driver.get("BroadcastName")
                or f"Driver #{num}"
            )
            tla = driver.get("Tla")
            country = normalize_country_code(driver.get("CountryCode")) or "GB"
            team_name = str(driver.get("TeamName") or "F1 Team")
            team_color = normalize_hex_color(driver.get("TeamColour"))

            if line.get("Retired") or line.get("Stopped"):
                comp_status = CompetitorStatus.DNF
            elif line.get("InPit"):
                comp_status = CompetitorStatus.IN_PIT
            elif line.get("PitOut"):
                comp_status = CompetitorStatus.PIT_OUT
            else:
                comp_status = CompetitorStatus.RUNNING

            gap_to_leader = (
                GapValue(type=GapType.LEADER)
                if pos == 1
                else _parse_f1_gap(line.get("GapToLeader"))
            )
            interval_raw = (
                line.get("IntervalToPositionAhead", {}).get("Value")
                if isinstance(line.get("IntervalToPositionAhead"), Mapping)
                else None
            )
            interval = (
                GapValue(type=GapType.LEADER) if pos == 1 else _parse_f1_gap(interval_raw)
            )

            last_lap_raw = (
                line.get("LastLapTime", {}).get("Value")
                if isinstance(line.get("LastLapTime"), Mapping)
                else None
            )
            best_lap_raw = (
                line.get("BestLapTime", {}).get("Value")
                if isinstance(line.get("BestLapTime"), Mapping)
                else None
            )
            last_lap_ms = parse_lap_time_ms(last_lap_raw)
            best_lap_ms = parse_lap_time_ms(best_lap_raw)

            sectors: list[SegmentTime] = []
            for idx, sec in enumerate(_to_indexed_items(line.get("Sectors")), start=1):
                sec_ms = parse_lap_time_ms(sec.get("Value"))
                if sec_ms is None:
                    sec_status = SegmentStatus.NONE
                elif sec.get("OverallFastest"):
                    sec_status = SegmentStatus.OVERALL_BEST
                elif sec.get("PersonalFastest"):
                    sec_status = SegmentStatus.PERSONAL_BEST
                else:
                    sec_status = SegmentStatus.SLOWER
                sectors.append(
                    SegmentTime(
                        index=idx,
                        label=f"S{idx}",
                        time_ms=sec_ms,
                        status=sec_status,
                    )
                )

            stints = _to_indexed_items(app.get("Stints"))
            tyres = None
            if stints:
                latest_stint = stints[-1]
                compound_key = str(latest_stint.get("Compound") or "").upper()
                compound = _F1_COMPOUND_MAP.get(compound_key, TyreCompound.UNKNOWN)
                is_new_raw = latest_stint.get("New")
                is_new = (
                    is_new_raw
                    if isinstance(is_new_raw, bool)
                    else str(is_new_raw).lower() == "true"
                    if is_new_raw is not None
                    else None
                )
                tyres = TyreStintInfo(
                    compound=compound,
                    age_laps=(
                        int(latest_stint["TotalLaps"])
                        if latest_stint.get("TotalLaps") is not None
                        else None
                    ),
                    is_new=is_new,
                )

            speed_trap = None
            speeds = line.get("Speeds")
            if isinstance(speeds, Mapping):
                st_entry = speeds.get("ST")
                st_val = st_entry.get("Value") if isinstance(st_entry, Mapping) else None
                if st_val not in (None, ""):
                    speed_trap = float(st_val)

            channels = car_map.get(str(num), {})
            coords = pos_map.get(str(num), {})
            telemetry = None
            if channels or coords:
                drs_code = channels.get("45")
                telemetry = CompetitorTelemetry(
                    rpm=int(channels["0"]) if channels.get("0") is not None else None,
                    speed_kph=float(channels["2"]) if channels.get("2") is not None else None,
                    gear=int(channels["3"]) if channels.get("3") is not None else None,
                    throttle_pct=float(channels["4"]) if channels.get("4") is not None else None,
                    brake_pct=float(channels["5"]) if channels.get("5") is not None else None,
                    drs_active=(int(drs_code) >= 10) if drs_code is not None else None,
                    x=float(coords["X"]) if coords.get("X") is not None else None,
                    y=float(coords["Y"]) if coords.get("Y") is not None else None,
                    z=float(coords["Z"]) if coords.get("Z") is not None else None,
                )

            in_pit = bool(line.get("InPit", False)) and comp_status == CompetitorStatus.IN_PIT
            stops_count = int(line.get("NumberOfPitStops") or 0)
            entry = CompetitorEntry(
                id=f"car-{num}",
                entry_number=str(num),
                competitor_type=CompetitorType.CAR,
                drivers=[
                    DriverInfo(
                        id=_slugify(full_name),
                        name=full_name,
                        short_name=_short_driver_code(tla, full_name, str(num)),
                        country_code=country,
                        role=DriverRole.PRIMARY,
                        is_active=True,
                    )
                ],
                active_driver_name=full_name,
                team_name=team_name,
                team_color=team_color,
                manufacturer=self.default_manufacturer or team_name,
                vehicle_class=self.vehicle_class,
                position=pos,
                class_position=pos,
                grid_position=(
                    int(app["GridPos"]) if str(app.get("GridPos", "")).isdigit() else None
                ),
                status=comp_status,
                gap_to_leader=gap_to_leader,
                interval=interval,
                laps_completed=int(line.get("NumberOfLaps") or 0),
                last_lap_ms=last_lap_ms if last_lap_ms and last_lap_ms > 0 else None,
                best_lap_ms=best_lap_ms if best_lap_ms and best_lap_ms > 0 else None,
                sectors=sectors,
                pit=PitInfo(
                    in_pit=in_pit,
                    stops=stops_count,
                ),
                tyres=tyres,
                speed_trap_kph=speed_trap,
                telemetry=telemetry,
                series_extra=self._build_series_extra(
                    session_type=session_type,
                    telemetry=telemetry,
                    stops=stops_count,
                    in_pit=in_pit,
                    line=line,
                ),
            )
            num_sort = int(num) if str(num).isdigit() else 999
            sortable.append((pos, num_sort, entry))

        sortable.sort(key=lambda item: (item[0], item[1]))
        ordered = recalculate_class_positions([item[2] for item in sortable])

        # Ensure P1 always holds LEADER gap if transient patch reordered cars.
        if ordered and ordered[0].gap_to_leader.type != GapType.LEADER:
            ordered[0] = ordered[0].model_copy(
                update={
                    "gap_to_leader": GapValue(type=GapType.LEADER),
                    "interval": GapValue(type=GapType.LEADER),
                }
            )
        return ordered

    def _parse_race_control(self, fallback_ms: int) -> list[RaceControlMessage]:
        raw_msgs = _to_indexed_items(self._state.get("RaceControlMessages", {}).get("Messages"))
        messages: list[RaceControlMessage] = []
        for idx, msg in enumerate(raw_msgs, start=1):
            text = str(msg.get("Message") or "").strip()
            if not text:
                continue
            flag_str = str(msg.get("Flag") or "").upper()
            category = str(msg.get("Category") or "INFO").upper()
            if "RED" in flag_str:
                severity = FlagSeverity.RED
            elif "YELLOW" in flag_str or "DOUBLE" in flag_str:
                severity = FlagSeverity.YELLOW
            elif "SAFETY" in category or "SAFETYCAR" in category:
                severity = FlagSeverity.SAFETY
            elif "PENALTY" in text.upper():
                severity = FlagSeverity.PENALTY
            elif "BLACK" in flag_str:
                severity = FlagSeverity.WARNING
            else:
                severity = FlagSeverity.INFO

            ts_ms = _parse_iso_ms(msg.get("Utc")) or fallback_ms
            entry_num = msg.get("RacingNumber")
            messages.append(
                RaceControlMessage(
                    id=f"rc-{self.series_id.value}-{idx}",
                    timestamp_ms=ts_ms,
                    category=category,
                    severity=severity,
                    message=text,
                    lap=int(msg["Lap"]) if msg.get("Lap") is not None else None,
                    sector=int(msg["Sector"]) if msg.get("Sector") is not None else None,
                    entry_numbers=[str(entry_num)] if entry_num else [],
                )
            )
        return messages

    def _build_snapshot(self) -> LiveTimingSnapshot:
        now_ms = self._last_upstream_ms or (time.time_ns() // 1_000_000)
        event_id, event_name, venue, session_state = self._parse_session_and_venue()
        competitors = self._parse_competitors(session_state.type)

        overall_best_lap = compute_overall_best_lap(competitors)
        overall_best_sectors = compute_overall_best_sectors(competitors)
        session_state = session_state.model_copy(
            update={
                "overall_best_lap_ms": overall_best_lap,
                "overall_best_sectors_ms": overall_best_sectors,
            }
        )

        return LiveTimingSnapshot(
            series_id=self.series_id,
            event_id=event_id,
            event_name=event_name,
            venue=venue,
            timestamp_ms=now_ms,
            sequence=self._sequence,
            session=session_state,
            weather=self._parse_weather(),
            competitors=competitors,
            race_control=self._parse_race_control(now_ms),
            feed_health=self.health.to_feed_health(now_ms=now_ms),
        )
