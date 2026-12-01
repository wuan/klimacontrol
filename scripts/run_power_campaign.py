#!/usr/bin/env python3
"""Run selected USB-power windows with the matching API configuration.

This is a host-side campaign wrapper. It snapshots the device configuration,
applies one load-ladder setting, waits for the restart/warm-up, runs
``measure_usb_power.py`` for the full window, and restores the baseline before
the next run.

It deliberately does not reconfigure firmware, flash the board, or change the
meter wiring. The unit must already be flashed with the target release; B0
still needs the power-only wiring described in ``measurements/README.md``.

Typical use, from the repository root, outside an agent turn:

    python3 scripts/run_power_campaign.py \
        --device http://192.168.110.243 \
        --runs P8 P34 P52 P68 P80 S0 S1 S2 DOFF DON --force --matrix-baseline

The 10-minute window is the default. ``--matrix-baseline`` sets the display off
(the documented matrix baseline) before snapshotting and restores the
pre-campaign display state at the end; the stored WiFi TX-power and sleep-mode
values remain the recorded baseline. With ``--force`` the baseline-value series
(``P8``, ``S2``, ``DOFF``) are measured without further changes, so every
exposed WiFi TX-power value, sleep mode and display state gets its own artifact.
``DON`` is the display-on comparison.

B0/C1 are accepted but do not apply an API setting:
    --runs B0 B0-repeat C1 C1-repeat

No third-party Python packages are required.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "KlimaControl"
CONFIG_ENDPOINTS = ("status", "display", "settings/energy", "mqtt", "about", "measurements")
WIFI_KEYS = ("wifi_power", "wifi_sleep_mode")

# B0/C1 are baseline/console runs and need no API patch. The other entries apply
# exactly one setting and restore only the keys they changed.
RUN_SPECS: dict[str, dict[str, Any] | None] = {
    "B0": None,
    "B0-repeat": None,
    "C1": None,
    "C1-repeat": None,
    "L1": {"endpoint": "display", "patch": {"interval": 10}, "restore": ("interval",)},
    "L2": {
        "endpoint": "settings/energy",
        "patch": {"led_dark_after_s": 0},
        "restore": ("led_dark_after_s",),
    },
    "L3": {"endpoint": "mqtt", "patch": {"interval": 5}, "restore": ("interval",)},
    "L4": {"endpoint": "display", "patch": {"enabled": False}, "restore": ("enabled",)},
    "W2": {
        "endpoint": "settings/energy",
        "patch": {"wifi_power": 80},
        "restore": ("wifi_power",),
    },
    "W3": {
        "endpoint": "settings/energy",
        "patch": {"wifi_sleep_mode": 1},
        "restore": ("wifi_sleep_mode",),
    },
    # Full energy-option matrix. With display off as the matrix baseline, P8,
    # S2 and DOFF match the baseline and are measured with --force so each
    # setting has its own series/artifact; DON is the display-on comparison.
    "P8": {
        "endpoint": "settings/energy",
        "patch": {"wifi_power": 8},
        "restore": ("wifi_power",),
    },
    "P34": {
        "endpoint": "settings/energy",
        "patch": {"wifi_power": 34},
        "restore": ("wifi_power",),
    },
    "P52": {
        "endpoint": "settings/energy",
        "patch": {"wifi_power": 52},
        "restore": ("wifi_power",),
    },
    "P68": {
        "endpoint": "settings/energy",
        "patch": {"wifi_power": 68},
        "restore": ("wifi_power",),
    },
    "P80": {
        "endpoint": "settings/energy",
        "patch": {"wifi_power": 80},
        "restore": ("wifi_power",),
    },
    "S0": {
        "endpoint": "settings/energy",
        "patch": {"wifi_sleep_mode": 0},
        "restore": ("wifi_sleep_mode",),
    },
    "S1": {
        "endpoint": "settings/energy",
        "patch": {"wifi_sleep_mode": 1},
        "restore": ("wifi_sleep_mode",),
    },
    "S2": {
        "endpoint": "settings/energy",
        "patch": {"wifi_sleep_mode": 2},
        "restore": ("wifi_sleep_mode",),
    },
    "DON": {
        "endpoint": "display",
        "patch": {"enabled": True},
        "restore": ("enabled",),
    },
    "DOFF": {
        "endpoint": "display",
        "patch": {"enabled": False},
        "restore": ("enabled",),
    },
}

# Display-off is the documented matrix baseline. WiFi TX power and sleep mode
# are the stored baseline values (recorded, not forced), so the sweep reflects
# the unit's deployment. ``--matrix-baseline`` applies this before snapshotting
# and restores the pre-campaign display state after the last run.
MATRIX_BASELINE: dict[str, dict[str, Any]] = {
    "display": {"enabled": False},
}


class CampaignError(RuntimeError):
    """A campaign precondition or device operation failed."""


class MeasurementError(CampaignError):
    """A measurement window failed and may succeed when repeated."""


def parse_runs(values: list[str]) -> list[str]:
    """Expand comma-separated run names while preserving order."""
    runs: list[str] = []
    for value in values:
        for token in value.split(","):
            name = token.strip().upper()
            if name:
                runs.append(name)
    return runs


def api_url(base: str, endpoint: str) -> str:
    return base.rstrip("/") + "/api/" + endpoint.lstrip("/")


def request_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 5.0,
) -> dict[str, Any]:
    headers: dict[str, str] = {}
    data: bytes | None = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        headers[CSRF_HEADER] = CSRF_VALUE
        data = json.dumps(payload).encode("utf-8")

    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except HTTPError as error:
        raise CampaignError(f"{method} {url} failed with HTTP {error.code}") from error
    except URLError as error:
        raise CampaignError(f"{method} {url} failed: {error.reason}") from error

    if not body:
        return {}
    try:
        value = json.loads(body)
    except json.JSONDecodeError as error:
        raise CampaignError(f"{method} {url} returned non-JSON data") from error
    if not isinstance(value, dict):
        raise CampaignError(f"{method} {url} returned a non-object JSON value")
    return value


def api_get(base: str, endpoint: str, timeout: float) -> dict[str, Any]:
    return request_json("GET", api_url(base, endpoint), timeout=timeout)


def api_post(
    base: str,
    endpoint: str,
    payload: dict[str, Any],
    timeout: float,
) -> dict[str, Any]:
    return request_json("POST", api_url(base, endpoint), payload=payload, timeout=timeout)


def wait_for_api(
    base: str,
    timeout: float,
    poll: float,
    api_timeout: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            return api_get(base, "status", api_timeout)
        except CampaignError as error:
            last_error = error
            time.sleep(poll)
    raise CampaignError(f"device API did not return within {timeout:.0f}s: {last_error}")


def wait_for_values(
    base: str,
    endpoint: str,
    expected: dict[str, Any],
    timeout: float,
    poll: float,
    api_timeout: float,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_value: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        try:
            value = api_get(base, endpoint, api_timeout)
        except CampaignError:
            time.sleep(poll)
            continue
        last_value = value
        if all(value.get(key) == wanted for key, wanted in expected.items()):
            return value
        time.sleep(poll)
    raise CampaignError(
        f"{endpoint} did not reach {expected} within {timeout:.0f}s; last value: {last_value}"
    )


def wait_for_restart(
    base: str,
    uptime_before: int | None,
    timeout: float,
    poll: float,
    api_timeout: float,
) -> dict[str, Any]:
    """Wait until the device has rebooted and its API is reachable again."""
    if uptime_before is None:
        raise CampaignError("device did not report uptime_ms before restart")
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            about = api_get(base, "about", api_timeout)
        except CampaignError as error:
            last_error = error
            time.sleep(poll)
            continue
        uptime = about.get("uptime_ms")
        if isinstance(uptime, int) and uptime < uptime_before:
            return about
        time.sleep(poll)
    raise CampaignError(
        f"device did not restart within {timeout:.0f}s"
        + (f": {last_error}" if last_error is not None else "")
    )


def api_post_wifi(
    base: str,
    endpoint: str,
    payload: dict[str, Any],
    api_timeout: float,
    restart_timeout: float,
    poll: float,
) -> dict[str, Any]:
    """POST a WiFi setting, retrying while the device is restarting."""
    deadline = time.monotonic() + restart_timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            return api_post(base, endpoint, payload, api_timeout)
        except CampaignError as error:
            last_error = error
            time.sleep(poll)
    raise CampaignError(f"POST {endpoint} did not succeed: {last_error}")


def snapshot_config(
    base: str,
    output_dir: Path,
    api_timeout: float,
) -> dict[str, dict[str, Any]]:
    snapshots: dict[str, dict[str, Any]] = {}
    for endpoint in CONFIG_ENDPOINTS:
        value = api_get(base, endpoint, api_timeout)
        snapshots[endpoint] = value
        filename = "baseline-" + endpoint.replace("/", "-") + ".json"
        (output_dir / filename).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    return snapshots


def patch_matches(spec: dict[str, Any], baseline: dict[str, dict[str, Any]]) -> bool:
    endpoint = spec["endpoint"]
    return all(
        baseline.get(endpoint, {}).get(key) == wanted
        for key, wanted in spec["patch"].items()
    )


def restore_patch(spec: dict[str, Any], baseline: dict[str, dict[str, Any]]) -> dict[str, Any]:
    endpoint = spec["endpoint"]
    return {
        key: baseline[endpoint][key]
        for key in spec["restore"]
    }


def board_cdc_present(lsusb_output: str) -> bool:
    return "239a:8111" in lsusb_output or "303a:0002" in lsusb_output


def meter_ready(path: Path) -> bool:
    """Return whether the meter node exists and can be opened read/write."""
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError:
        return False
    os.close(fd)
    return True


def meter_usb_present() -> bool | None:
    """Return whether lsusb lists the JT-UM120, or None if lsusb is absent."""
    try:
        result = subprocess.run(
            ["lsusb"],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return None
    return "2e3c:5558" in result.stdout


def meter_error(path: Path) -> str:
    """Build an actionable message for a missing or unusable meter node."""
    usb_present = meter_usb_present()
    if usb_present is False:
        return (
            f"meter node {path} is not available and lsusb does not list the "
            "JT-UM120 (2e3c:5558); replug the meter and retry"
        )
    if path.exists():
        return (
            f"meter node {path} exists but cannot be opened; the udev symlink "
            "may be stale, so replug the meter or reload the hidraw rules"
        )
    return f"meter node {path} is not available; replug the meter and retry"


def wait_for_meter(path: Path, timeout: float, poll: float) -> None:
    """Wait for the meter node to appear (or become usable) after a replug."""
    if meter_ready(path):
        return
    deadline = time.monotonic() + timeout
    announced = False
    last_notice = time.monotonic()
    while time.monotonic() < deadline:
        if not announced:
            print(f"[campaign] waiting up to {timeout:.0f}s for meter node {path}")
            announced = True
        elif time.monotonic() - last_notice >= 60.0:
            print(f"[campaign] still waiting for meter node {path}")
            last_notice = time.monotonic()
        time.sleep(poll)
        if meter_ready(path):
            print(f"[campaign] meter node {path} is available")
            return
    raise CampaignError(meter_error(path))


def check_b0_wiring() -> None:
    try:
        result = subprocess.run(
            ["lsusb"],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        print("[campaign] warning: lsusb not found; cannot verify B0 has no board CDC")
        return
    if board_cdc_present(result.stdout):
        raise CampaignError(
            "B0 requires the QT Py CDC to be absent, but lsusb still shows "
            "239a:8111 or 303a:0002. Use the power-only wiring before running B0."
        )


def apply_patch(
    base: str,
    spec: dict[str, Any],
    api_timeout: float,
    restart_timeout: float,
    poll: float,
) -> None:
    endpoint = spec["endpoint"]
    patch = spec["patch"]
    if endpoint == "settings/energy" and any(key in patch for key in WIFI_KEYS):
        before = api_get(base, "about", api_timeout).get("uptime_ms")
        api_post_wifi(base, endpoint, patch, api_timeout, restart_timeout, poll)
        wait_for_restart(base, before, restart_timeout, poll, api_timeout)
    else:
        api_post(base, endpoint, patch, api_timeout)
    wait_for_values(base, endpoint, patch, restart_timeout, poll, api_timeout)


def restore_baseline(
    base: str,
    spec: dict[str, Any],
    baseline: dict[str, dict[str, Any]],
    api_timeout: float,
    restart_timeout: float,
    poll: float,
) -> None:
    endpoint = spec["endpoint"]
    patch = restore_patch(spec, baseline)
    if endpoint == "settings/energy" and any(key in patch for key in WIFI_KEYS):
        before = api_get(base, "about", api_timeout).get("uptime_ms")
        api_post_wifi(base, endpoint, patch, api_timeout, restart_timeout, poll)
        wait_for_restart(base, before, restart_timeout, poll, api_timeout)
    else:
        api_post(base, endpoint, patch, api_timeout)
    wait_for_values(base, endpoint, patch, restart_timeout, poll, api_timeout)


def establish_matrix_baseline(
    base: str,
    api_timeout: float,
    restart_timeout: float,
    poll: float,
) -> dict[str, dict[str, Any]]:
    """Apply MATRIX_BASELINE and return the settings that must be restored."""
    changed: dict[str, dict[str, Any]] = {}
    try:
        for endpoint, patch in MATRIX_BASELINE.items():
            current = api_get(base, endpoint, api_timeout)
            original = {key: current.get(key) for key in patch}
            if all(current.get(key) == value for key, value in patch.items()):
                continue
            changed[endpoint] = original
            print(f"[campaign] matrix baseline: {endpoint} {patch}")
            apply_patch(
                base,
                {"endpoint": endpoint, "patch": patch},
                api_timeout,
                restart_timeout,
                poll,
            )
    except CampaignError:
        if changed:
            restore_matrix_baseline(base, changed, api_timeout, restart_timeout, poll)
        raise
    return changed


def restore_matrix_baseline(
    base: str,
    changed: dict[str, dict[str, Any]],
    api_timeout: float,
    restart_timeout: float,
    poll: float,
) -> None:
    """Put back the settings that establish_matrix_baseline() replaced."""
    for endpoint, patch in changed.items():
        print(f"[campaign] restore pre-campaign {endpoint} {patch}")
        apply_patch(
            base,
            {"endpoint": endpoint, "patch": patch},
            api_timeout,
            restart_timeout,
            poll,
        )


def logger_command(
    logger: Path,
    meter: str,
    seconds: int,
    output_csv: Path,
    output_json: Path,
    label: str,
) -> list[str]:
    return [
        sys.executable,
        str(logger),
        "--seconds",
        str(seconds),
        "--output",
        str(output_csv),
        "--summary",
        str(output_json),
        "--label",
        label,
        "--device",
        meter,
    ]


def run_logger(command: list[str]) -> dict[str, Any]:
    process = subprocess.Popen(command)
    try:
        return_code = process.wait()
    except KeyboardInterrupt:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
        raise
    if return_code != 0:
        raise MeasurementError(
            f"measurement logger exited with status {return_code}"
        )
    return {}


def read_summary(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CampaignError(f"could not read measurement summary {path}: {error}") from error
    if not isinstance(value, dict):
        raise CampaignError(f"measurement summary {path} is not a JSON object")
    return value


def run_one(
    base: str,
    label: str,
    baseline: dict[str, dict[str, Any]],
    output_dir: Path,
    logger: Path,
    meter: str | Path,
    seconds: int,
    warmup: int,
    api_timeout: float,
    restart_timeout: float,
    poll: float,
    force: bool = False,
    retries: int = 0,
    meter_wait: float = 0.0,
) -> dict[str, Any]:
    spec = RUN_SPECS[label]
    matches = spec is not None and patch_matches(spec, baseline)
    applied = False
    if spec is None:
        if label.startswith("B0"):
            check_b0_wiring()
        print(f"[campaign] {label}: no API change")
    elif matches and not force:
        print(f"[campaign] {label}: baseline already matches {spec['patch']}; skipped")
        return {"label": label, "status": "skipped", "reason": "baseline already matches"}
    elif matches:
        print(
            f"[campaign] {label}: baseline already matches {spec['patch']}; "
            "measuring baseline series"
        )
    else:
        print(f"[campaign] {label}: applying {spec['endpoint']} {spec['patch']}")

    output_csv = output_dir / f"run-{label}.csv"
    output_json = output_dir / f"run-{label}.json"
    summary: dict[str, Any] | None = None
    last_error: Exception | None = None
    measured = False
    meter_path = Path(meter)
    attempts = retries + 1

    try:
        if spec is not None and not matches:
            applied = True
            apply_patch(base, spec, api_timeout, restart_timeout, poll)

        print(f"[campaign] {label}: warm-up {warmup}s")
        time.sleep(warmup)

        for attempt in range(1, attempts + 1):
            if attempt == 1 and not meter_ready(meter_path):
                last_error = MeasurementError(meter_error(meter_path))
            else:
                command = logger_command(
                    logger, str(meter_path), seconds, output_csv, output_json, label
                )
                suffix = f" (attempt {attempt}/{attempts})" if attempts > 1 else ""
                print(f"[campaign] {label}: measuring {seconds}s{suffix}")
                try:
                    run_logger(command)
                    summary = read_summary(output_json)
                    if summary.get("error") or summary.get("samples") == 0:
                        detail = summary.get("error") or "no samples decoded"
                        raise MeasurementError(
                            f"measurement window rejected: {detail}"
                        )
                    measured = True
                    break
                except MeasurementError as error:
                    last_error = error
                    try:
                        summary = read_summary(output_json)
                    except CampaignError:
                        summary = None

            if attempt >= attempts:
                break
            print(f"[campaign] {label}: retrying after {last_error}")
            try:
                wait_for_meter(meter_path, meter_wait, poll)
            except CampaignError as error:
                last_error = error
                break
    finally:
        if applied:
            print(f"[campaign] {label}: restoring baseline")
            restore_baseline(base, spec, baseline, api_timeout, restart_timeout, poll)

    if not measured:
        return {
            "label": label,
            "status": "failed",
            "patch": {} if spec is None else spec["patch"],
            "summary": summary,
            "error": str(last_error) if last_error is not None else "measurement failed",
        }

    return {
        "label": label,
        "status": "ok",
        "patch": {} if spec is None else spec["patch"],
        "summary": summary,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Apply one API setting per run and measure a host-side power window.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--device", required=True, help="device API base URL")
    parser.add_argument(
        "--runs",
        nargs="+",
        default=["C1"],
        help="space/comma-separated run labels: " + ", ".join(RUN_SPECS),
    )
    parser.add_argument("--output-dir", default="measurements", help="artifact directory")
    parser.add_argument("--meter", default="/dev/jtum120", help="JT-UM120 hidraw node")
    parser.add_argument("--logger", default="scripts/measure_usb_power.py", help="meter logger path")
    parser.add_argument("--seconds", type=int, default=600, help="measurement window (default 600 s)")
    parser.add_argument("--warmup", type=int, default=60, help="warm-up before each window")
    parser.add_argument("--api-timeout", type=float, default=5.0, help="per HTTP request timeout")
    parser.add_argument("--restart-timeout", type=float, default=120.0, help="restart verification timeout")
    parser.add_argument("--poll", type=float, default=2.0, help="API poll interval")
    parser.add_argument(
        "--retries",
        type=int,
        default=1,
        help="retry a failed measurement window this many times (default 1)",
    )
    parser.add_argument(
        "--meter-wait",
        type=float,
        default=0.0,
        help="seconds to wait for the meter node before a retry",
    )
    parser.add_argument("--expect-version", default="v0.2.0", help="required firmware version")
    parser.add_argument(
        "--force",
        action="store_true",
        help="measure baseline-value series instead of skipping them",
    )
    parser.add_argument(
        "--matrix-baseline",
        action="store_true",
        help="set the display off (the matrix baseline) before snapshotting and "
        "restore the pre-campaign display state afterwards",
    )
    parser.add_argument("--dry-run", action="store_true", help="snapshot and print the plan only")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    runs = parse_runs(args.runs)
    unknown = [label for label in runs if label not in RUN_SPECS]
    if unknown:
        print(f"unknown run label(s): {', '.join(unknown)}", file=sys.stderr)
        return 2
    if args.seconds <= 0 or args.warmup < 0:
        print("--seconds must be positive and --warmup must be non-negative", file=sys.stderr)
        return 2
    if args.retries < 0 or args.meter_wait < 0:
        print("--retries and --meter-wait must be non-negative", file=sys.stderr)
        return 2

    meter = Path(args.meter)
    try:
        wait_for_meter(meter, args.meter_wait, args.poll)
    except CampaignError as error:
        print(f"[campaign] {error}", file=sys.stderr)
        return 2

    logger = Path(args.logger)
    if not logger.is_absolute():
        logger = Path.cwd() / logger
    if not logger.exists():
        print(f"logger not found: {logger}", file=sys.stderr)
        return 2

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    base = args.device
    changed: dict[str, dict[str, Any]] = {}
    try:
        status = wait_for_api(base, args.restart_timeout, args.poll, args.api_timeout)
        version = status.get("firmware_version")
        if args.expect_version and version != args.expect_version:
            raise CampaignError(
                f"device firmware is {version!r}, expected {args.expect_version!r}"
            )
        if args.matrix_baseline:
            if args.dry_run:
                for endpoint, patch in MATRIX_BASELINE.items():
                    print(f"[campaign] matrix baseline would apply {endpoint} {patch}")
            else:
                changed = establish_matrix_baseline(
                    base, args.api_timeout, args.restart_timeout, args.poll
                )
        baseline = snapshot_config(base, output_dir, args.api_timeout)
        if args.dry_run and args.matrix_baseline:
            for endpoint, patch in MATRIX_BASELINE.items():
                baseline.setdefault(endpoint, {}).update(patch)
    except CampaignError as error:
        print(f"[campaign] {error}", file=sys.stderr)
        if changed:
            try:
                restore_matrix_baseline(
                    base, changed, args.api_timeout, args.restart_timeout, args.poll
                )
            except CampaignError as restore_error:
                print(f"[campaign] restore failed: {restore_error}", file=sys.stderr)
        return 1

    print(f"[campaign] device {base} ({status.get('device_id')}, {status.get('firmware_version')})")
    print(f"[campaign] runs: {', '.join(runs)}")

    if args.dry_run:
        for label in runs:
            spec = RUN_SPECS[label]
            if spec is None:
                print(f"[campaign] {label}: no API change")
            elif patch_matches(spec, baseline) and not args.force:
                print(f"[campaign] {label}: skipped; baseline already matches {spec['patch']}")
            elif patch_matches(spec, baseline):
                print(
                    f"[campaign] {label}: baseline series; "
                    f"already matches {spec['patch']}"
                )
            else:
                print(f"[campaign] {label}: {spec['endpoint']} {spec['patch']}")
        return 0

    results: list[dict[str, Any]] = []
    failed = False
    try:
        for label in runs:
            result = run_one(
                base,
                label,
                baseline,
                output_dir,
                logger,
                args.meter,
                args.seconds,
                args.warmup,
                args.api_timeout,
                args.restart_timeout,
                args.poll,
                args.force,
                args.retries,
                args.meter_wait,
            )
            results.append(result)
            if result["status"] == "failed":
                print(
                    f"[campaign] {label}: measurement failed; stopping the remaining runs",
                    file=sys.stderr,
                )
                failed = True
                break
    except KeyboardInterrupt:
        print("[campaign] interrupted", file=sys.stderr)
        failed = True
    except CampaignError as error:
        print(f"[campaign] {error}", file=sys.stderr)
        failed = True
    finally:
        if changed:
            try:
                restore_matrix_baseline(
                    base, changed, args.api_timeout, args.restart_timeout, args.poll
                )
            except CampaignError as error:
                print(f"[campaign] restore failed: {error}", file=sys.stderr)
                failed = True
        summary = {
            "device": base,
            "firmware_version": status.get("firmware_version"),
            "runs": results,
        }
        (output_dir / "campaign-summary.json").write_text(
            json.dumps(summary, indent=2) + "\n",
            encoding="utf-8",
        )

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
