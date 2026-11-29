"""Deterministic multi-frame replay sample generator for offline development."""

from __future__ import annotations

from pathlib import Path

from mstint.replay.models import ReplayRecord
from mstint.replay.recorder import SessionRecorder
from mstint.schema.enums import CompetitorStatus, FlagSeverity, SeriesId, TrackStatus
from mstint.schema.helpers import (
    classify_segment_status,
    compute_overall_best_lap,
    compute_overall_best_sectors,
    recalculate_class_positions,
)
from mstint.schema.hub import resolve_repo_path
from mstint.schema.models import (
    CompetitorEntry,
    GapType,
    GapValue,
    LiveTimingSnapshot,
    RaceControlMessage,
)

DEFAULT_FIXTURES_DIR = resolve_repo_path("fixtures", "snapshots", anchor=Path(__file__))

_FIXTURE_BY_SERIES: dict[SeriesId, str] = {
    SeriesId.F1: "f1_monaco_race.json",
    SeriesId.F2: "f2_silverstone_feature.json",
    SeriesId.F3: "f3_spa_sprint.json",
    SeriesId.MOTOGP: "motogp_mugello_race.json",
    SeriesId.WEC: "wec_lemans_race.json",
    SeriesId.WRC: "wrc_finland_ss4.json",
    SeriesId.NASCAR: "nascar_daytona_cup.json",
}


def load_seed_snapshot(
    series_id: SeriesId,
    *,
    fixtures_dir: Path | None = None,
) -> LiveTimingSnapshot:
    """Load the reference fixture snapshot for a given series."""
    root = fixtures_dir or resolve_repo_path("fixtures", "snapshots", anchor=Path(__file__))
    fixture_path = root / _FIXTURE_BY_SERIES[series_id]
    return LiveTimingSnapshot.model_validate_json(fixture_path.read_bytes())


def _refresh_gaps_and_sectors(
    competitors: list[CompetitorEntry],
    previous_personal_bests: dict[str, dict[int, int]],
) -> list[CompetitorEntry]:
    """Re-index positions, update sector colors, and keep P1/P2 gaps consistent."""
    reindexed = recalculate_class_positions(competitors)
    overall_best_sectors = compute_overall_best_sectors(reindexed)

    updated: list[CompetitorEntry] = []
    for idx, comp in enumerate(reindexed):
        pb_map = previous_personal_bests.setdefault(comp.id, {})
        new_sectors = []
        for seg in comp.sectors:
            overall_best = (
                overall_best_sectors[seg.index - 1]
                if seg.index - 1 < len(overall_best_sectors)
                else None
            )
            personal_best = pb_map.get(seg.index)
            status = classify_segment_status(seg.time_ms, personal_best, overall_best)
            if seg.time_ms is not None and (personal_best is None or seg.time_ms < personal_best):
                pb_map[seg.index] = seg.time_ms
            new_sectors.append(seg.model_copy(update={"status": status}))

        if idx == 0:
            gap = GapValue(type=GapType.LEADER)
            interval = GapValue(type=GapType.LEADER)
        elif comp.gap_to_leader.type == GapType.LEADER:
            # Previously P1, now overtaken into P2.
            gap = GapValue(type=GapType.TIME, time_ms=420)
            interval = GapValue(type=GapType.TIME, time_ms=420)
        else:
            gap = comp.gap_to_leader
            interval = comp.interval

        updated.append(
            comp.model_copy(
                update={
                    "sectors": new_sectors,
                    "gap_to_leader": gap,
                    "interval": interval,
                }
            )
        )
    return updated


def build_sample_snapshots(
    seed: LiveTimingSnapshot,
    *,
    frame_count: int = 10,
    step_ms: int = 1500,
) -> list[LiveTimingSnapshot]:
    """Generate a realistic sequence of evolving LiveTimingSnapshot frames from a seed snapshot."""
    if frame_count < 2:
        raise ValueError("frame_count must be at least 2")
    if step_ms <= 0:
        raise ValueError("step_ms must be positive")

    snapshots: list[LiveTimingSnapshot] = []
    personal_bests: dict[str, dict[int, int]] = {
        comp.id: {seg.index: seg.time_ms for seg in comp.sectors if seg.time_ms is not None}
        for comp in seed.competitors
    }

    current = seed
    overtake_frame = frame_count // 2
    caution_frame = max(2, frame_count - 3)

    for frame_idx in range(frame_count):
        if frame_idx == 0:
            snapshots.append(current)
            continue

        ts_ms = current.timestamp_ms + step_ms
        seq = current.sequence + 1

        next_session = current.session.model_copy(
            update={
                "elapsed_ms": (
                    current.session.elapsed_ms + step_ms
                    if current.session.elapsed_ms is not None
                    else None
                ),
                "time_remaining_ms": (
                    max(0, current.session.time_remaining_ms - step_ms)
                    if current.session.time_remaining_ms is not None
                    else None
                ),
            }
        )

        competitors = list(current.competitors)

        # Progress P2 slightly faster each frame until overtake, tightening the gap.
        if len(competitors) >= 2:
            p1 = competitors[0]
            p2 = competitors[1]

            if frame_idx < overtake_frame and p2.gap_to_leader.type == GapType.TIME:
                assert p2.gap_to_leader.time_ms is not None
                new_gap = max(120, p2.gap_to_leader.time_ms - 350)
                new_sectors = [
                    seg.model_copy(
                        update={
                            "time_ms": max(1000, seg.time_ms - 120)
                            if seg.time_ms is not None and seg.index == 1
                            else seg.time_ms
                        }
                    )
                    for seg in p2.sectors
                ]
                new_best = max(1000, p2.best_lap_ms - 120) if p2.best_lap_ms is not None else None
                competitors[1] = p2.model_copy(
                    update={
                        "gap_to_leader": GapValue(type=GapType.TIME, time_ms=new_gap),
                        "interval": GapValue(type=GapType.TIME, time_ms=new_gap),
                        "best_lap_ms": new_best,
                        "sectors": new_sectors,
                    }
                )
            elif frame_idx == overtake_frame and p1.vehicle_class == p2.vehicle_class:
                # Execute clean P1/P2 overtake within the same class.
                competitors[0], competitors[1] = p2, p1
                competitors[0] = competitors[0].model_copy(
                    update={
                        "gap_to_leader": GapValue(type=GapType.LEADER),
                        "interval": GapValue(type=GapType.LEADER),
                    }
                )
                competitors[1] = competitors[1].model_copy(
                    update={
                        "gap_to_leader": GapValue(type=GapType.TIME, time_ms=310),
                        "interval": GapValue(type=GapType.TIME, time_ms=310),
                    }
                )
                if next_session.current_lap is not None and (
                    next_session.total_laps is None
                    or next_session.current_lap < next_session.total_laps
                ):
                    next_session = next_session.model_copy(
                        update={"current_lap": next_session.current_lap + 1}
                    )

        # Simulate brief yellow/caution neutralization near the end of the stint.
        next_rc = list(current.race_control)
        if frame_idx == caution_frame:
            next_session = next_session.model_copy(update={"status": TrackStatus.YELLOW})
            next_rc.append(
                RaceControlMessage(
                    id=f"rc-replay-{seq}",
                    timestamp_ms=ts_ms,
                    category="FLAG",
                    severity=FlagSeverity.YELLOW,
                    message="YELLOW FLAG - BRIEF INCIDENT CLEARED",
                    lap=next_session.current_lap,
                    sector=2 if next_session.overall_best_sectors_ms else None,
                    entry_numbers=[],
                ),
            )
        elif frame_idx == frame_count - 1:
            next_session = next_session.model_copy(update={"status": TrackStatus.GREEN})
            # Ensure no invalid status/pit mismatch remains if any car entered/exited pit.
            if competitors and competitors[0].status == CompetitorStatus.IN_PIT:
                competitors[0] = competitors[0].model_copy(
                    update={
                        "status": CompetitorStatus.RUNNING,
                        "pit": competitors[0].pit.model_copy(update={"in_pit": False}),
                    }
                )

        competitors = _refresh_gaps_and_sectors(competitors, personal_bests)
        overall_best_lap = compute_overall_best_lap(competitors)
        overall_best_sectors = compute_overall_best_sectors(competitors)

        # Preserve SegmentStatus.INVALID if any fixture ever used it; otherwise use computed.
        if next_session.overall_best_sectors_ms:
            next_session = next_session.model_copy(
                update={
                    "overall_best_lap_ms": overall_best_lap or next_session.overall_best_lap_ms,
                    "overall_best_sectors_ms": overall_best_sectors,
                }
            )
        elif overall_best_lap is not None:
            next_session = next_session.model_copy(update={"overall_best_lap_ms": overall_best_lap})

        next_feed = current.feed_health.model_copy(update={"last_upstream_message_ms": ts_ms})
        current = LiveTimingSnapshot.model_validate(
            current.model_copy(
                update={
                    "timestamp_ms": ts_ms,
                    "sequence": seq,
                    "session": next_session,
                    "competitors": competitors,
                    "race_control": next_rc,
                    "feed_health": next_feed,
                }
            ).model_dump(mode="python")
        )
        snapshots.append(current)

    return snapshots


def generate_sample_replay(
    series_id: SeriesId,
    output_path: Path | str,
    *,
    frame_count: int = 10,
    step_ms: int = 1500,
    fixtures_dir: Path | None = None,
) -> list[ReplayRecord]:
    """Generate and persist a multi-frame JSONL replay sample for a target series."""
    seed = load_seed_snapshot(series_id, fixtures_dir=fixtures_dir)
    snapshots = build_sample_snapshots(seed, frame_count=frame_count, step_ms=step_ms)

    records: list[ReplayRecord] = []
    with SessionRecorder(
        output_path,
        series_id=seed.series_id,
        session_id=seed.session.session_id,
    ) as recorder:
        for snap in snapshots:
            records.append(recorder.record_snapshot(snap, recorded_at_ms=snap.timestamp_ms))
    return records
