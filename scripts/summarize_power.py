#!/usr/bin/env python3
"""Render measured USB-power windows as compact Markdown tables.

The power campaign writes one ``run-<label>.json`` summary per window. This
script either renders the current artifacts or maintains a persistent history
registry that survives campaign reruns.

Typical use, from the repository root:

    python3 scripts/summarize_power.py
    python3 scripts/summarize_power.py --one-line
    python3 scripts/summarize_power.py --baseline DOFF --output measurements/summary.md
    python3 scripts/summarize_power.py --update-history measurements/power-history.jsonl \
        --output measurements/POWER_HISTORY.md
    python3 scripts/summarize_power.py --history measurements/power-history.jsonl --one-line

Pass ``--baseline`` to add delta columns against a label in the current summary.
``--one-line`` collapses every selected measurement into one compact line
instead of a table.
``--update-history`` appends newly measured runs (deduplicated by label and
start time) to a JSONL registry and renders the full table; ``--history``
renders an existing registry without changing it. The script never changes the
device; it only reads artifacts written by ``measure_usb_power.py`` or
``run_power_campaign.py``. No third-party Python packages are required.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Matrix labels first, then the historical 2026-11-29 ladder. Unknown labels are
# appended alphabetically so a future campaign still renders without edits.
LABEL_ORDER = [
    "P8",
    "P34",
    "P52",
    "P68",
    "P80",
    "S0",
    "S1",
    "S2",
    "DOFF",
    "DON",
    "L1",
    "L2",
    "L3",
    "L4",
    "W2",
    "W3",
    "B0",
    "B0-repeat",
    "C1",
    "C1-repeat",
]

# A window is accepted only when the meter stream was complete. The historical
# reports treat anything materially below 100 % coverage as invalid.
MIN_COVERAGE_PCT = 99.0


class Run:
    """One decoded measurement summary."""

    def __init__(self, label: str, path: Path, summary: dict[str, Any]) -> None:
        self.label = label
        self.path = path
        self.summary = summary

    @property
    def start_epoch(self) -> float:
        value = self.summary.get("start_epoch", 0.0)
        return float(value) if isinstance(value, (int, float)) else 0.0

    @property
    def average_ma(self) -> float | None:
        return _number(self.summary, "avg_ma")

    @property
    def average_mw(self) -> float | None:
        return _number(self.summary, "avg_mw")

    @property
    def validity(self) -> str:
        """Return ``ok`` or a compact list of failed run checks."""
        if self.summary.get("error"):
            return str(self.summary["error"])
        if self.summary.get("samples") == 0:
            return "no samples"

        problems: list[str] = []
        poll_failures = self.summary.get("poll_failures")
        bad_crc = self.summary.get("bad_crc")
        coverage = _number(self.summary, "sample_coverage_pct")

        if poll_failures not in (0, None):
            problems.append(f"poll failures {poll_failures}")
        if bad_crc not in (0, None):
            problems.append(f"bad CRC {bad_crc}")
        if coverage is not None and coverage < MIN_COVERAGE_PCT:
            problems.append(f"coverage {coverage:.1f} %")
        return "ok" if not problems else "; ".join(problems)


def _number(summary: dict[str, Any], key: str) -> float | None:
    value = summary.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def label_key(label: str, index: int) -> tuple[int, str, int]:
    try:
        position = LABEL_ORDER.index(label)
    except ValueError:
        position = len(LABEL_ORDER)
    return (position, label, index)


def load_runs(directory: Path) -> list[Run]:
    """Read every ``run-*.json`` summary, keeping the newest per label."""
    latest: dict[str, Run] = {}
    paths = sorted(directory.glob("run-*.json"))
    if not paths:
        raise FileNotFoundError(f"no run-*.json summaries in {directory}")

    for path in paths:
        try:
            summary = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"could not read measurement summary {path}: {error}") from error
        if not isinstance(summary, dict):
            raise ValueError(f"measurement summary {path} is not a JSON object")

        label = str(summary.get("label") or path.stem.removeprefix("run-")).upper()
        run = Run(label=label, path=path, summary=summary)
        previous = latest.get(label)
        if previous is None or run.start_epoch > previous.start_epoch:
            latest[label] = run

    return sorted(
        latest.values(),
        key=lambda run: label_key(run.label, paths.index(run.path)),
    )


def _format(value: float | None, digits: int, signed: bool = False) -> str:
    if value is None:
        return "—"
    pattern = f"{{:+.{digits}f}}" if signed else f"{{:.{digits}f}}"
    return pattern.format(value)


def _delta(run: Run, baseline: Run | None, attribute: str) -> float | None:
    if baseline is None or baseline is run:
        return None
    value = getattr(run, attribute)
    reference = getattr(baseline, attribute)
    if value is None or reference is None:
        return None
    return value - reference


def render_markdown(
    runs: list[Run], baseline_label: str | None = None, show_delta: bool = True
) -> str:
    """Render the runs as a compact GitHub-flavored Markdown table."""
    by_label = {run.label: run for run in runs}
    baseline = by_label.get(baseline_label) if baseline_label else None
    if show_delta and baseline_label and baseline is None:
        print(
            f"warning: baseline run {baseline_label} not found; omitting deltas",
            file=sys.stderr,
        )

    header = ["Run", "Avg mA", "Avg mW", "Energy Wh", "Check"]
    if show_delta and baseline is not None:
        header[4:4] = [f"Δ mA ({baseline.label})", f"Δ mW ({baseline.label})"]

    lines = [
        "| " + " | ".join(header) + " |",
        "|" + "|".join("---" for _ in header) + "|",
    ]
    for run in runs:
        row = [
            f"`{run.label}`",
            _format(run.average_ma, 2),
            _format(run.average_mw, 1),
            _format(_number(run.summary, "energy_wh"), 5),
        ]
        if show_delta and baseline is not None:
            row += [
                _format(_delta(run, baseline, "average_ma"), 2, signed=True),
                _format(_delta(run, baseline, "average_mw"), 1, signed=True),
            ]
        row.append(run.validity)
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines) + "\n"


def render_one_line(runs: list[Run]) -> str:
    """Render all runs as one compact line."""
    parts: list[str] = []
    for run in runs:
        part = (
            f"{run.label}: {_format(run.average_ma, 2)} mA / "
            f"{_format(run.average_mw, 1)} mW / "
            f"{_format(_number(run.summary, 'energy_wh'), 5)} Wh"
        )
        if run.validity != "ok":
            part += f" [{run.validity}]"
        parts.append(part)
    return " · ".join(parts) + "\n"


def render_history_one_line(records: list[dict[str, Any]]) -> str:
    """Render the whole history registry as one compact chronological line."""
    parts: list[str] = []
    for record in sorted(records, key=_history_sort_key):
        part = (
            f"{_history_date(record)} {record.get('label', '?')}: "
            f"{_format(_number(record, 'avg_ma'), 2)} mA / "
            f"{_format(_number(record, 'avg_mw'), 1)} mW / "
            f"{_format(_number(record, 'energy_wh'), 5)} Wh"
        )
        check = str(record.get("check") or "ok")
        if check != "ok":
            part += f" [{check}]"
        parts.append(part)
    return " · ".join(parts) + "\n"


def read_metadata(path: Path | None) -> dict[str, str]:
    """Read firmware and device identifiers used to stamp new history rows."""
    if path is None or not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"could not read metadata {path}: {error}") from error
    if not isinstance(data, dict):
        raise ValueError(f"metadata {path} is not a JSON object")

    metadata: dict[str, str] = {}
    firmware = data.get("firmware_version")
    device = data.get("device_id") or data.get("mac_address")
    if isinstance(firmware, str) and firmware:
        metadata["firmware"] = firmware
    if isinstance(device, str) and device:
        metadata["device"] = device
    return metadata


def record_key(record: dict[str, Any]) -> str:
    """Identify one measurement across repeated history updates."""
    label = str(record.get("label", "")).upper()
    start_epoch = record.get("start_epoch")
    if isinstance(start_epoch, (int, float)) and start_epoch > 0:
        return f"{label}@{float(start_epoch):.3f}"
    return f"{label}@samples:{record.get('samples', 'unknown')}"


def run_record(run: Run, metadata: dict[str, str]) -> dict[str, Any]:
    """Normalize one run summary into a durable history row."""
    start_epoch = run.start_epoch or None
    record: dict[str, Any] = {
        "label": run.label,
        "start_epoch": start_epoch,
        "window_seconds": _number(run.summary, "window_seconds"),
        "samples": run.summary.get("samples"),
        "avg_ma": run.average_ma,
        "avg_mw": run.average_mw,
        "energy_wh": _number(run.summary, "energy_wh"),
        "check": run.validity,
    }
    record.update(metadata)
    record["key"] = record_key(record)
    return record


def load_history(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL history registry."""
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"{path}:{line_number}: invalid JSON: {error}") from error
        if not isinstance(record, dict):
            raise ValueError(f"{path}:{line_number}: history row is not a JSON object")
        records.append(record)
    return records


def update_history(
    path: Path, runs: list[Run], metadata: dict[str, str]
) -> list[dict[str, Any]]:
    """Append unseen runs to the registry, then return the full history."""
    records = load_history(path)
    by_key = {record_key(record): record for record in records}

    for run in runs:
        record = run_record(run, metadata)
        key = record["key"]
        existing = by_key.get(key)
        if existing is None:
            records.append(record)
            by_key[key] = record
            continue
        # Fill provenance that an earlier import could not know, but never
        # overwrite an already recorded measurement.
        for field, value in record.items():
            if field == "key" or value in (None, ""):
                continue
            if existing.get(field) in (None, ""):
                existing[field] = value

    records.sort(key=_history_sort_key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(record, sort_keys=True) + "\n" for record in records),
        encoding="utf-8",
    )
    return records


def _history_sort_key(record: dict[str, Any]) -> tuple[float, str]:
    start_epoch = record.get("start_epoch")
    epoch = float(start_epoch) if isinstance(start_epoch, (int, float)) else float("inf")
    return (epoch, str(record.get("label", "")))


def _history_date(record: dict[str, Any]) -> str:
    start_epoch = record.get("start_epoch")
    if not isinstance(start_epoch, (int, float)) or start_epoch <= 0:
        return "—"
    return datetime.fromtimestamp(start_epoch, timezone.utc).strftime("%Y-%m-%d %H:%M")


def render_history_markdown(records: list[dict[str, Any]]) -> str:
    """Render the persistent history as a chronological Markdown table."""
    header = [
        "Date (UTC)",
        "Firmware",
        "Device",
        "Run",
        "Window s",
        "Avg mA",
        "Avg mW",
        "Energy Wh",
        "Check",
    ]
    lines = [
        "# Power measurement history",
        "",
        "| " + " | ".join(header) + " |",
        "|" + "|".join("---" for _ in header) + "|",
    ]
    for record in sorted(records, key=_history_sort_key):
        window = _number(record, "window_seconds")
        row = [
            _history_date(record),
            str(record.get("firmware") or "—"),
            str(record.get("device") or "—"),
            f"`{record.get('label', '?')}`",
            f"{window:.0f}" if window is not None else "—",
            _format(_number(record, "avg_ma"), 2),
            _format(_number(record, "avg_mw"), 1),
            _format(_number(record, "energy_wh"), 5),
            str(record.get("check") or "—"),
        ]
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Render measured power windows as a compact Markdown table.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=Path("measurements"),
        help="directory holding run-*.json summaries (default: measurements)",
    )
    parser.add_argument(
        "--baseline",
        default=None,
        help="run label used for the delta columns (default: none)",
    )
    parser.add_argument(
        "--history",
        type=Path,
        metavar="FILE",
        help="render an existing JSONL history registry instead of current runs",
    )
    parser.add_argument(
        "--update-history",
        type=Path,
        metavar="FILE",
        help="append current run summaries to a JSONL history registry, then render it",
    )
    parser.add_argument(
        "--metadata",
        type=Path,
        default=Path("measurements/baseline-status.json"),
        help="JSON snapshot supplying firmware/device for new history rows",
    )
    parser.add_argument(
        "--one-line",
        action="store_true",
        help="render all selected measurements as one compact line",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="write the table to this file instead of stdout",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.history and args.update_history:
        print("error: use --history or --update-history, not both", file=sys.stderr)
        return 1

    try:
        if args.update_history:
            runs = load_runs(args.dir)
            metadata = read_metadata(args.metadata)
            records = update_history(args.update_history, runs, metadata)
            table = (
                render_history_one_line(records)
                if args.one_line
                else render_history_markdown(records)
            )
        elif args.history:
            records = load_history(args.history)
            table = (
                render_history_one_line(records)
                if args.one_line
                else render_history_markdown(records)
            )
        else:
            runs = load_runs(args.dir)
            table = (
                render_one_line(runs)
                if args.one_line
                else render_markdown(runs, args.baseline)
            )
    except (FileNotFoundError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(table, encoding="utf-8")
    else:
        sys.stdout.write(table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
