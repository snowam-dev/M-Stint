"""Tests for Phase 3 series adapters, state merging, resilience, and offline normalization."""

from __future__ import annotations

import asyncio
import json
import random
from pathlib import Path

import httpx
import pytest
import websockets.asyncio.server as ws_server

from mstint.adapters import (
    ADAPTER_REGISTRY,
    AdapterHealthTracker,
    BackoffPolicy,
    F1Adapter,
    NASCARAdapter,
    create_adapter,
    decompress_zlib_stream,
    deep_merge_patch,
    encode_zlib_stream,
    get_adapter_class,
)
from mstint.cli import main as cli_main
from mstint.replay import SessionRecorder, load_replay_records
from mstint.schema import (
    AdapterConnectionStatus,
    CompetitorStatus,
    GapType,
    SegmentStatus,
    SeriesId,
    TimingFormat,
    TrackStatus,
    TyreCompound,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
REPLAY_FIXTURES_DIR = REPO_ROOT / "fixtures" / "replays"


def test_backoff_policy_and_health_tracker() -> None:
    policy = BackoffPolicy(
        initial_delay_sec=1.0,
        max_delay_sec=10.0,
        multiplier=2.0,
        jitter_ratio=0.0,
    )
    assert policy.delay_for_attempt(1) == 1.0
    assert policy.delay_for_attempt(2) == 2.0
    assert policy.delay_for_attempt(3) == 4.0
    assert policy.delay_for_attempt(5) == 10.0

    jittered = BackoffPolicy(initial_delay_sec=2.0, max_delay_sec=20.0, jitter_ratio=0.25)
    rng = random.Random(42)
    delay = jittered.delay_for_attempt(1, rng=rng)
    assert 1.5 <= delay <= 2.5

    tracker = AdapterHealthTracker("f1-signalr")
    assert tracker.status == AdapterConnectionStatus.DISCONNECTED
    tracker.mark_connected(message_ms=1000, latency_ms=42)
    assert tracker.status == AdapterConnectionStatus.CONNECTED
    assert tracker.to_feed_health().upstream_latency_ms == 42

    tracker.mark_failure("drop 1", will_retry=True)
    assert tracker.status == AdapterConnectionStatus.RECONNECTING
    tracker.mark_failure("drop 2", will_retry=True)
    tracker.mark_failure("drop 3", will_retry=True)
    assert tracker.status == AdapterConnectionStatus.DEGRADED
    assert tracker.total_reconnects == 3

    tracker.mark_connected(message_ms=2000)
    assert tracker.status == AdapterConnectionStatus.CONNECTED
    assert tracker.consecutive_failures == 0


def test_deep_merge_patch_and_zlib_round_trip() -> None:
    base = {
        "Lines": {
            "44": {
                "Position": "1",
                "Sectors": [
                    {"Value": "28.910", "PersonalFastest": True},
                    {"Value": "35.800", "PersonalFastest": False},
                    {"Value": "23.700", "PersonalFastest": True},
                ],
            }
        }
    }
    patch = {
        "Lines": {
            "44": {
                "Sectors": {
                    "1": {"Value": "35.410", "PersonalFastest": True},
                }
            }
        }
    }
    merged = deep_merge_patch(base, patch)
    sectors = merged["Lines"]["44"]["Sectors"]
    assert sectors[0]["Value"] == "28.910"
    assert sectors[1]["Value"] == "35.410"
    assert sectors[1]["PersonalFastest"] is True
    assert sectors[2]["Value"] == "23.700"

    sample = {"Lines": {"81": {"Position": "1", "NumberOfLaps": 19}}}
    encoded = encode_zlib_stream(sample)
    assert decompress_zlib_stream(encoded) == sample


def test_f1_adapter_state_merging_and_z_decompression_from_raw_fixture() -> None:
    records = load_replay_records(
        REPLAY_FIXTURES_DIR / "f1_signalr_raw_sample.jsonl",
        validate_snapshots=False,
    )
    adapter = F1Adapter()

    async def run_all() -> list:
        return [await adapter.normalize(rec.payload) for rec in records]

    snapshots = asyncio.run(run_all())
    assert len(snapshots) == 3

    snap1, snap2, snap3 = snapshots
    assert snap1.series_id == SeriesId.F1
    assert snap1.session.timing_format == TimingFormat.CIRCUIT_LAP
    assert snap1.session.current_lap == 18
    assert snap1.weather is not None
    assert snap1.weather.wind_speed_kph == 16.2
    assert snap1.competitors[0].entry_number == "44"
    assert snap1.competitors[2].gap_to_leader.type == GapType.LAPS
    assert snap1.competitors[2].gap_to_leader.laps_down == 1

    # Frame 2 merges Sector 2 personal best for #44 without losing Sector 1 or 3, and sets VSC.
    assert snap2.session.status == TrackStatus.VSC
    ham_s2 = snap2.competitors[0]
    assert ham_s2.sectors[0].time_ms == 28910
    assert ham_s2.sectors[1].time_ms == 35410
    assert ham_s2.sectors[1].status == SegmentStatus.PERSONAL_BEST
    assert ham_s2.sectors[2].time_ms == 23700

    # Frame 3 decompresses TimingData.z, CarData.z, Position.z and reflects Piastri overtake.
    assert snap3.session.status == TrackStatus.GREEN
    assert snap3.session.current_lap == 19
    assert snap3.competitors[0].entry_number == "81"
    assert snap3.competitors[0].telemetry is not None
    assert snap3.competitors[0].telemetry.speed_kph == 298.0
    assert snap3.competitors[0].telemetry.drs_active is True
    assert snap3.competitors[0].telemetry.x == 412.5
    assert snap3.competitors[1].entry_number == "44"
    assert snap3.competitors[1].status == CompetitorStatus.IN_PIT
    assert snap3.competitors[1].pit.in_pit is True


def test_f1_adapter_websocket_negotiation_reconnect_and_raw_recording(tmp_path: Path) -> None:
    raw_frames = [
        rec.payload
        for rec in load_replay_records(
            REPLAY_FIXTURES_DIR / "f1_signalr_raw_sample.jsonl",
            validate_snapshots=False,
        )
    ]

    async def scenario() -> tuple[list, int, Path]:
        connections = 0
        received_subscriptions: list[dict] = []

        async def handler(websocket) -> None:
            nonlocal connections
            connections += 1
            sub_msg = json.loads(await websocket.recv())
            received_subscriptions.append(sub_msg)

            if connections == 1:
                await websocket.send(json.dumps({}))  # SignalR keepalive ignored
                await websocket.send(json.dumps(raw_frames[0]))
                await websocket.close(code=1011)  # Drop mid-race
            else:
                await websocket.send(json.dumps(raw_frames[1]))
                await websocket.send(json.dumps(raw_frames[2]))
                await websocket.close(code=1000)

        def mock_negotiate(request: httpx.Request) -> httpx.Response:
            assert request.url.path.endswith("/signalr/negotiate")
            return httpx.Response(
                200,
                json={"ConnectionToken": "tok-123", "Url": "/signalr"},
                headers={"Set-Cookie": "AWSALB=abc; Path=/"},
            )

        rec_path = tmp_path / "captured_f1_raw.jsonl"
        async with ws_server.serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            adapter = F1Adapter(
                negotiate_url="https://mock.formula1.local/signalr/negotiate",
                ws_url=f"ws://127.0.0.1:{port}/signalr/connect",
                http_transport=httpx.MockTransport(mock_negotiate),
                backoff=BackoffPolicy(
                    initial_delay_sec=0.01,
                    max_delay_sec=0.05,
                    jitter_ratio=0.0,
                    max_attempts=2,
                ),
            )
            collected = []
            with SessionRecorder(rec_path) as recorder:
                adapter.recorder = recorder
                async for snap in adapter.stream_snapshots():
                    collected.append(snap)
                    if len(collected) == 3:
                        break
            await adapter.disconnect()

        assert len(received_subscriptions) == 2
        assert received_subscriptions[0]["M"] == "Subscribe"
        assert adapter.health.total_reconnects == 1
        return collected, connections, rec_path

    snapshots, connections, rec_path = asyncio.run(scenario())
    assert connections == 2
    assert len(snapshots) == 3
    assert snapshots[2].competitors[0].entry_number == "81"
    recorded = load_replay_records(rec_path, validate_snapshots=False)
    assert len(recorded) == 3


def test_nascar_adapter_polling_etag_units_and_overtime() -> None:
    raw_records = load_replay_records(
        REPLAY_FIXTURES_DIR / "nascar_poll_raw_sample.jsonl",
        validate_snapshots=False,
    )

    with pytest.raises(ValueError, match="violates minimum rate limit"):
        NASCARAdapter(poll_interval_sec=0.5)

    call_count = 0

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(
                200,
                json=raw_records[0].payload,
                headers={"ETag": '"v1"'},
            )
        if call_count == 2:
            assert request.headers.get("If-None-Match") == '"v1"'
            return httpx.Response(304)
        return httpx.Response(200, json=raw_records[1].payload, headers={"ETag": '"v2"'})

    adapter = NASCARAdapter(
        endpoint_url="https://mock.nascar.local/live-feed.json",
        poll_interval_sec=0.01,
        min_poll_interval_sec=0.0,
        transport=httpx.MockTransport(mock_handler),
    )

    async def poll_sequence() -> list:
        results = []
        await adapter.connect()
        try:
            for _ in range(3):
                raw = await adapter.fetch_once()
                if raw is not None:
                    results.append(await adapter.normalize(raw))
        finally:
            await adapter.disconnect()
        return results

    snaps = asyncio.run(poll_sequence())
    assert len(snaps) == 2

    stage2_snap, ot_snap = snaps
    assert stage2_snap.venue.length_meters == 4023
    assert stage2_snap.weather is not None
    assert stage2_snap.weather.air_temp_c == 22.8
    assert stage2_snap.weather.wind_speed_kph == 19.31
    assert stage2_snap.session.status == TrackStatus.CAUTION
    assert stage2_snap.session.stage is not None
    assert stage2_snap.session.stage.number == 2
    assert stage2_snap.competitors[0].speed_trap_kph == 318.97
    assert stage2_snap.competitors[0].tyres is not None
    assert stage2_snap.competitors[0].tyres.compound == TyreCompound.SLICK
    assert stage2_snap.competitors[1].gap_to_leader.type == GapType.LAPS
    assert stage2_snap.competitors[1].gap_to_leader.laps_down == 1

    # Frame 2 tests Overtime (lap 202 > 200) and multi-stint laps_led summation.
    assert ot_snap.session.current_lap == 202
    assert ot_snap.session.total_laps == 200
    assert ot_snap.session.stage is not None
    assert ot_snap.session.stage.is_overtime is True
    assert ot_snap.competitors[0].series_extra is not None
    assert ot_snap.competitors[0].series_extra.laps_led == 41  # (140-108+1) + (202-195+1)


def test_adapter_registry_and_cli_normalize(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert SeriesId.F1 in ADAPTER_REGISTRY
    assert SeriesId.NASCAR in ADAPTER_REGISTRY
    assert get_adapter_class(SeriesId.F1) is F1Adapter
    assert isinstance(create_adapter(SeriesId.F1), F1Adapter)

    with pytest.raises(KeyError, match="No adapter registered"):
        get_adapter_class(SeriesId.MOTOGP)

    norm_out = tmp_path / "f1_normalized.jsonl"
    code = cli_main(
        [
            "replay",
            "normalize",
            str(REPLAY_FIXTURES_DIR / "f1_signalr_raw_sample.jsonl"),
            "-o",
            str(norm_out),
        ]
    )
    assert code == 0
    assert "Normalized 3 f1 records" in capsys.readouterr().out
    normalized = load_replay_records(norm_out, validate_snapshots=True)
    assert len(normalized) == 3
    assert normalized[-1].to_snapshot().competitors[0].entry_number == "81"
