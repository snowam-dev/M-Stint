"""Pydantic v2 models for the M-Stint Unified Motorsport Schema (v1.0.0)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

from mstint.schema.enums import (
    AdapterConnectionStatus,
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

SCHEMA_VERSION = "1.0.0"


class SchemaModel(BaseModel):
    """Base model enforcing camelCase JSON serialization and strict validation."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        str_strip_whitespace=True,
    )


class VenueInfo(SchemaModel):
    """Circuit, oval, or rally event venue metadata."""

    name: str = Field(min_length=1)
    country_code: str = Field(pattern=r"^[A-Z]{2,3}$")
    city: str | None = None
    length_meters: int | None = Field(default=None, gt=0)
    surface: SurfaceType = SurfaceType.ASPHALT


class WeatherState(SchemaModel):
    """Normalized meteorological conditions in metric units."""

    air_temp_c: float | None = Field(default=None, ge=-50.0, le=70.0)
    track_temp_c: float | None = Field(default=None, ge=-50.0, le=90.0)
    humidity_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    wind_speed_kph: float | None = Field(default=None, ge=0.0)
    wind_direction_deg: int | None = Field(default=None, ge=0, le=360)
    rainfall: bool = False
    condition: str | None = None


class StageInfo(SchemaModel):
    """Stage metadata for NASCAR stage races and WRC special stages."""

    number: int = Field(ge=1)
    name: str = Field(min_length=1)
    total_stages: int | None = Field(default=None, ge=1)
    end_lap: int | None = Field(default=None, ge=1)
    distance_meters: int | None = Field(default=None, gt=0)
    is_overtime: bool = False
    is_power_stage: bool = False


class SessionState(SchemaModel):
    """Current state and timing progress of the active motorsport session."""

    session_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    type: SessionType
    timing_format: TimingFormat
    status: TrackStatus
    time_remaining_ms: int | None = Field(default=None, ge=0)
    elapsed_ms: int | None = Field(default=None, ge=0)
    current_lap: int | None = Field(default=None, ge=0)
    total_laps: int | None = Field(default=None, ge=1)
    stage: StageInfo | None = None
    overall_best_lap_ms: int | None = Field(default=None, gt=0)
    overall_best_sectors_ms: list[int | None] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_session_invariants(self) -> SessionState:
        for sector_ms in self.overall_best_sectors_ms:
            if sector_ms is not None and sector_ms <= 0:
                raise ValueError("overall_best_sectors_ms values must be positive integers")

        if self.timing_format == TimingFormat.RALLY_STAGE and self.stage is None:
            raise ValueError("stage metadata is required when timing_format is RALLY_STAGE")

        if (
            self.total_laps is not None
            and self.current_lap is not None
            and not (self.stage is not None and self.stage.is_overtime)
            and self.current_lap > self.total_laps
        ):
            raise ValueError("current_lap cannot exceed total_laps outside overtime")

        if (
            self.timing_format == TimingFormat.CIRCUIT_STAGE
            and self.stage is not None
            and self.stage.end_lap is not None
            and self.total_laps is not None
            and not self.stage.is_overtime
            and self.stage.end_lap > self.total_laps
        ):
            raise ValueError("stage.end_lap cannot exceed total_laps outside overtime")

        return self


class DriverInfo(SchemaModel):
    """Individual driver, rider, or co-driver assigned to an entry."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    short_name: str = Field(pattern=r"^[A-Z0-9]{2,4}$")
    country_code: str = Field(pattern=r"^[A-Z]{2,3}$")
    role: DriverRole = DriverRole.PRIMARY
    is_active: bool = True
    rating: str | None = None


class GapValue(SchemaModel):
    """Structured gap to leader or car ahead (time in ms or laps down)."""

    type: GapType
    time_ms: int | None = Field(default=None, ge=0)
    laps_down: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _validate_gap_fields(self) -> GapValue:
        if self.type in (GapType.LEADER, GapType.NONE):
            if self.time_ms is not None or self.laps_down is not None:
                raise ValueError(f"gap type {self.type} must not set time_ms or laps_down")
        elif self.type == GapType.TIME:
            if self.time_ms is None or self.laps_down is not None:
                raise ValueError("gap type TIME requires time_ms and forbids laps_down")
        elif self.type == GapType.LAPS and self.laps_down is None:
            raise ValueError("gap type LAPS requires laps_down")
        return self


class SegmentTime(SchemaModel):
    """Individual sector or rally split time with performance status."""

    index: int = Field(ge=1)
    label: str = Field(min_length=1)
    time_ms: int | None = Field(default=None, gt=0)
    is_cumulative: bool = False
    status: SegmentStatus = SegmentStatus.NONE

    @model_validator(mode="after")
    def _validate_status_requires_time(self) -> SegmentTime:
        if self.time_ms is None and self.status != SegmentStatus.NONE:
            raise ValueError("segment status must be NONE when time_ms is null")
        return self


class PitInfo(SchemaModel):
    """Pit lane status and stop counters."""

    in_pit: bool = False
    stops: int = Field(default=0, ge=0)
    last_stop_duration_ms: int | None = Field(default=None, gt=0)
    total_pit_time_ms: int | None = Field(default=None, ge=0)
    last_stop_lap: int | None = Field(default=None, ge=0)


class TyreStintInfo(SchemaModel):
    """Current tyre compound(s) and stint age; supports separate MotoGP front/rear compounds."""

    compound: TyreCompound = TyreCompound.UNKNOWN
    front_compound: TyreCompound | None = None
    rear_compound: TyreCompound | None = None
    age_laps: int | None = Field(default=None, ge=0)
    is_new: bool | None = None


class CompetitorTelemetry(SchemaModel):
    """Optional high-frequency live telemetry and track coordinates (metric units)."""

    speed_kph: float | None = Field(default=None, ge=0.0)
    gear: int | None = Field(default=None, ge=-1, le=9)
    rpm: int | None = Field(default=None, ge=0)
    throttle_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    brake_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    drs_active: bool | None = None
    x: float | None = None
    y: float | None = None
    z: float | None = None


class _OpenWheelExtraBase(SchemaModel):
    """Shared extra fields for FIA formula championships."""

    track_limits_warnings: int = Field(default=0, ge=0)


class F1Extra(_OpenWheelExtraBase):
    """Formula 1-specific competitor metadata."""

    series: Literal["f1"] = "f1"
    drs_enabled: bool | None = None
    battery_pct: float | None = Field(default=None, ge=0.0, le=100.0)


class F2Extra(_OpenWheelExtraBase):
    """Formula 2-specific competitor metadata."""

    series: Literal["f2"] = "f2"
    mandatory_pit_done: bool = False


class F3Extra(_OpenWheelExtraBase):
    """Formula 3-specific competitor metadata."""

    series: Literal["f3"] = "f3"


class MotoGPExtra(SchemaModel):
    """MotoGP-specific rider and motorcycle metadata."""

    series: Literal["motogp"] = "motogp"
    long_lap_penalties_pending: int = Field(default=0, ge=0)
    long_lap_penalties_served: int = Field(default=0, ge=0)
    engine_map: str | None = None
    holeshot_active: bool | None = None


class WECExtra(SchemaModel):
    """FIA WEC endurance-specific car and stint metadata."""

    series: Literal["wec"] = "wec"
    virtual_energy_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    driver_stint_time_ms: int | None = Field(default=None, ge=0)
    category_homologation: str | None = None


class WRCExtra(SchemaModel):
    """WRC rally stage and cumulative rally classification metadata."""

    series: Literal["wrc"] = "wrc"
    rally_overall_time_ms: int | None = Field(default=None, ge=0)
    rally_gap_to_leader_ms: int | None = Field(default=None, ge=0)
    stage_time_ms: int | None = Field(default=None, ge=0)
    stage_position: int | None = Field(default=None, ge=1)
    super_rally: bool = False
    road_position: int | None = Field(default=None, ge=1)


class NASCARExtra(SchemaModel):
    """NASCAR stage racing and playoff metadata."""

    series: Literal["nascar"] = "nascar"
    laps_led: int = Field(default=0, ge=0)
    times_led: int = Field(default=0, ge=0)
    stage1_points: int = Field(default=0, ge=0)
    stage2_points: int = Field(default=0, ge=0)
    free_pass_eligible: bool = False
    playoff_contender: bool = False


SeriesExtra = Annotated[
    F1Extra | F2Extra | F3Extra | MotoGPExtra | WECExtra | WRCExtra | NASCARExtra,
    Field(discriminator="series"),
]


class CompetitorEntry(SchemaModel):
    """Normalized leaderboard row for a single car, motorcycle, or rally crew."""

    id: str = Field(min_length=1)
    entry_number: str = Field(min_length=1)
    competitor_type: CompetitorType
    drivers: list[DriverInfo] = Field(min_length=1)
    active_driver_name: str = Field(min_length=1)
    team_name: str = Field(min_length=1)
    team_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    manufacturer: str | None = None
    vehicle_class: str = Field(min_length=1)
    position: int = Field(ge=1)
    class_position: int = Field(ge=1)
    grid_position: int | None = Field(default=None, ge=1)
    status: CompetitorStatus
    gap_to_leader: GapValue
    interval: GapValue
    laps_completed: int = Field(default=0, ge=0)
    last_lap_ms: int | None = Field(default=None, gt=0)
    best_lap_ms: int | None = Field(default=None, gt=0)
    total_time_ms: int | None = Field(default=None, ge=0)
    penalty_time_ms: int = Field(default=0, ge=0)
    sectors: list[SegmentTime] = Field(default_factory=list)
    pit: PitInfo = Field(default_factory=PitInfo)
    tyres: TyreStintInfo | None = None
    speed_trap_kph: float | None = Field(default=None, ge=0.0)
    telemetry: CompetitorTelemetry | None = None
    series_extra: SeriesExtra | None = None

    @field_validator("team_color")
    @classmethod
    def _normalize_team_color(cls, value: str) -> str:
        return value.upper()

    @model_validator(mode="after")
    def _validate_competitor_invariants(self) -> CompetitorEntry:
        if self.class_position > self.position:
            raise ValueError("class_position cannot be greater than overall position")

        if self.status == CompetitorStatus.IN_PIT and not self.pit.in_pit:
            raise ValueError("competitor with status IN_PIT must set pit.in_pit=True")

        inactive_statuses = {
            CompetitorStatus.DNF,
            CompetitorStatus.DNS,
            CompetitorStatus.DSQ,
            CompetitorStatus.FINISHED,
            CompetitorStatus.CRASHED,
            CompetitorStatus.NOT_STARTED,
        }
        if self.pit.in_pit and self.status in inactive_statuses:
            raise ValueError(
                f"competitor with status {self.status.value} cannot have pit.in_pit=True"
            )

        active_drivers = [driver for driver in self.drivers if driver.is_active]
        if not active_drivers:
            raise ValueError("at least one driver must have is_active=True")
        if self.competitor_type != CompetitorType.RALLY_CREW and len(active_drivers) != 1:
            raise ValueError("CAR and MOTORCYCLE entries must have exactly one active driver")
        if self.active_driver_name not in {driver.name for driver in active_drivers}:
            raise ValueError("active_driver_name must match one of the active drivers")

        expected_indices = list(range(1, len(self.sectors) + 1))
        if [segment.index for segment in self.sectors] != expected_indices:
            raise ValueError("sectors must have sequential 1-based index values")

        return self


class RaceControlMessage(SchemaModel):
    """Normalized race control, steward penalty, or safety intervention notice."""

    id: str = Field(min_length=1)
    timestamp_ms: int = Field(ge=0)
    category: str = Field(min_length=1)
    severity: FlagSeverity = FlagSeverity.INFO
    message: str = Field(min_length=1)
    lap: int | None = Field(default=None, ge=0)
    sector: int | None = Field(default=None, ge=1)
    entry_numbers: list[str] = Field(default_factory=list)


class FeedHealth(SchemaModel):
    """Adapter connectivity and upstream latency diagnostics."""

    status: AdapterConnectionStatus
    adapter_name: str = Field(min_length=1)
    last_upstream_message_ms: int | None = Field(default=None, ge=0)
    upstream_latency_ms: int | None = Field(default=None, ge=0)
    error_message: str | None = None


class LiveTimingSnapshot(SchemaModel):
    """Canonical multi-series live timing state published to Redis and WebSocket clients."""

    schema_version: str = SCHEMA_VERSION
    series_id: SeriesId
    event_id: str = Field(min_length=1)
    event_name: str = Field(min_length=1)
    venue: VenueInfo
    timestamp_ms: int = Field(ge=0)
    sequence: int = Field(ge=0)
    session: SessionState
    weather: WeatherState | None = None
    competitors: list[CompetitorEntry] = Field(default_factory=list)
    race_control: list[RaceControlMessage] = Field(default_factory=list)
    feed_health: FeedHealth

    @model_validator(mode="after")
    def _validate_snapshot_invariants(self) -> LiveTimingSnapshot:
        seen_ids: set[str] = set()
        seen_numbers: set[str] = set()
        class_positions: dict[str, list[int]] = {}

        for expected_pos, comp in enumerate(self.competitors, start=1):
            if comp.id in seen_ids:
                raise ValueError(f"duplicate competitor id: {comp.id}")
            seen_ids.add(comp.id)

            if comp.entry_number in seen_numbers:
                raise ValueError(f"duplicate entry_number: {comp.entry_number}")
            seen_numbers.add(comp.entry_number)

            if comp.position != expected_pos:
                raise ValueError(
                    "competitors must be ordered sequentially by position "
                    f"(expected {expected_pos}, got {comp.position})"
                )

            class_positions.setdefault(comp.vehicle_class, []).append(comp.class_position)

            if comp.gap_to_leader.type == GapType.LEADER and comp.position != 1:
                raise ValueError("only position 1 may have gap_to_leader.type == LEADER")

            if comp.series_extra is not None and comp.series_extra.series != self.series_id.value:
                raise ValueError(
                    f"competitor {comp.id} series_extra.series ({comp.series_extra.series}) "
                    f"does not match snapshot series_id ({self.series_id.value})"
                )

        for vehicle_class, positions in class_positions.items():
            expected_class_positions = list(range(1, len(positions) + 1))
            if positions != expected_class_positions:
                raise ValueError(
                    f"class_position values for class {vehicle_class} "
                    f"must be sequential 1..{len(positions)}"
                )

        return self
