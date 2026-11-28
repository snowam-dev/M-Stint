"""Base adapter interface implemented by every motorsport feed adapter."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any

from mstint.schema.enums import SeriesId
from mstint.schema.models import LiveTimingSnapshot


class SeriesAdapter(ABC):
    """Contract for Phase 3 series workers connecting upstream feeds to the normalizer."""

    series_id: SeriesId

    @abstractmethod
    async def connect(self) -> None:
        """Establish upstream connection or initialize polling client."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Close upstream connection and clean up resources."""

    @abstractmethod
    async def normalize(self, raw_payload: Mapping[str, Any]) -> LiveTimingSnapshot:
        """Convert a series-specific upstream payload into a validated LiveTimingSnapshot."""
