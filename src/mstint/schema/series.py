"""Championship catalog describing timing semantics across all supported series."""

from dataclasses import dataclass

from mstint.schema.enums import CompetitorType, SeriesId, TimingFormat


@dataclass(frozen=True, slots=True)
class SeriesMetadata:
    """Static series configuration used by normalizers, validators, and UI defaults."""

    series_id: SeriesId
    display_name: str
    short_name: str
    competitor_type: CompetitorType
    default_timing_format: TimingFormat
    default_sector_count: int
    sector_label_prefix: str
    classes: tuple[str, ...]
    supports_multi_driver: bool
    supports_dual_tyres: bool
    speed_source_unit: str
    upstream_source_hint: str


SERIES_CATALOG: dict[SeriesId, SeriesMetadata] = {
    SeriesId.F1: SeriesMetadata(
        series_id=SeriesId.F1,
        display_name="Formula 1",
        short_name="F1",
        competitor_type=CompetitorType.CAR,
        default_timing_format=TimingFormat.CIRCUIT_LAP,
        default_sector_count=3,
        sector_label_prefix="S",
        classes=("F1",),
        supports_multi_driver=False,
        supports_dual_tyres=False,
        speed_source_unit="kph",
        upstream_source_hint="F1 SignalR live timing stream / FastF1",
    ),
    SeriesId.F2: SeriesMetadata(
        series_id=SeriesId.F2,
        display_name="FIA Formula 2",
        short_name="F2",
        competitor_type=CompetitorType.CAR,
        default_timing_format=TimingFormat.CIRCUIT_LAP,
        default_sector_count=3,
        sector_label_prefix="S",
        classes=("F2",),
        supports_multi_driver=False,
        supports_dual_tyres=False,
        speed_source_unit="kph",
        upstream_source_hint="FIA F2 SignalR live timing feed",
    ),
    SeriesId.F3: SeriesMetadata(
        series_id=SeriesId.F3,
        display_name="FIA Formula 3",
        short_name="F3",
        competitor_type=CompetitorType.CAR,
        default_timing_format=TimingFormat.CIRCUIT_LAP,
        default_sector_count=3,
        sector_label_prefix="S",
        classes=("F3",),
        supports_multi_driver=False,
        supports_dual_tyres=False,
        speed_source_unit="kph",
        upstream_source_hint="FIA F3 SignalR live timing feed",
    ),
    SeriesId.MOTOGP: SeriesMetadata(
        series_id=SeriesId.MOTOGP,
        display_name="MotoGP",
        short_name="MotoGP",
        competitor_type=CompetitorType.MOTORCYCLE,
        default_timing_format=TimingFormat.CIRCUIT_LAP,
        default_sector_count=4,
        sector_label_prefix="T",
        classes=("MOTOGP",),
        supports_multi_driver=False,
        supports_dual_tyres=True,
        speed_source_unit="kph",
        upstream_source_hint="Dorna MotoGP live timing feed",
    ),
    SeriesId.WEC: SeriesMetadata(
        series_id=SeriesId.WEC,
        display_name="FIA World Endurance Championship",
        short_name="WEC",
        competitor_type=CompetitorType.CAR,
        default_timing_format=TimingFormat.CIRCUIT_TIMED,
        default_sector_count=3,
        sector_label_prefix="S",
        classes=("HYPERCAR", "LMP2", "LMGT3"),
        supports_multi_driver=True,
        supports_dual_tyres=False,
        speed_source_unit="kph",
        upstream_source_hint="Al Kamel Systems FIA WEC JSON/WS feed",
    ),
    SeriesId.WRC: SeriesMetadata(
        series_id=SeriesId.WRC,
        display_name="FIA World Rally Championship",
        short_name="WRC",
        competitor_type=CompetitorType.RALLY_CREW,
        default_timing_format=TimingFormat.RALLY_STAGE,
        default_sector_count=4,
        sector_label_prefix="Split ",
        classes=("RALLY1", "RALLY2", "RALLY3"),
        supports_multi_driver=True,
        supports_dual_tyres=False,
        speed_source_unit="kph",
        upstream_source_hint="WRC live stage timing / split endpoints",
    ),
    SeriesId.NASCAR: SeriesMetadata(
        series_id=SeriesId.NASCAR,
        display_name="NASCAR Cup Series",
        short_name="NASCAR",
        competitor_type=CompetitorType.CAR,
        default_timing_format=TimingFormat.CIRCUIT_STAGE,
        default_sector_count=2,
        sector_label_prefix="Seg ",
        classes=("CUP",),
        supports_multi_driver=False,
        supports_dual_tyres=False,
        speed_source_unit="mph_to_kph",
        upstream_source_hint="NASCAR live-feed JSON polling",
    ),
}


def get_series_metadata(series_id: SeriesId) -> SeriesMetadata:
    """Return static catalog metadata for a supported series."""
    return SERIES_CATALOG[series_id]
