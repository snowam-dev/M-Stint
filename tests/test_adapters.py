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
    F2Adapter,
    F3Adapter,
    MotoGPAdapter,
    NASCARAdapter,
    WECAdapter,
    WRCAdapter,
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
    CompetitorType,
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
    assert set(ADAPTER_REGISTRY.keys()) == set(SeriesId)
    assert get_adapter_class(SeriesId.F1) is F1Adapter
    assert get_adapter_class(SeriesId.F2) is F2Adapter
    assert get_adapter_class(SeriesId.F3) is F3Adapter
    assert get_adapter_class(SeriesId.WEC) is WECAdapter
    assert get_adapter_class(SeriesId.MOTOGP) is MotoGPAdapter
    assert get_adapter_class(SeriesId.WRC) is WRCAdapter
    assert get_adapter_class(SeriesId.NASCAR) is NASCARAdapter
    assert isinstance(create_adapter(SeriesId.F1), F1Adapter)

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


def test_f2_and_f3_adapters_reuse_signalr_pipeline() -> None:
    f2_adapter = F2Adapter()
    f3_adapter = F3Adapter()
    raw_f2 = {
        "SessionInfo": {
            "Key": 202601,
            "Name": "Feature Race",
            "Type": "Race",
            "SessionStatus": "Started",
            "Meeting": {
                "Key": 501,
                "Name": "Silverstone",
                "Location": "Silverstone",
                "Country": {"Code": "GBR"},
                "Circuit": {"ShortName": "Silverstone"},
            },
        },
        "TrackStatus": {"Status": "1"},
        "LapCount": {"CurrentLap": 14, "TotalLaps": 29},
        "DriverList": {
            "1": {
                "FullName": "Arvid Lindblad",
                "Tla": "LIN",
                "TeamName": "Campos",
                "TeamColour": "FF6A00",
                "CountryCode": "GBR",
            },
        },
        "TimingData": {
            "Lines": {
                "1": {
                    "Position": "1",
                    "NumberOfLaps": 14,
                    "NumberOfPitStops": 1,
                    "InPit": False,
                    "LastLapTime": {"Value": "1:42.100"},
                    "BestLapTime": {"Value": "1:41.800"},
                    "Sectors": [{"Value": "30.100", "OverallFastest": True}],
                }
            }
        },
        "TimingAppData": {
            "Lines": {"1": {"GridPos": "2", "Stints": {"0": {"Compound": "PRIME", "TotalLaps": 6}}}}
        },
    }

    async def run() -> tuple:
        return await f2_adapter.normalize(raw_f2), await f3_adapter.normalize(raw_f2)

    f2_snap, f3_snap = asyncio.run(run())
    assert f2_snap.series_id == SeriesId.F2
    assert f2_snap.competitors[0].vehicle_class == "F2"
    assert f2_snap.competitors[0].tyres is not None
    assert f2_snap.competitors[0].tyres.compound == TyreCompound.PRIME
    assert f2_snap.competitors[0].series_extra is not None
    assert f2_snap.competitors[0].series_extra.mandatory_pit_done is True

    assert f3_snap.series_id == SeriesId.F3
    assert f3_snap.competitors[0].vehicle_class == "F3"


def test_wec_alkamel_motogp_and_wrc_adapters() -> None:
    wec_adapter = WECAdapter(poll_interval_sec=3.0)
    motogp_adapter = MotoGPAdapter(poll_interval_sec=2.0)
    wrc_adapter = WRCAdapter(poll_interval_sec=4.0)

    wec_payload = {
        "event": {
            "event_id": "wec-lemans",
            "name": "24 Hours of Le Mans",
            "circuit": "Le Mans",
            "country_code": "FR",
        },
        "session": {
            "session_id": "race",
            "name": "Race",
            "type": "RACE",
            "status": "FCY",
            "remaining": "12:33:30",
            "current_lap": 142,
        },
        "entries": [
            {
                "number": "51",
                "position": 1,
                "class": "HYPERCAR",
                "class_position": 1,
                "team": "Ferrari AF Corse",
                "team_color": "#E8002D",
                "manufacturer": "Ferrari",
                "homologation": "LMH",
                "state": "RUN",
                "laps": 142,
                "last_lap": "3:28.452",
                "best_lap": "3:26.910",
                "s1": "32.100",
                "s2": "1:19.400",
                "s3": "1:36.952",
                "pit_stops": 12,
                "tyre_compound": "MEDIUM",
                "virtual_energy_pct": 44.8,
                "drivers": [
                    {
                        "name": "Alessandro Pier Guidi",
                        "country": "IT",
                        "rating": "PLATINUM",
                        "active": True,
                    },
                    {
                        "name": "James Calado",
                        "country": "GB",
                        "rating": "PLATINUM",
                        "active": False,
                    },
                ],
            },
            {
                "number": "92",
                "position": 2,
                "class": "LMGT3",
                "class_position": 1,
                "team": "Manthey",
                "team_color": "#16A34A",
                "manufacturer": "Porsche",
                "homologation": "LMGT3",
                "state": "RUN",
                "gap_laps": 12,
                "interval_laps": 12,
                "laps": 130,
                "last_lap": "3:56.810",
                "best_lap": "3:55.190",
                "s1": "36.910",
                "s2": "1:30.400",
                "s3": "1:49.500",
                "pit_stops": 10,
                "tyre_compound": "MEDIUM",
                "drivers": [
                    {
                        "name": "Richard Lietz",
                        "country": "AT",
                        "rating": "PLATINUM",
                        "active": True,
                    }
                ],
            },
        ],
    }

    motogp_payload = {
        "head": {
            "event_id": "mgp-mugello",
            "event_name": "Italian GP",
            "circuit_name": "Mugello",
            "country_code": "IT",
            "current_lap": 14,
            "total_laps": 23,
            "status": "GREEN",
        },
        "riders": [
            {
                "pos": 1,
                "rider_number": "93",
                "rider_name": "Marc Marquez",
                "country": "ES",
                "team": "Ducati Lenovo Team",
                "bike": "Ducati",
                "laps": 14,
                "last_lap": "1:45.612",
                "best_lap": "1:45.432",
                "sectors": {"t1": "26.310", "t2": "22.510", "t3": "29.890", "t4": "26.902"},
                "front_tyre": "H",
                "rear_tyre": "M",
                "top_speed_kph": 361.4,
            },
            {
                "pos": 2,
                "rider_number": "63",
                "rider_name": "Francesco Bagnaia",
                "country": "IT",
                "team": "Ducati Lenovo Team",
                "bike": "Ducati",
                "status": "CRASH",
                "gap_first": "0.412",
                "gap_prev": "0.412",
                "laps": 13,
                "sectors": {"t1": "26.420", "t2": "22.410"},
                "front_tyre": "M",
                "rear_tyre": "M",
                "long_lap_pending": 1,
            },
        ],
    }

    wrc_payload = {
        "rally": {
            "event_id": "wrc-finland",
            "name": "Rally Finland",
            "location": "Jyvaskyla",
            "country_code": "FI",
            "surface": "GRAVEL",
        },
        "stage": {
            "number": 4,
            "name": "Ouninpohja 1",
            "total_stages": 20,
            "distance_km": 32.98,
            "status": "RUNNING",
        },
        "crews": [
            {
                "overall_pos": 1,
                "car_number": "69",
                "driver": "Kalle Rovanpera",
                "driver_country": "FI",
                "codriver": "Jonne Halttunen",
                "codriver_country": "FI",
                "team": "Toyota GAZOO Racing",
                "manufacturer": "Toyota",
                "class": "RALLY1",
                "status": "STAGE_FINISHED",
                "stages_completed": 4,
                "stage_time": "15:04.210",
                "overall_time": "53:04.920",
                "splits": ["3:31.400", "7:22.800", "11:18.100", "15:04.210"],
                "tyre_compound": "GRAVEL_SOFT",
                "stage_pos": 1,
            },
            {
                "overall_pos": 2,
                "car_number": "11",
                "driver": "Thierry Neuville",
                "driver_country": "BE",
                "codriver": "Martijn Wydaeghe",
                "codriver_country": "BE",
                "team": "Hyundai Motorsport",
                "manufacturer": "Hyundai",
                "class": "RALLY1",
                "status": "ON_STAGE",
                "overall_gap": "14.600",
                "overall_diff_prev": "14.600",
                "penalty_ms": 10000,
                "splits": ["3:32.900", "7:25.100"],
                "tyre_compound": "GRAVEL_HARD",
            },
        ],
    }

    async def run() -> tuple:
        return (
            await wec_adapter.normalize(wec_payload),
            await motogp_adapter.normalize(motogp_payload),
            await wrc_adapter.normalize(wrc_payload),
        )

    wec_snap, mgp_snap, wrc_snap = asyncio.run(run())

    assert wec_snap.session.timing_format == TimingFormat.CIRCUIT_TIMED
    assert wec_snap.session.status == TrackStatus.FCY
    assert wec_snap.competitors[0].active_driver_name == "Alessandro Pier Guidi"
    assert len(wec_snap.competitors[0].drivers) == 2
    assert wec_snap.competitors[1].class_position == 1
    assert wec_snap.competitors[1].gap_to_leader.type == GapType.LAPS

    assert mgp_snap.competitors[0].competitor_type == CompetitorType.MOTORCYCLE
    assert len(mgp_snap.competitors[0].sectors) == 4
    assert mgp_snap.competitors[0].tyres is not None
    assert mgp_snap.competitors[0].tyres.front_compound == TyreCompound.HARD
    assert mgp_snap.competitors[0].tyres.rear_compound == TyreCompound.MEDIUM
    assert mgp_snap.competitors[1].status == CompetitorStatus.CRASHED

    assert wrc_snap.session.timing_format == TimingFormat.RALLY_STAGE
    assert wrc_snap.session.stage is not None
    assert wrc_snap.session.stage.distance_meters == 32980
    assert len(wrc_snap.competitors[0].drivers) == 2
    assert wrc_snap.competitors[0].sectors[0].is_cumulative is True
    assert wrc_snap.competitors[1].penalty_time_ms == 10000

