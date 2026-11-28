"""Canonical snapshot delta models for low-bandwidth WebSocket broadcasting (Phase 4 ready)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from pydantic import Field

from mstint.schema.enums import SeriesId
from mstint.schema.models import LiveTimingSnapshot, SchemaModel


class LiveTimingDelta(SchemaModel):
    """Minimal field-level patch transforming a previous LiveTimingSnapshot into the next."""

    schema_version: str = Field(min_length=1)
    series_id: SeriesId
    session_id: str = Field(min_length=1)
    timestamp_ms: int = Field(ge=0)
    sequence: int = Field(ge=1)
    session_patch: dict[str, Any] = Field(default_factory=dict)
    weather_patch: dict[str, Any] | None = None
    competitor_order: list[str] | None = None
    competitors_upserted: list[dict[str, Any]] = Field(default_factory=list)
    competitors_removed: list[str] = Field(default_factory=list)
    race_control_added: list[dict[str, Any]] = Field(default_factory=list)
    feed_health_patch: dict[str, Any] = Field(default_factory=dict)


def compute_snapshot_delta(
    previous: LiveTimingSnapshot,
    current: LiveTimingSnapshot,
) -> LiveTimingDelta:
    """Compute a minimal camelCase field-level delta between two LiveTimingSnapshot states."""
    if previous.series_id != current.series_id:
        raise ValueError("cannot compute delta across different series_id values")
    if previous.session.session_id != current.session.session_id:
        raise ValueError("cannot compute delta across different session_id values")
    if current.sequence <= previous.sequence:
        raise ValueError("current.sequence must be strictly greater than previous.sequence")

    prev_dump = previous.model_dump(mode="json", by_alias=True)
    curr_dump = current.model_dump(mode="json", by_alias=True)

    session_patch = {
        key: val
        for key, val in curr_dump["session"].items()
        if prev_dump["session"].get(key) != val
    }

    weather_patch: dict[str, Any] | None = None
    if prev_dump["weather"] != curr_dump["weather"]:
        if curr_dump["weather"] is None:
            weather_patch = {"__cleared__": True}
        elif prev_dump["weather"] is None:
            weather_patch = curr_dump["weather"]
        else:
            weather_patch = {
                key: val
                for key, val in curr_dump["weather"].items()
                if prev_dump["weather"].get(key) != val
            }

    prev_by_id = {comp["id"]: comp for comp in prev_dump["competitors"]}
    curr_by_id = {comp["id"]: comp for comp in curr_dump["competitors"]}

    prev_order = [comp["id"] for comp in prev_dump["competitors"]]
    curr_order = [comp["id"] for comp in curr_dump["competitors"]]
    competitor_order = curr_order if prev_order != curr_order else None

    upserted: list[dict[str, Any]] = []
    for comp in curr_dump["competitors"]:
        comp_id = comp["id"]
        prev_comp = prev_by_id.get(comp_id)
        if prev_comp is None:
            upserted.append(comp)
            continue
        changed = {key: val for key, val in comp.items() if prev_comp.get(key) != val}
        if changed:
            changed["id"] = comp_id
            upserted.append(changed)

    removed = [comp_id for comp_id in prev_by_id if comp_id not in curr_by_id]

    prev_rc_ids = {msg["id"] for msg in prev_dump["raceControl"]}
    rc_added = [msg for msg in curr_dump["raceControl"] if msg["id"] not in prev_rc_ids]

    feed_health_patch = {
        key: val
        for key, val in curr_dump["feedHealth"].items()
        if prev_dump["feedHealth"].get(key) != val
    }

    return LiveTimingDelta(
        schema_version=current.schema_version,
        series_id=current.series_id,
        session_id=current.session.session_id,
        timestamp_ms=current.timestamp_ms,
        sequence=current.sequence,
        session_patch=session_patch,
        weather_patch=weather_patch,
        competitor_order=competitor_order,
        competitors_upserted=upserted,
        competitors_removed=removed,
        race_control_added=rc_added,
        feed_health_patch=feed_health_patch,
    )


def apply_snapshot_delta(
    previous: LiveTimingSnapshot,
    delta: LiveTimingDelta,
) -> LiveTimingSnapshot:
    """Apply a LiveTimingDelta to a prior LiveTimingSnapshot and validate the result."""
    if previous.series_id != delta.series_id:
        raise ValueError("delta series_id does not match snapshot series_id")
    if previous.session.session_id != delta.session_id:
        raise ValueError("delta session_id does not match snapshot session_id")

    state = previous.model_dump(mode="json", by_alias=True)
    state["timestampMs"] = delta.timestamp_ms
    state["sequence"] = delta.sequence

    if delta.session_patch:
        state["session"].update(deepcopy(delta.session_patch))

    if delta.weather_patch is not None:
        if delta.weather_patch.get("__cleared__"):
            state["weather"] = None
        elif state["weather"] is None:
            state["weather"] = deepcopy(delta.weather_patch)
        else:
            state["weather"].update(deepcopy(delta.weather_patch))

    if delta.feed_health_patch:
        state["feedHealth"].update(deepcopy(delta.feed_health_patch))

    if delta.race_control_added:
        existing_ids = {msg["id"] for msg in state["raceControl"]}
        for msg in delta.race_control_added:
            if msg["id"] not in existing_ids:
                state["raceControl"].append(deepcopy(msg))

    by_id: dict[str, dict[str, Any]] = {comp["id"]: comp for comp in state["competitors"]}
    ordered_ids = [comp["id"] for comp in state["competitors"]]

    for removed_id in delta.competitors_removed:
        by_id.pop(removed_id, None)
        if removed_id in ordered_ids:
            ordered_ids.remove(removed_id)

    for patch in delta.competitors_upserted:
        comp_id = patch["id"]
        if comp_id in by_id:
            by_id[comp_id].update(deepcopy(patch))
        else:
            by_id[comp_id] = deepcopy(patch)
            ordered_ids.append(comp_id)

    final_order = delta.competitor_order if delta.competitor_order is not None else ordered_ids
    state["competitors"] = [by_id[comp_id] for comp_id in final_order]

    return LiveTimingSnapshot.model_validate(state)
