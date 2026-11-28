"""Tests for M-Stint Unified Motorsport Schema models and invariants."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from mstint.schema import (
    CompetitorEntry,
    CompetitorStatus,
    CompetitorType,
    DriverInfo,
    F1Extra,
    GapType,
    GapValue,
    LiveTimingSnapshot,
    MotoGPExtra,
    SegmentStatus,
    SegmentTime,
    SeriesId,
    SessionState,
    SessionType,
    TimingFormat,
    TrackStatus,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DIR = REPO_ROOT / "fixtures" / "snapshots"

EXPECTED_FIXTURES = {
    "f1_monaco_race.json": SeriesId.F1,
    "f2_silverstone_feature.json": SeriesId.F2,
    "f3_spa_sprint.json": SeriesId.F3,
    "motogp_mugello_race.json": SeriesId.MOTOGP,
    "wec_lemans_race.json": SeriesId.WEC,
    "wrc_finland_ss4.json": SeriesId.WRC,
    "nascar_daytona_cup.json": SeriesId.NASCAR,
}


@pytest.mark.parametrize(("filename", "expected_series"), list(EXPECTED_FIXTURES.items()))
def test_all_seven_series_fixtures_validate_and_round_trip(
    filename: str, expected_series: SeriesId
) -> None:
    raw_bytes = (FIXTURES_DIR / filename).read_bytes()
    snapshot = LiveTimingSnapshot.model_validate_json(raw_bytes)
    assert snapshot.series_id == expected_series
    assert len(snapshot.competitors) >= 2

    # Round-trip dump must preserve camelCase wire keys and produce an equal model.
    dumped = snapshot.model_dump(by_alias=True, mode="json")
    assert dumped == json.loads(raw_bytes)
    assert LiveTimingSnapshot.model_validate(dumped) == snapshot


def test_series_specific_capabilities_in_fixtures() -> None:
    wec = LiveTimingSnapshot.model_validate_json(
        (FIXTURES_DIR / "wec_lemans_race.json").read_bytes()
    )
    assert wec.session.timing_format == TimingFormat.CIRCUIT_TIMED
    assert wec.session.total_laps is None
    assert wec.session.time_remaining_ms == 45210000
    assert len(wec.competitors[0].drivers) == 3
    assert wec.competitors[2].vehicle_class == "LMGT3"
    assert wec.competitors[2].class_position == 1
    assert wec.competitors[2].position == 3

    motogp = LiveTimingSnapshot.model_validate_json(
        (FIXTURES_DIR / "motogp_mugello_race.json").read_bytes()
    )
    assert motogp.competitors[0].competitor_type == CompetitorType.MOTORCYCLE
    assert len(motogp.competitors[0].sectors) == 4
    assert motogp.competitors[0].tyres is not None
    assert motogp.competitors[0].tyres.front_compound != motogp.competitors[0].tyres.rear_compound

    wrc = LiveTimingSnapshot.model_validate_json(
        (FIXTURES_DIR / "wrc_finland_ss4.json").read_bytes()
    )
    assert wrc.session.timing_format == TimingFormat.RALLY_STAGE
    assert wrc.session.stage is not None
    assert wrc.session.stage.distance_meters == 32980
    assert len(wrc.competitors[0].drivers) == 2

    nascar = LiveTimingSnapshot.model_validate_json(
        (FIXTURES_DIR / "nascar_daytona_cup.json").read_bytes()
    )
    assert nascar.session.timing_format == TimingFormat.CIRCUIT_STAGE
    assert nascar.session.stage is not None
    assert nascar.session.stage.number == 2


def _load_f1_payload() -> dict:
    return json.loads((FIXTURES_DIR / "f1_monaco_race.json").read_text(encoding="utf-8"))


def test_rejects_negative_lap_time() -> None:
    payload = _load_f1_payload()
    payload["competitors"][0]["lastLapMs"] = -100
    with pytest.raises(ValidationError):
        LiveTimingSnapshot.model_validate(payload)


def test_rejects_invalid_team_color() -> None:
    payload = _load_f1_payload()
    payload["competitors"][0]["teamColor"] = "red"
    with pytest.raises(ValidationError):
        LiveTimingSnapshot.model_validate(payload)


def test_rejects_mismatched_series_extra() -> None:
    payload = _load_f1_payload()
    payload["competitors"][0]["seriesExtra"] = MotoGPExtra(long_lap_penalties_pending=1).model_dump(
        by_alias=True
    )
    with pytest.raises(ValidationError, match="does not match snapshot series_id"):
        LiveTimingSnapshot.model_validate(payload)


def test_rejects_non_sequential_positions() -> None:
    payload = _load_f1_payload()
    payload["competitors"][1]["position"] = 5
    with pytest.raises(ValidationError, match="ordered sequentially by position"):
        LiveTimingSnapshot.model_validate(payload)


def test_rejects_multiple_leaders() -> None:
    payload = _load_f1_payload()
    payload["competitors"][1]["gapToLeader"] = {"type": "LEADER", "timeMs": None, "lapsDown": None}
    with pytest.raises(ValidationError, match="only position 1 may have gap_to_leader"):
        LiveTimingSnapshot.model_validate(payload)


def test_rejects_rally_session_without_stage_metadata() -> None:
    with pytest.raises(ValidationError, match="stage metadata is required"):
        SessionState(
            session_id="ss1",
            name="SS1",
            type=SessionType.STAGE,
            timing_format=TimingFormat.RALLY_STAGE,
            status=TrackStatus.GREEN,
        )


def test_rejects_current_lap_exceeding_total_laps_outside_overtime() -> None:
    with pytest.raises(ValidationError, match="current_lap cannot exceed total_laps"):
        SessionState(
            session_id="race",
            name="Race",
            type=SessionType.RACE,
            timing_format=TimingFormat.CIRCUIT_LAP,
            status=TrackStatus.GREEN,
            current_lap=51,
            total_laps=50,
        )


def test_allows_overtime_laps_when_is_overtime_true() -> None:
    payload = json.loads((FIXTURES_DIR / "nascar_daytona_cup.json").read_text(encoding="utf-8"))
    payload["session"]["currentLap"] = 204
    payload["session"]["totalLaps"] = 200
    payload["session"]["stage"]["isOvertime"] = True
    snap = LiveTimingSnapshot.model_validate(payload)
    assert snap.session.current_lap == 204


def test_rejects_gap_value_invariants() -> None:
    with pytest.raises(ValidationError):
        GapValue(type=GapType.LEADER, time_ms=100)
    with pytest.raises(ValidationError):
        GapValue(type=GapType.TIME, time_ms=None)
    with pytest.raises(ValidationError):
        GapValue(type=GapType.LAPS, laps_down=None)


def test_rejects_segment_status_without_time() -> None:
    with pytest.raises(ValidationError, match="segment status must be NONE"):
        SegmentTime(index=1, label="S1", time_ms=None, status=SegmentStatus.OVERALL_BEST)


def test_rejects_invalid_competitor_driver_and_class_position() -> None:
    with pytest.raises(ValidationError, match="class_position cannot be greater"):
        CompetitorEntry(
            id="car-1",
            entry_number="1",
            competitor_type=CompetitorType.CAR,
            drivers=[
                DriverInfo(
                    id="d1",
                    name="Max Verstappen",
                    short_name="VER",
                    country_code="NL",
                    is_active=True,
                )
            ],
            active_driver_name="Max Verstappen",
            team_name="Red Bull Racing",
            team_color="#1E41FF",
            vehicle_class="F1",
            position=1,
            class_position=2,
            status=CompetitorStatus.RUNNING,
            gap_to_leader=GapValue(type=GapType.LEADER),
            interval=GapValue(type=GapType.LEADER),
            series_extra=F1Extra(),
        )

    with pytest.raises(ValidationError, match="active_driver_name"):
        CompetitorEntry(
            id="car-1",
            entry_number="1",
            competitor_type=CompetitorType.CAR,
            drivers=[
                DriverInfo(
                    id="d1",
                    name="Max Verstappen",
                    short_name="VER",
                    country_code="NL",
                    is_active=True,
                )
            ],
            active_driver_name="Someone Else",
            team_name="Red Bull Racing",
            team_color="#1E41FF",
            vehicle_class="F1",
            position=1,
            class_position=1,
            status=CompetitorStatus.RUNNING,
            gap_to_leader=GapValue(type=GapType.LEADER),
            interval=GapValue(type=GapType.LEADER),
        )
