"""Tests for timing math helpers, CLI commands, and schema export artifacts."""

from __future__ import annotations

from pathlib import Path

import pytest

from mstint.cli import main as cli_main
from mstint.schema import (
    SERIES_CATALOG,
    FlagSeverity,
    GapType,
    GapValue,
    LiveTimingSnapshot,
    RaceControlMessage,
    SegmentStatus,
    SeriesId,
    TrackStatus,
    apply_snapshot_delta,
    compute_snapshot_delta,
    get_series_metadata,
)
from mstint.schema.export import render_json_schema, render_typescript_definitions
from mstint.schema.helpers import (
    classify_segment_status,
    compute_overall_best_lap,
    compute_overall_best_sectors,
    fahrenheit_to_celsius,
    format_duration_ms,
    format_gap,
    mph_to_kph,
    normalize_country_code,
    normalize_hex_color,
    parse_lap_time_ms,
    recalculate_class_positions,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DIR = REPO_ROOT / "fixtures" / "snapshots"


def test_series_catalog_covers_all_seven_series() -> None:
    assert set(SERIES_CATALOG.keys()) == set(SeriesId)
    for series_id in SeriesId:
        meta = get_series_metadata(series_id)
        assert meta.series_id == series_id
        assert meta.default_sector_count >= 2


def test_duration_and_gap_formatting() -> None:
    assert format_duration_ms(None) == "--"
    assert format_duration_ms(32100) == "32.100"
    assert format_duration_ms(92451) == "1:32.451"
    assert format_duration_ms(3723451) == "1:02:03.451"
    assert format_duration_ms(92451, include_hours=True) == "0:01:32.451"

    with pytest.raises(ValueError):
        format_duration_ms(-1)

    assert format_gap(GapValue(type=GapType.LEADER)) == "LEADER"
    assert format_gap(GapValue(type=GapType.NONE)) == "--"
    assert format_gap(GapValue(type=GapType.TIME, time_ms=4231)) == "+4.231"
    assert format_gap(GapValue(type=GapType.LAPS, laps_down=1)) == "+1 LAP"
    assert format_gap(GapValue(type=GapType.LAPS, laps_down=3)) == "+3 LAPS"


def test_unit_conversions() -> None:
    assert mph_to_kph(200.0) == 321.87
    assert fahrenheit_to_celsius(68.0) == 20.0
    with pytest.raises(ValueError):
        mph_to_kph(-5.0)


def test_best_lap_sector_classification_and_class_reindexing() -> None:
    wec = LiveTimingSnapshot.model_validate_json(
        (FIXTURES_DIR / "wec_lemans_race.json").read_bytes()
    )

    assert compute_overall_best_lap(wec.competitors) == 206910
    # S3 times across WEC competitors are 96952, 96810, 109500 -> minimum is 96810.
    assert compute_overall_best_sectors(wec.competitors) == [32100, 79400, 96810]

    assert classify_segment_status(None, 32100, 32100) == SegmentStatus.NONE
    assert classify_segment_status(32050, 32100, 32100) == SegmentStatus.OVERALL_BEST
    assert classify_segment_status(32150, 32200, 32100) == SegmentStatus.PERSONAL_BEST
    assert classify_segment_status(32400, 32200, 32100) == SegmentStatus.SLOWER

    # Reverse Hypercars and confirm re-indexing recalculates both position and classPosition.
    swapped = [wec.competitors[1], wec.competitors[0], wec.competitors[2]]
    reindexed = recalculate_class_positions(swapped)
    assert [c.entry_number for c in reindexed] == ["6", "51", "92"]
    assert [(c.position, c.class_position) for c in reindexed] == [(1, 1), (2, 2), (3, 1)]


def test_exported_json_schema_and_typescript_are_in_sync() -> None:
    json_schema_file = REPO_ROOT / "schemas" / "live_timing_snapshot.v1.schema.json"
    ts_types_file = REPO_ROOT / "packages" / "types" / "src" / "timing.ts"

    assert json_schema_file.exists(), "Run `mstint export-schema` to generate JSON Schema"
    assert ts_types_file.exists(), "Run `mstint export-schema` to generate TypeScript types"

    assert json_schema_file.read_text(encoding="utf-8") == render_json_schema()
    assert ts_types_file.read_text(encoding="utf-8") == render_typescript_definitions()


def test_cli_validate_and_inspect(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = cli_main(["validate", str(FIXTURES_DIR)])
    assert exit_code == 0
    out = capsys.readouterr().out
    assert "f1_monaco_race.json" in out
    assert "nascar_daytona_cup.json" in out

    exit_code = cli_main(["inspect", str(FIXTURES_DIR / "wec_lemans_race.json")])
    assert exit_code == 0
    inspect_out = capsys.readouterr().out
    assert "Alessandro Pier Guidi" in inspect_out
    assert "HYPERCAR" in inspect_out


def test_parse_lap_time_and_normalizers() -> None:
    assert parse_lap_time_ms("1:32.451") == 92451
    assert parse_lap_time_ms("32.45") == 32450
    assert parse_lap_time_ms("1:02:03.451") == 3723451
    assert parse_lap_time_ms("+0.412") == 412
    assert parse_lap_time_ms("--") is None
    assert parse_lap_time_ms(92451) == 92451

    with pytest.raises(ValueError):
        parse_lap_time_ms(-10)
    with pytest.raises(ValueError):
        parse_lap_time_ms("invalid")

    assert normalize_hex_color("e8002d") == "#E8002D"
    assert normalize_hex_color("not-a-color") == "#64748B"
    assert normalize_country_code("NED") == "NL"
    assert normalize_country_code("gb") == "GB"
    assert normalize_country_code("") is None


def test_snapshot_delta_round_trip_with_overtake_and_race_control() -> None:
    prev = LiveTimingSnapshot.model_validate_json(
        (FIXTURES_DIR / "f1_monaco_race.json").read_bytes()
    )

    p1_old = prev.competitors[0]
    p2_old = prev.competitors[1]

    # Simulate Piastri (P2) overtaking Leclerc (P1) plus track status & race control update.
    new_p1 = p2_old.model_copy(
        update={
            "position": 1,
            "class_position": 1,
            "gap_to_leader": GapValue(type=GapType.LEADER),
            "interval": GapValue(type=GapType.LEADER),
        }
    )
    new_p2 = p1_old.model_copy(
        update={
            "position": 2,
            "class_position": 2,
            "gap_to_leader": GapValue(type=GapType.TIME, time_ms=520),
            "interval": GapValue(type=GapType.TIME, time_ms=520),
        }
    )

    curr = prev.model_copy(
        update={
            "timestamp_ms": prev.timestamp_ms + 500,
            "sequence": prev.sequence + 1,
            "session": prev.session.model_copy(
                update={"status": TrackStatus.SC, "current_lap": 55}
            ),
            "competitors": [new_p1, new_p2, prev.competitors[2], prev.competitors[3]],
            "race_control": [
                *prev.race_control,
                RaceControlMessage(
                    id="rc-15",
                    timestamp_ms=prev.timestamp_ms + 400,
                    category="SAFETY_CAR",
                    severity=FlagSeverity.SAFETY,
                    message="SAFETY CAR DEPLOYED",
                    lap=55,
                ),
            ],
        }
    )

    delta = compute_snapshot_delta(prev, curr)
    assert delta.competitor_order == ["car-81", "car-16", "car-4", "car-23"]
    assert len(delta.competitors_upserted) == 2
    assert len(delta.race_control_added) == 1
    assert delta.session_patch["status"] == "SC"

    reconstructed = apply_snapshot_delta(prev, delta)
    assert reconstructed == curr
