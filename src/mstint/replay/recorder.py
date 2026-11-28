"""JSONL session recorder, loader, and metadata inspector for race replays."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, TextIO

from mstint.replay.models import ReplayMetadata, ReplayRecord, ReplayRecordKind
from mstint.schema.enums import SeriesId
from mstint.schema.models import LiveTimingSnapshot


def _default_clock_ms() -> int:
    return time.time_ns() // 1_000_000


class SessionRecorder:
    """Append-safe JSONL recorder capturing timestamped SNAPSHOT or RAW timing messages."""

    def __init__(
        self,
        output_path: Path | str,
        *,
        series_id: SeriesId | None = None,
        session_id: str | None = None,
        append: bool = False,
        clock_ms: Callable[[], int] | None = None,
    ) -> None:
        self.output_path = Path(output_path)
        self.series_id = series_id
        self.session_id = session_id
        self.append = append
        self._clock_ms = clock_ms or _default_clock_ms

        self._handle: TextIO | None = None
        self._start_recorded_at_ms: int | None = None
        self._last_offset_ms = 0
        self.record_count = 0

    def open(self) -> SessionRecorder:
        """Open the target JSONL file for writing or appending."""
        if self._handle is not None:
            return self

        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        if self.append and self.output_path.exists():
            existing = load_replay_records(self.output_path, validate_snapshots=False)
            if existing:
                self._validate_or_bind_identity(existing[0].series_id, existing[0].session_id)
                self._start_recorded_at_ms = existing[0].recorded_at_ms
                self._last_offset_ms = existing[-1].offset_ms
                self.record_count = len(existing)
            mode = "a"
        else:
            mode = "w"

        self._handle = self.output_path.open(mode, encoding="utf-8", newline="\n")
        return self

    def close(self) -> None:
        """Flush and close the underlying file handle."""
        if self._handle is not None:
            self._handle.flush()
            self._handle.close()
            self._handle = None

    def __enter__(self) -> SessionRecorder:
        return self.open()

    def __exit__(self, *_exc_info: object) -> None:
        self.close()

    def _validate_or_bind_identity(self, series_id: SeriesId, session_id: str) -> None:
        if self.series_id is None:
            self.series_id = series_id
        elif self.series_id != series_id:
            raise ValueError(
                f"record series_id ({series_id.value}) does not match recorder "
                f"({self.series_id.value})"
            )

        if self.session_id is None:
            self.session_id = session_id
        elif self.session_id != session_id:
            raise ValueError(
                f"record session_id ({session_id}) does not match recorder ({self.session_id})"
            )

    def _write_record(
        self,
        *,
        kind: ReplayRecordKind,
        series_id: SeriesId,
        session_id: str,
        payload: dict[str, Any],
        source: str | None,
        recorded_at_ms: int | None,
    ) -> ReplayRecord:
        if self._handle is None:
            self.open()

        self._validate_or_bind_identity(series_id, session_id)
        now_ms = recorded_at_ms if recorded_at_ms is not None else self._clock_ms()
        if now_ms < 0:
            raise ValueError("recorded_at_ms cannot be negative")

        if self._start_recorded_at_ms is None:
            self._start_recorded_at_ms = now_ms

        computed_offset = max(self._last_offset_ms, now_ms - self._start_recorded_at_ms)
        self._last_offset_ms = computed_offset

        record = ReplayRecord(
            offset_ms=computed_offset,
            recorded_at_ms=now_ms,
            series_id=series_id,
            session_id=session_id,
            kind=kind,
            source=source,
            payload=payload,
        )

        assert self._handle is not None
        self._handle.write(record.model_dump_json(by_alias=True) + "\n")
        self._handle.flush()
        self.record_count += 1
        return record

    def record_snapshot(
        self,
        snapshot: LiveTimingSnapshot,
        *,
        recorded_at_ms: int | None = None,
        source: str | None = None,
    ) -> ReplayRecord:
        """Serialize and record a validated LiveTimingSnapshot frame."""
        return self._write_record(
            kind=ReplayRecordKind.SNAPSHOT,
            series_id=snapshot.series_id,
            session_id=snapshot.session.session_id,
            payload=snapshot.model_dump(mode="json", by_alias=True),
            source=source or snapshot.feed_health.adapter_name,
            recorded_at_ms=recorded_at_ms,
        )

    def record_raw(
        self,
        payload: Mapping[str, Any],
        *,
        series_id: SeriesId | None = None,
        session_id: str | None = None,
        source: str | None = None,
        recorded_at_ms: int | None = None,
    ) -> ReplayRecord:
        """Record a raw upstream JSON payload prior to adapter normalization."""
        resolved_series = series_id or self.series_id
        resolved_session = session_id or self.session_id
        if resolved_series is None or resolved_session is None:
            raise ValueError("series_id and session_id must be provided for raw records")

        return self._write_record(
            kind=ReplayRecordKind.RAW,
            series_id=resolved_series,
            session_id=resolved_session,
            payload=dict(payload),
            source=source,
            recorded_at_ms=recorded_at_ms,
        )


def load_replay_records(
    path: Path | str,
    *,
    validate_snapshots: bool = True,
) -> list[ReplayRecord]:
    """Load and validate all ReplayRecord lines from a JSONL recording."""
    file_path = Path(path)
    records: list[ReplayRecord] = []
    expected_series: SeriesId | None = None
    expected_session: str | None = None
    previous_offset = 0

    with file_path.open("r", encoding="utf-8") as handle:
        for line_num, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue

            try:
                record = ReplayRecord.model_validate_json(stripped)
            except Exception as exc:
                raise ValueError(f"invalid replay record at {file_path}:{line_num}: {exc}") from exc

            if expected_series is None:
                expected_series = record.series_id
                expected_session = record.session_id
            else:
                if record.series_id != expected_series:
                    raise ValueError(
                        f"mixed series_id at {file_path}:{line_num}: "
                        f"expected {expected_series.value}, got {record.series_id.value}"
                    )
                if record.session_id != expected_session:
                    raise ValueError(
                        f"mixed session_id at {file_path}:{line_num}: "
                        f"expected {expected_session}, got {record.session_id}"
                    )

            if record.offset_ms < previous_offset:
                raise ValueError(
                    f"non-monotonic offset_ms at {file_path}:{line_num}: "
                    f"{record.offset_ms} < {previous_offset}"
                )
            previous_offset = record.offset_ms

            if validate_snapshots and record.kind == ReplayRecordKind.SNAPSHOT:
                record.to_snapshot(mark_replay_health=False)

            records.append(record)

    return records


def summarize_replay(records: Sequence[ReplayRecord]) -> ReplayMetadata:
    """Compute summary metadata for a non-empty sequence of replay records."""
    if not records:
        raise ValueError("cannot summarize an empty replay recording")

    first = records[0]
    last = records[-1]
    snapshot_count = sum(1 for rec in records if rec.kind == ReplayRecordKind.SNAPSHOT)
    raw_count = len(records) - snapshot_count

    return ReplayMetadata(
        series_id=first.series_id,
        session_id=first.session_id,
        record_count=len(records),
        snapshot_count=snapshot_count,
        raw_count=raw_count,
        duration_ms=last.offset_ms - first.offset_ms,
        start_recorded_at_ms=first.recorded_at_ms,
        end_recorded_at_ms=last.recorded_at_ms,
    )
