"""Series adapter registry and exports covering all 7 target motorsport series."""

from __future__ import annotations

from mstint.adapters.alkamel import AlKamelAdapter, WECAdapter
from mstint.adapters.base import PollingAdapter, SeriesAdapter
from mstint.adapters.f1 import F1_SIGNALR_TOPICS, F1Adapter
from mstint.adapters.formula_feeder import F2Adapter, F3Adapter
from mstint.adapters.motogp import MotoGPAdapter
from mstint.adapters.nascar import NASCARAdapter
from mstint.adapters.resilience import AdapterHealthTracker, BackoffPolicy
from mstint.adapters.state import decompress_zlib_stream, deep_merge_patch, encode_zlib_stream
from mstint.adapters.wrc import WRCAdapter
from mstint.schema.enums import SeriesId

ADAPTER_REGISTRY: dict[SeriesId, type[SeriesAdapter]] = {
    SeriesId.F1: F1Adapter,
    SeriesId.F2: F2Adapter,
    SeriesId.F3: F3Adapter,
    SeriesId.MOTOGP: MotoGPAdapter,
    SeriesId.WEC: WECAdapter,
    SeriesId.WRC: WRCAdapter,
    SeriesId.NASCAR: NASCARAdapter,
}


def get_adapter_class(series_id: SeriesId) -> type[SeriesAdapter]:
    """Return the registered SeriesAdapter class for a championship."""
    adapter_cls = ADAPTER_REGISTRY.get(series_id)
    if adapter_cls is None:
        supported = ", ".join(s.value for s in ADAPTER_REGISTRY)
        raise KeyError(
            f"No adapter registered for series {series_id.value!r}. "
            f"Currently available: {supported}"
        )
    return adapter_cls


def create_adapter(series_id: SeriesId, **kwargs: object) -> SeriesAdapter:
    """Instantiate the registered SeriesAdapter for a championship."""
    adapter_cls = get_adapter_class(series_id)
    return adapter_cls(**kwargs)  # type: ignore[arg-type]


__all__ = [
    "ADAPTER_REGISTRY",
    "AdapterHealthTracker",
    "AlKamelAdapter",
    "BackoffPolicy",
    "F1Adapter",
    "F1_SIGNALR_TOPICS",
    "F2Adapter",
    "F3Adapter",
    "MotoGPAdapter",
    "NASCARAdapter",
    "PollingAdapter",
    "SeriesAdapter",
    "WECAdapter",
    "WRCAdapter",
    "create_adapter",
    "decompress_zlib_stream",
    "deep_merge_patch",
    "encode_zlib_stream",
    "get_adapter_class",
]
