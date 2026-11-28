"""Tests for Phase 2 Race Replay Engine: recorder, async player, generator, CLI, and server."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mstint.cli import main as cli_main
from mstint.replay import (
    ReplayControlAction,
    ReplayControlRequest,
    ReplayEngine,
    ReplayRecordKind,
    SessionRecorder,
    build_sample_snapshots,
    create_replay_app,
    create_replay_app_from_engine,
    generate_sample_replay,
    load_replay_records,
    load_seed_snapshot,
    summarize_replay,
)
from mstint.schema import (
    LiveTimingDelta,
    LiveTimingSnapshot,
    SeriesId,
    apply_snapshot_delta,
)
from mstint.schema.enums import AdapterConnectionStatus

REPO_ROOT = Path(__file__).resolve().parents[1]
REPLAY_FIXTURES_DIR = REPO_ROOT / "fixtures" / "replays"


def test_session_recorder_writes_loads_and_appends(tmp_path: Path) -> None:
    seed = load_seed_snapshot(SeriesId.F1)
    snaps = build_sample_snapshots(seed, frame_count=4, step_ms=1000)
    jsonl_path = tmp_path / "race_sample.jsonl"

    with SessionRecorder(jsonl_path, series_id=SeriesId.F1) as rec:
        rec.record_snapshot(snaps[0], recorded_at_ms=1_700_000_000_000)
        rec.record_snapshot(snaps[1], recorded_at_ms=1_700_000_001_200)

    # Append mode must continue offset_ms monotonically from the existing recording.
    with SessionRecorder(jsonl_path, append=True) as rec:
        rec.record_snapshot(snaps[2], recorded_at_ms=1_700_000_002_500)
        rec.record_raw({"msg": "heartbeat"}, source="f1-signalr", recorded_at_ms=1_700_000_003_000)

    records = load_replay_records(jsonl_path, validate_snapshots=True)
    assert len(records) == 4
    assert [r.offset_ms for r in records] == [0, 1200, 2500, 3000]
    assert [r.kind for r in records] == [
        ReplayRecordKind.SNAPSHOT,
        ReplayRecordKind.SNAPSHOT,
        ReplayRecordKind.SNAPSHOT,
        ReplayRecordKind.RAW,
    ]

    meta = summarize_replay(records)
    assert meta.series_id == SeriesId.F1
    assert meta.session_id == seed.session.session_id
    assert meta.record_count == 4
    assert meta.snapshot_count == 3
    assert meta.raw_count == 1
    assert meta.duration_ms == 3000


def test_recorder_rejects_mismatched_series(tmp_path: Path) -> None:
    f1 = load_seed_snapshot(SeriesId.F1)
    wec = load_seed_snapshot(SeriesId.WEC)
    jsonl_path = tmp_path / "mismatch.jsonl"

    with SessionRecorder(jsonl_path) as rec:
        rec.record_snapshot(f1, recorded_at_ms=1000)
        with pytest.raises(ValueError, match="series_id"):
            rec.record_snapshot(wec, recorded_at_ms=2000)


@pytest.mark.parametrize("series_id", list(SeriesId))
def test_sample_generator_produces_valid_snapshots_for_all_series(
    tmp_path: Path, series_id: SeriesId
) -> None:
    out_path = tmp_path / f"{series_id.value}_sample.jsonl"
    records = generate_sample_replay(series_id, out_path, frame_count=6, step_ms=1000)
    assert len(records) == 6
    loaded = load_replay_records(out_path, validate_snapshots=True)
    assert len(loaded) == 6
    assert loaded[-1].offset_ms == 5000


def test_committed_replay_fixtures_load_cleanly() -> None:
    f1_records = load_replay_records(
        REPLAY_FIXTURES_DIR / "f1_monaco_sample.jsonl", validate_snapshots=True
    )
    wec_records = load_replay_records(
        REPLAY_FIXTURES_DIR / "wec_lemans_sample.jsonl", validate_snapshots=True
    )
    assert len(f1_records) >= 5
    assert len(wec_records) >= 5


def test_replay_engine_speed_scaling_and_deltas(tmp_path: Path) -> None:
    out_path = tmp_path / "f1_fast.jsonl"
    records = generate_sample_replay(SeriesId.F1, out_path, frame_count=5, step_ms=500)
    engine = ReplayEngine(records, speed=20.0, mark_replay_health=True)

    async def collect() -> tuple[float, list]:
        t0 = time.monotonic()
        frames = [frame async for frame in engine.iter_frames()]
        elapsed = time.monotonic() - t0
        return elapsed, frames

    elapsed, frames = asyncio.run(collect())
    # 2000ms total span at 20x speed should complete in ~0.10s (well under 0.6s).
    assert elapsed < 0.6
    assert len(frames) == 5
    assert frames[0].delta is None
    assert frames[0].snapshot is not None
    assert frames[0].snapshot.feed_health.status == AdapterConnectionStatus.REPLAY
    assert frames[1].delta is not None
    assert engine.status().finished is True


def test_replay_engine_seek_loop_and_pause_resume(tmp_path: Path) -> None:
    out_path = tmp_path / "wec_loop.jsonl"
    records = generate_sample_replay(SeriesId.WEC, out_path, frame_count=4, step_ms=200)
    engine = ReplayEngine(records, speed=20.0, loop=True, paused=True)

    async def run_controls() -> list[int]:
        seen_offsets: list[int] = []

        async def driver() -> None:
            await asyncio.sleep(0.02)
            engine.seek(400)
            engine.resume()
            await asyncio.sleep(0.15)
            engine.pause()
            engine.stop()

        task = asyncio.create_task(driver())
        async for frame in engine.iter_frames():
            seen_offsets.append(frame.record.offset_ms)
            if len(seen_offsets) >= 4:
                engine.stop()
                break
        await task
        return seen_offsets

    offsets = asyncio.run(run_controls())
    assert offsets[0] == 400
    assert 0 in offsets  # Wrapped cleanly via loop=True


def test_mock_server_rest_controls_and_websocket_delta_stream(tmp_path: Path) -> None:
    replay_file = tmp_path / "f1_server.jsonl"
    generate_sample_replay(SeriesId.F1, replay_file, frame_count=5, step_ms=400)

    # Start paused so the WebSocket client connects before frame 0 emits.
    app = create_replay_app(replay_file, speed=20.0, paused=True)

    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["replay"]["paused"] is True

        # Wrong series returns 404.
        assert client.get("/api/live/wec").status_code == 404
        # Before first frame is emitted while paused, returns 503.
        assert client.get("/api/live/f1").status_code == 503

        messages: list[dict] = []
        with client.websocket_connect("/ws/live/f1?mode=delta") as ws:
            ctrl = client.post(
                "/api/replay/control",
                json=ReplayControlRequest(
                    speed=40.0,
                    action=ReplayControlAction.RESUME,
                ).model_dump(by_alias=True, exclude_none=True),
            )
            assert ctrl.status_code == 200
            assert ctrl.json()["paused"] is False
            assert ctrl.json()["speed"] == 40.0

            for _ in range(5):
                messages.append(ws.receive_json())

        assert messages[0]["type"] == "snapshot"
        reconstructed = LiveTimingSnapshot.model_validate(messages[0]["payload"])
        for msg in messages[1:]:
            assert msg["type"] == "delta"
            delta = LiveTimingDelta.model_validate(msg["payload"])
            reconstructed = apply_snapshot_delta(reconstructed, delta)

        live_resp = client.get("/api/live/f1")
        assert live_resp.status_code == 200
        live_snap = LiveTimingSnapshot.model_validate(live_resp.json())
        assert live_snap.sequence == reconstructed.sequence
        assert live_snap == reconstructed


def test_mock_server_raw_websocket_mode(tmp_path: Path) -> None:
    raw_file = tmp_path / "raw_feed.jsonl"
    with SessionRecorder(raw_file, series_id=SeriesId.NASCAR, session_id="daytona-500") as rec:
        rec.record_raw({"lap": 10, "flag": "GREEN"}, source="nascar-poll", recorded_at_ms=1000)
        rec.record_raw({"lap": 11, "flag": "CAUTION"}, source="nascar-poll", recorded_at_ms=1200)

    records = load_replay_records(raw_file, validate_snapshots=False)
    engine = ReplayEngine(records, speed=20.0, paused=True)
    app = create_replay_app_from_engine(engine)

    with TestClient(app) as client, client.websocket_connect("/ws/live/nascar?mode=raw") as ws:
        client.post("/api/replay/control", json={"action": "resume", "speed": 40.0})
        first = ws.receive_json()
        second = ws.receive_json()

    assert first["type"] == "raw"
    assert first["payload"]["lap"] == 10
    assert second["type"] == "raw"
    assert second["payload"]["flag"] == "CAUTION"


def test_cli_replay_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out_file = tmp_path / "motogp_cli.jsonl"
    assert (
        cli_main(
            [
                "replay",
                "generate-sample",
                "motogp",
                "-o",
                str(out_file),
                "--frames",
                "3",
                "--step-ms",
                "200",
            ]
        )
        == 0
    )
    assert cli_main(["replay", "info", str(out_file)]) == 0
    assert cli_main(["replay", "run", str(out_file), "--speed", "20"]) == 0

    output = capsys.readouterr().out
    assert "Generated 3 motogp replay frames" in output
    assert "Duration:" in output
    assert "Marc Marquez" in output
