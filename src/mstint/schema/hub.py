"""Shared Global Motorsport Hub payload builder for live engine and replay servers."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from mstint.schema.enums import SeriesId
from mstint.schema.models import LiveTimingSnapshot
from mstint.schema.series import SERIES_CATALOG


def resolve_repo_path(*parts: str, anchor: Path | None = None) -> Path:
    """Resolve a repository-relative path for both editable and site-packages installs."""
    candidates: list[Path] = [Path.cwd()]
    base = (anchor or Path(__file__)).resolve()
    candidates.extend(base.parents)
    for root in candidates:
        candidate = root.joinpath(*parts)
        if candidate.exists():
            return candidate
    return Path.cwd().joinpath(*parts)


def summarize_live_snapshot(snap: LiveTimingSnapshot) -> dict[str, Any]:
    """Convert a LiveTimingSnapshot into a compact Global Hub live-now entry."""
    return {
        "seriesId": snap.series_id.value,
        "eventId": snap.event_id,
        "eventName": snap.event_name,
        "sessionId": snap.session.session_id,
        "sessionName": snap.session.name,
        "status": snap.session.status.value,
        "timingFormat": snap.session.timing_format.value,
        "currentLap": snap.session.current_lap,
        "totalLaps": snap.session.total_laps,
        "timeRemainingMs": snap.session.time_remaining_ms,
        "leaderName": snap.competitors[0].active_driver_name if snap.competitors else None,
        "leaderTeamColor": snap.competitors[0].team_color if snap.competitors else None,
        "competitorCount": len(snap.competitors),
        "timestampMs": snap.timestamp_ms,
    }


def build_hub_payload(
    *,
    live_snapshots: Sequence[LiveTimingSnapshot],
    scheduled_sessions: Sequence[Any],
    available_series: Collection[SeriesId] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build the `/api/hub` payload consumed by LiveNowBanner and UpcomingCalendar."""
    current_time = (now or datetime.now(UTC)).astimezone(UTC)
    registered = set(available_series) if available_series is not None else set(SeriesId)

    upcoming_items: list[dict[str, Any]] = []
    for sess in scheduled_sessions:
        if isinstance(sess, dict):
            upcoming_items.append(sess)
            continue
        if sess.ends_at + timedelta(minutes=sess.post_window_minutes) >= current_time:
            upcoming_items.append(
                {
                    **sess.model_dump(mode="json", by_alias=True),
                    "isActiveWindow": sess.is_active_at(current_time),
                }
            )

    return {
        "generatedAt": current_time.isoformat(),
        "liveNow": [summarize_live_snapshot(snap) for snap in live_snapshots],
        "upcomingWeekend": upcoming_items,
        "supportedSeries": [
            {
                "seriesId": meta.series_id.value,
                "displayName": meta.display_name,
                "shortName": meta.short_name,
                "classes": list(meta.classes),
                "adapterAvailable": meta.series_id in registered,
            }
            for meta in SERIES_CATALOG.values()
        ],
    }
