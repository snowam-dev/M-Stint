"""Asynchronous variable-speed replay engine with live pause, seek, and loop controls."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

from mstint.replay.models import ReplayRecord, ReplayRecordKind, ReplayStatus
from mstint.schema.delta import LiveTimingDelta, compute_snapshot_delta
from mstint.schema.models import LiveTimingSnapshot


@dataclass(frozen=True, slots=True)
class ReplayFrame:
    """Single emitted frame produced by ReplayEngine during playback."""

    index: int
    record: ReplayRecord
    snapshot: LiveTimingSnapshot | None
    delta: LiveTimingDelta | None


class ReplayEngine:
    """Replays recorded SNAPSHOT and RAW frames at configurable speed multipliers (1x, 5x, 20x)."""

    def __init__(
        self,
        records: Sequence[ReplayRecord],
        *,
        speed: float = 1.0,
        loop: bool = False,
        paused: bool = False,
        start_offset_ms: int = 0,
        max_sleep_sec: float | None = None,
        mark_replay_health: bool = True,
    ) -> None:
        if not records:
            raise ValueError("ReplayEngine requires at least one ReplayRecord")
        if speed <= 0:
            raise ValueError("speed must be greater than 0")
        if start_offset_ms < 0:
            raise ValueError("start_offset_ms cannot be negative")
        if max_sleep_sec is not None and max_sleep_sec <= 0:
            raise ValueError("max_sleep_sec must be greater than 0 when set")

        self._records = list(records)
        self._speed = float(speed)
        self._loop = loop
        self._paused = paused
        self._max_sleep_sec = max_sleep_sec
        self._mark_replay_health = mark_replay_health

        self._index = self._find_index_for_offset(start_offset_ms)
        self._finished = False
        self._stop_requested = False
        self._seek_pending = False
        self._connected_clients = 0

        self._current_snapshot: LiveTimingSnapshot | None = None
        self._previous_snapshot: LiveTimingSnapshot | None = None
        self._wakeup: asyncio.Event | None = None

    def _get_wakeup(self) -> asyncio.Event:
        if self._wakeup is None:
            self._wakeup = asyncio.Event()
        return self._wakeup

    def _notify(self) -> None:
        if self._wakeup is not None:
            self._wakeup.set()

    def _find_index_for_offset(self, offset_ms: int) -> int:
        for idx, rec in enumerate(self._records):
            if rec.offset_ms >= offset_ms:
                return idx
        return len(self._records) - 1

    @property
    def current_snapshot(self) -> LiveTimingSnapshot | None:
        return self._current_snapshot

    @property
    def records(self) -> Sequence[ReplayRecord]:
        return self._records

    @property
    def speed(self) -> float:
        return self._speed

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def loop(self) -> bool:
        return self._loop

    def set_connected_clients(self, count: int) -> None:
        self._connected_clients = max(0, count)

    def set_speed(self, speed: float) -> None:
        if speed <= 0:
            raise ValueError("speed must be greater than 0")
        self._speed = float(speed)
        self._notify()

    def set_loop(self, loop: bool) -> None:
        self._loop = loop
        self._notify()

    def pause(self) -> None:
        self._paused = True
        self._notify()

    def resume(self) -> None:
        self._paused = False
        self._notify()

    def seek(self, offset_ms: int) -> None:
        if offset_ms < 0:
            raise ValueError("seek offset_ms cannot be negative")
        self._index = self._find_index_for_offset(offset_ms)
        self._finished = False
        self._seek_pending = True
        self._previous_snapshot = None
        self._notify()

    def restart(self) -> None:
        self.seek(0)

    def stop(self) -> None:
        self._stop_requested = True
        self._notify()

    def status(self) -> ReplayStatus:
        first = self._records[0]
        last = self._records[-1]
        clamped_idx = min(self._index, len(self._records) - 1)
        current_offset = self._records[clamped_idx].offset_ms
        return ReplayStatus(
            series_id=first.series_id,
            session_id=first.session_id,
            speed=self._speed,
            paused=self._paused,
            loop=self._loop,
            finished=self._finished,
            current_index=clamped_idx,
            total_records=len(self._records),
            current_offset_ms=current_offset,
            duration_ms=last.offset_ms - first.offset_ms,
            connected_clients=self._connected_clients,
        )

    async def _wait_scaled(self, virtual_delay_ms: int) -> bool:
        """Sleep for `virtual_delay_ms / speed`, supporting live pause, speed updates, and seek.

        Returns False if interrupted by seek or stop before emitting the target frame.
        """
        remaining_virtual_ms = float(max(0, virtual_delay_ms))
        loop = asyncio.get_running_loop()
        wakeup = self._get_wakeup()

        while not self._stop_requested:
            if self._seek_pending:
                return False

            if self._paused:
                wakeup.clear()
                if not self._paused or self._stop_requested or self._seek_pending:
                    continue
                await wakeup.wait()
                continue

            if remaining_virtual_ms <= 0:
                return True

            sleep_sec = (remaining_virtual_ms / 1000.0) / self._speed
            if self._max_sleep_sec is not None:
                sleep_sec = min(sleep_sec, self._max_sleep_sec)

            used_speed = self._speed
            started_at = loop.time()
            wakeup.clear()
            try:
                await asyncio.wait_for(wakeup.wait(), timeout=sleep_sec)
            except TimeoutError:
                return not self._stop_requested and not self._seek_pending

            elapsed_wall_sec = max(0.0, loop.time() - started_at)
            # If max_sleep_sec capped the wait, count virtual progress proportionally to the wait.
            if self._max_sleep_sec is not None and sleep_sec >= self._max_sleep_sec:
                remaining_virtual_ms = 0.0
            else:
                remaining_virtual_ms = max(
                    0.0, remaining_virtual_ms - (elapsed_wall_sec * used_speed * 1000.0)
                )

        return False

    async def iter_frames(self) -> AsyncIterator[ReplayFrame]:
        """Yield ReplayFrame objects at speed-scaled intervals until finished or stopped."""
        prev_emitted_offset: int | None = None

        while not self._stop_requested:
            if self._index >= len(self._records):
                if self._loop:
                    self._index = 0
                    self._previous_snapshot = None
                    prev_emitted_offset = None
                else:
                    self._finished = True
                    return

            if self._seek_pending:
                self._seek_pending = False
                prev_emitted_offset = None

            idx = self._index
            record = self._records[idx]

            virtual_delay = (
                0 if prev_emitted_offset is None else max(0, record.offset_ms - prev_emitted_offset)
            )
            should_emit = await self._wait_scaled(virtual_delay)
            if self._stop_requested:
                return
            if not should_emit:
                # Interrupted by seek(); loop around to read new _index cleanly.
                continue

            snapshot: LiveTimingSnapshot | None = None
            delta: LiveTimingDelta | None = None
            if record.kind == ReplayRecordKind.SNAPSHOT:
                snapshot = record.to_snapshot(mark_replay_health=self._mark_replay_health)
                if (
                    self._previous_snapshot is not None
                    and snapshot.sequence > self._previous_snapshot.sequence
                ):
                    delta = compute_snapshot_delta(self._previous_snapshot, snapshot)
                self._previous_snapshot = snapshot
                self._current_snapshot = snapshot

            prev_emitted_offset = record.offset_ms
            self._index = idx + 1
            if self._index >= len(self._records) and not self._loop:
                self._finished = True

            yield ReplayFrame(index=idx, record=record, snapshot=snapshot, delta=delta)
