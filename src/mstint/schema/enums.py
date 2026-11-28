"""Enumerations for the M-Stint Unified Motorsport Schema."""

from enum import StrEnum


class SeriesId(StrEnum):
    """Supported motorsport championship identifiers."""

    F1 = "f1"
    F2 = "f2"
    F3 = "f3"
    MOTOGP = "motogp"
    WEC = "wec"
    WRC = "wrc"
    NASCAR = "nascar"


class SessionType(StrEnum):
    """High-level type of a timed motorsport session."""

    PRACTICE = "PRACTICE"
    QUALIFYING = "QUALIFYING"
    SPRINT_QUALIFYING = "SPRINT_QUALIFYING"
    SPRINT = "SPRINT"
    WARMUP = "WARMUP"
    RACE = "RACE"
    STAGE = "STAGE"


class TimingFormat(StrEnum):
    """Timing progression model governing a session."""

    CIRCUIT_LAP = "CIRCUIT_LAP"
    CIRCUIT_TIMED = "CIRCUIT_TIMED"
    CIRCUIT_STAGE = "CIRCUIT_STAGE"
    RALLY_STAGE = "RALLY_STAGE"


class TrackStatus(StrEnum):
    """Normalized track or stage control status across all series."""

    SCHEDULED = "SCHEDULED"
    GREEN = "GREEN"
    YELLOW = "YELLOW"
    CAUTION = "CAUTION"
    FCY = "FCY"
    SLOW_ZONE = "SLOW_ZONE"
    VSC = "VSC"
    SC = "SC"
    RED = "RED"
    CHECKERED = "CHECKERED"
    FINISHED = "FINISHED"
    SUSPENDED = "SUSPENDED"


class CompetitorType(StrEnum):
    """Vehicle or crew category for an entry."""

    CAR = "CAR"
    MOTORCYCLE = "MOTORCYCLE"
    RALLY_CREW = "RALLY_CREW"


class DriverRole(StrEnum):
    """Role of a competitor crew member."""

    PRIMARY = "PRIMARY"
    CREW_MEMBER = "CREW_MEMBER"
    CODRIVER = "CODRIVER"


class CompetitorStatus(StrEnum):
    """Current running status of an entry."""

    RUNNING = "RUNNING"
    IN_PIT = "IN_PIT"
    PIT_OUT = "PIT_OUT"
    GARAGE = "GARAGE"
    ON_STAGE = "ON_STAGE"
    STAGE_FINISHED = "STAGE_FINISHED"
    NOT_STARTED = "NOT_STARTED"
    FINISHED = "FINISHED"
    DNF = "DNF"
    DNS = "DNS"
    DSQ = "DSQ"
    CRASHED = "CRASHED"


class GapType(StrEnum):
    """Representation mode for leader gaps and car-ahead intervals."""

    LEADER = "LEADER"
    TIME = "TIME"
    LAPS = "LAPS"
    NONE = "NONE"


class SegmentStatus(StrEnum):
    """Color-coded performance classification for a lap sector or rally split."""

    NONE = "NONE"
    OVERALL_BEST = "OVERALL_BEST"
    PERSONAL_BEST = "PERSONAL_BEST"
    SLOWER = "SLOWER"
    INVALID = "INVALID"


class TyreCompound(StrEnum):
    """Standardized tyre compound names across circuit and rally championships."""

    SOFT = "SOFT"
    MEDIUM = "MEDIUM"
    HARD = "HARD"
    PRIME = "PRIME"
    OPTION = "OPTION"
    SUPERSOFT = "SUPERSOFT"
    INTERMEDIATE = "INTERMEDIATE"
    WET = "WET"
    GRAVEL_SOFT = "GRAVEL_SOFT"
    GRAVEL_HARD = "GRAVEL_HARD"
    TARMAC_SOFT = "TARMAC_SOFT"
    TARMAC_HARD = "TARMAC_HARD"
    SNOW = "SNOW"
    SLICK = "SLICK"
    UNKNOWN = "UNKNOWN"


class SurfaceType(StrEnum):
    """Primary racing surface of the venue or stage."""

    ASPHALT = "ASPHALT"
    STREET = "STREET"
    OVAL = "OVAL"
    GRAVEL = "GRAVEL"
    SNOW_ICE = "SNOW_ICE"
    MIXED = "MIXED"


class FlagSeverity(StrEnum):
    """Severity level for race control messages."""

    INFO = "INFO"
    WARNING = "WARNING"
    YELLOW = "YELLOW"
    SAFETY = "SAFETY"
    RED = "RED"
    PENALTY = "PENALTY"


class AdapterConnectionStatus(StrEnum):
    """Health state of the upstream feed adapter producing snapshots."""

    CONNECTED = "CONNECTED"
    DEGRADED = "DEGRADED"
    RECONNECTING = "RECONNECTING"
    DISCONNECTED = "DISCONNECTED"
    REPLAY = "REPLAY"
