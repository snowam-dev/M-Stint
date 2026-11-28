"""CLI utilities for validating snapshots, exporting schemas, and inspecting timing data."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pydantic import ValidationError

from mstint.schema.export import write_schema_artifacts
from mstint.schema.helpers import format_duration_ms, format_gap, validate_snapshot_json
from mstint.schema.models import LiveTimingSnapshot


def _collect_json_files(targets: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw_target in targets:
        path = Path(raw_target)
        if path.is_dir():
            files.extend(sorted(path.glob("*.json")))
        else:
            files.append(path)
    return files


def _cmd_validate(targets: list[str]) -> int:
    files = _collect_json_files(targets)
    if not files:
        print("No JSON files matched.", file=sys.stderr)
        return 1

    failures = 0
    for path in files:
        try:
            snapshot = validate_snapshot_json(path.read_bytes())
        except (OSError, ValidationError) as exc:
            failures += 1
            print(f"[FAIL] {path}: {exc}", file=sys.stderr)
            continue
        print(
            f"[OK]   {path} | series={snapshot.series_id.value} "
            f"format={snapshot.session.timing_format.value} "
            f"status={snapshot.session.status.value} "
            f"competitors={len(snapshot.competitors)}"
        )

    return 1 if failures else 0


def _cmd_export_schema(root: str) -> int:
    repo_root = Path(root).resolve()
    json_path, ts_path = write_schema_artifacts(repo_root)
    print(f"Wrote JSON Schema: {json_path}")
    print(f"Wrote TypeScript types: {ts_path}")
    return 0


def _render_table(snapshot: LiveTimingSnapshot) -> str:
    header = (
        f"{snapshot.series_id.value.upper()} | {snapshot.event_name} — {snapshot.session.name} "
        f"[{snapshot.session.status.value}] ({snapshot.session.timing_format.value})"
    )
    lines = [
        header,
        "-" * len(header),
        (
            f"{'POS':>3} {'CLS':>8} {'NO':>4} {'DRIVER':<24} "
            f"{'GAP':>10} {'INT':>10} {'LAST':>10} {'BEST':>10} {'PTS/PIT':>7}"
        ),
    ]
    for comp in snapshot.competitors:
        pit_str = "PIT" if comp.pit.in_pit else f"{comp.pit.stops}P"
        lines.append(
            f"{comp.position:>3} "
            f"{comp.vehicle_class[:8]:>8} "
            f"{comp.entry_number:>4} "
            f"{comp.active_driver_name[:24]:<24} "
            f"{format_gap(comp.gap_to_leader):>10} "
            f"{format_gap(comp.interval):>10} "
            f"{format_duration_ms(comp.last_lap_ms):>10} "
            f"{format_duration_ms(comp.best_lap_ms):>10} "
            f"{pit_str:>7}"
        )
    return "\n".join(lines)


def _cmd_inspect(file_path: str) -> int:
    path = Path(file_path)
    snapshot = validate_snapshot_json(path.read_bytes())
    print(_render_table(snapshot))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mstint", description="M-Stint timing platform CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_p = subparsers.add_parser("validate", help="Validate snapshot JSON files")
    validate_p.add_argument("targets", nargs="+", help="JSON files or directories")

    export_p = subparsers.add_parser(
        "export-schema", help="Export JSON Schema and TypeScript types"
    )
    export_p.add_argument("--root", default=".", help="Repository root directory")

    inspect_p = subparsers.add_parser("inspect", help="Print a terminal timing tower for a fixture")
    inspect_p.add_argument("file", help="Path to a snapshot JSON file")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "validate":
        return _cmd_validate(args.targets)
    if args.command == "export-schema":
        return _cmd_export_schema(args.root)
    if args.command == "inspect":
        return _cmd_inspect(args.file)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
