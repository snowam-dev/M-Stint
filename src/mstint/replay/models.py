"""Models for M-Stint session recordings, replay status, and mock server control."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import Field

from mstint.schema.enums import AdapterConnectionStatus, SeriesId
from mstint.schema.models import LiveTimingSnapshot, SchemaModel

REPLAY_SCHEMA_VERSION = "1.0.0"


class ReplayRecordKind(StrEnum):
    """Discriminator for JSONL replay frames."""

    SNAPSHOT = "SNAPSHOT"
    RAW = "RAW"


class ReplayControlAction(StrEnum):
    """Runtime playback actions accepted by the mock feed server."""

    PAUSE = "pause"
    RESUME = "resume"
    RESTART = "restart"


class ReplayStreamMode(StrEnum):
    """Payload mode streamed to WebSocket clients."""

    SNAPSHOT = "snapshot"
    DELTA = "delta"
    RAW = "raw"


class ReplayRecord(SchemaModel):
    """Single timestamped JSONL frame captured during a live or synthetic session."""

    schema_version: str = Field(default=REPLAY_SCHEMA_VERSION, min_length=1)
    offset_ms: int = Field(ge=0)
    recorded_at_ms: int = Field(ge=0)
    series_id: SeriesId
    session_id: str = Field(min_length=1)
    kind: ReplayRecordKind
    source: str | None = None
    payload: dict[str, Any]

    def to_snapshot(self, *, mark_replay_health: bool = False) -> LiveTimingSnapshot:
        """Validate and return the embedded LiveTimingSnapshot."""
        if self.kind != ReplayRecordKind.SNAPSHOT:
            raise ValueError(f"cannot convert replay record of kind {self.kind.value} to snapshot")

        snapshot = LiveTimingSnapshot.model_validate(self.payload)
        if snapshot.series_id != self.series_id:
            raise ValueError(
                f"snapshot series_id ({snapshot.series_id.value}) does not match "
                f"record series_id ({self.series_id.value})"
            )
        if snapshot.session.session_id != self.session_id:
            raise ValueError(
                f"snapshot session_id ({snapshot.session.session_id}) does not match "
                f"record session_id ({self.session_id})"
            )

        if mark_replay_health:
            replay_health = snapshot.feed_health.model_copy(
                update={"status": AdapterConnectionStatus.REPLAY}
            )
            return snapshot.model_copy(update={"feed_health": replay_health})
        return snapshot


class ReplayMetadata(SchemaModel):
    """Summary metadata describing a recorded JSONL replay file."""

    series_id: SeriesId
    session_id: str = Field(min_length=1)
    record_count: int = Field(ge=0)
    snapshot_count: int = Field(ge=0)
    raw_count: int = Field(ge=0)
    duration_ms: int = Field(ge=0)
    start_recorded_at_ms: int | None = Field(default=None, ge=0)
    end_recorded_at_ms: int | None = Field(default=None, ge=0)


class ReplayStatus(SchemaModel):
    """Current playback cursor, speed, and client connection telemetry."""

    series_id: SeriesId
    session_id: str = Field(min_length=1)
    speed: float = Field(gt=0.0)
    paused: bool
    loop: bool
    finished: bool
    current_index: int = Field(ge=0)
    total_records: int = Field(ge=0)
    current_offset_ms: int = Field(ge=0)
    duration_ms: int = Field(ge=0)
    connected_clients: int = Field(default=0, ge=0)


class ReplayControlRequest(SchemaModel):
    """Control payload for adjusting mock replay speed, pause/resume, or seek."""

    speed: float | None = Field(default=None, gt=0.0, le=1000.0)
    action: ReplayControlAction | None = None
    loop: bool | None = None
    seek_offset_ms: int | None = Field(default=None, ge=0)
