"""FIA Formula 2 and Formula 3 SignalR adapters reusing shared open-wheel normalization."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mstint.adapters.f1 import F1Adapter
from mstint.schema.enums import SeriesId, SessionType
from mstint.schema.models import CompetitorTelemetry, F2Extra, F3Extra, SeriesExtra


class F2Adapter(F1Adapter):
    """FIA Formula 2 SignalR adapter tracking mandatory pit stops and Prime/Option tyres."""

    series_id = SeriesId.F2
    vehicle_class = "F2"
    default_manufacturer = "Dallara"
    default_event_title = "FIA Formula 2 Round"
    default_adapter_name = "fia-f2-signalr"

    def _build_series_extra(
        self,
        *,
        session_type: SessionType,
        telemetry: CompetitorTelemetry | None,
        stops: int,
        in_pit: bool,
        line: Mapping[str, Any],
    ) -> SeriesExtra:
        del telemetry
        mandatory_done = bool(
            line.get("MandatoryPitDone")
            if line.get("MandatoryPitDone") is not None
            else (session_type == SessionType.RACE and stops >= 1 and not in_pit)
        )
        return F2Extra(
            track_limits_warnings=int(line.get("TrackLimitsWarnings") or 0),
            mandatory_pit_done=mandatory_done,
        )


class F3Adapter(F1Adapter):
    """FIA Formula 3 SignalR adapter."""

    series_id = SeriesId.F3
    vehicle_class = "F3"
    default_manufacturer = "Dallara"
    default_event_title = "FIA Formula 3 Round"
    default_adapter_name = "fia-f3-signalr"

    def _build_series_extra(
        self,
        *,
        session_type: SessionType,
        telemetry: CompetitorTelemetry | None,
        stops: int,
        in_pit: bool,
        line: Mapping[str, Any],
    ) -> SeriesExtra:
        del session_type, telemetry, stops, in_pit
        return F3Extra(
            track_limits_warnings=int(line.get("TrackLimitsWarnings") or 0),
        )
