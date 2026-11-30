#!/usr/bin/env python3
"""Log a FNIRSI FNB58-compatible USB meter (Joy-IT JT-UM120) over hidraw.

The meter is a HID device with a 64-byte input/output report. After the init
commands below it streams four samples per report at a nominal 100 samples/s
(one report every 40 ms). The meter only sends a finite burst unless the host
polls it with `aa 83 ... 9e`; this logger polls once per second and reads every
queued report, which keeps a full measurement window streaming.

Each 15-byte sample carries voltage and current in 1e-5 units and the meter's
onboard temperature in 0.1 C. The meter does not transmit integrated charge or
energy. This logger averages the decoded samples over the measured wall-clock
window and derives charge and energy from those means, which is the method
recorded in docs/POWER_BASELINE.md.

Keep one process running for a whole measurement window. Run it on the
measurement host, outside an agent turn: a turn has a shorter limit, and a
container's fixed `/dev/jtum120` node goes stale if the meter is replugged. The
meter's USB FIFO can freeze if a consumer stops reading while it is streaming;
the logger drains at exit, but a detached device must be replugged (a plain
reopen is not enough).

Usage:
    python3 scripts/measure_usb_power.py --seconds 600 \
        --output run-p52.csv --summary run-p52.json --label P52

No third-party Python packages are required. The hidraw node must be readable
and writable by the invoking user (usually group `dialout`).
"""
import argparse
import errno
import json
import os
import select
import signal
import sys
import time

DEFAULT_DEVICE = "/dev/jtum120"
REPORT_SIZE = 64
NOMINAL_SAMPLE_RATE_HZ = 100.0
POLL_INTERVAL_S = 1.0

CMD_INIT1 = bytes([0xAA, 0x81]) + bytes(REPORT_SIZE - 3) + bytes([0x8E])
CMD_INIT2 = bytes([0xAA, 0x82]) + bytes(REPORT_SIZE - 3) + bytes([0x96])
CMD_POLL = bytes([0xAA, 0x83]) + bytes(REPORT_SIZE - 3) + bytes([0x9E])

RETRYABLE_WRITE_ERRORS = (errno.ETIMEDOUT, errno.EPROTO, errno.ENODEV)


def crc8(data: bytes) -> int:
    """CRC-8 used by the meter: poly 0x39, init 0x42, no reflection."""
    crc = 0x42
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x39) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def decode_report(data: bytes, stats: dict) -> int:
    """Decode a data report into four samples, updating `stats`."""
    if len(data) != REPORT_SIZE or data[1] != 0x04:
        return 0
    if crc8(data[1:-1]) != data[-1]:
        stats["bad_crc"] += 1
        return 0
    for index in range(4):
        offset = 2 + 15 * index
        voltage = int.from_bytes(data[offset:offset + 4], "little") / 100000.0
        current = int.from_bytes(data[offset + 4:offset + 8], "little") / 100000.0
        temperature = int.from_bytes(data[offset + 13:offset + 15], "little") / 10.0
        power = voltage * current
        stats["samples"] += 1
        stats["sum_v"] += voltage
        stats["sum_i"] += current
        stats["sum_p"] += power
        stats["sum_t"] += temperature
        stats["max_i"] = max(stats["max_i"], current)
        stats["max_p"] = max(stats["max_p"], power)
    stats["reports"] += 1
    return 4


def write_command(fd: int, cmd: bytes, retries: int = 5) -> bool:
    """Write a 64-byte command, retrying while the device is busy streaming."""
    for _ in range(retries):
        try:
            os.write(fd, cmd)
            return True
        except OSError as error:
            if error.errno not in RETRYABLE_WRITE_ERRORS:
                raise
            time.sleep(0.1)
    return False


def drain(fd: int, max_packets: int = 200) -> None:
    """Read queued reports so the meter is not backlogged before a command."""
    for _ in range(max_packets):
        readable, _, _ = select.select([fd], [], [], 0.02)
        if not readable:
            return
        os.read(fd, REPORT_SIZE)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seconds", type=float, required=True, help="measurement window length")
    parser.add_argument("--output", required=True, help="CSV path for 1 Hz averages")
    parser.add_argument("--summary", required=True, help="JSON path for the run summary")
    parser.add_argument("--label", default="", help="run label recorded in the summary")
    parser.add_argument("--device", default=DEFAULT_DEVICE, help="hidraw node")
    args = parser.parse_args()

    stats = {
        "label": args.label,
        "start_epoch": time.time(),
        "reports": 0,
        "samples": 0,
        "bad_crc": 0,
        "sum_v": 0.0,
        "sum_i": 0.0,
        "sum_p": 0.0,
        "sum_t": 0.0,
        "max_i": 0.0,
        "max_p": 0.0,
    }
    stop = {"requested": False}

    def request_stop(signum, frame):
        stop["requested"] = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    fd = os.open(args.device, os.O_RDWR)
    try:
        drain(fd)
        if not write_command(fd, CMD_INIT1) or not write_command(fd, CMD_INIT2):
            raise OSError(errno.ETIMEDOUT, "meter did not accept the init commands")
        time.sleep(0.05)
        if not write_command(fd, CMD_INIT2):
            raise OSError(errno.ETIMEDOUT, "meter did not accept the start command")
    except OSError as error:
        os.close(fd)
        print(f"meter did not accept the start commands: {error}", file=sys.stderr)
        print("replug the meter and retry; a frozen FIFO does not clear on reopen", file=sys.stderr)
        return 2

    start = time.monotonic()
    deadline = start + args.seconds
    next_poll = start + POLL_INTERVAL_S
    last_packet = start
    last_progress = start
    first_report = None
    last_report = None
    bucket_start = start
    bucket = [0.0, 0.0, 0.0, 0]
    poll_failures = 0

    try:
        with open(args.output, "w", buffering=1) as output:
            output.write("t_s,v_v,i_a,p_w\n")
            while not stop["requested"] and time.monotonic() < deadline:
                now = time.monotonic()
                if now >= next_poll:
                    if not write_command(fd, CMD_POLL):
                        poll_failures += 1
                    next_poll = now + POLL_INTERVAL_S

                readable, _, _ = select.select([fd], [], [], min(0.1, max(0.0, next_poll - now)))
                now = time.monotonic()
                if not readable:
                    if now - last_packet > 5.0:
                        stats["error"] = "no meter reports for more than 5 s"
                        break
                    continue

                report = os.read(fd, REPORT_SIZE)
                last_packet = now
                decoded = decode_report(report, stats)
                if decoded:
                    if first_report is None:
                        first_report = now - start
                    last_report = now - start
                    for index in range(decoded):
                        offset = 2 + 15 * index
                        voltage = int.from_bytes(report[offset:offset + 4], "little") / 100000.0
                        current = int.from_bytes(report[offset + 4:offset + 8], "little") / 100000.0
                        bucket[0] += voltage
                        bucket[1] += current
                        bucket[2] += voltage * current
                        bucket[3] += 1

                if now - bucket_start >= 1.0 and bucket[3]:
                    output.write("%.3f,%.5f,%.6f,%.6f\n" % (
                        now - start,
                        bucket[0] / bucket[3],
                        bucket[1] / bucket[3],
                        bucket[2] / bucket[3],
                    ))
                    bucket = [0.0, 0.0, 0.0, 0]
                    bucket_start = now

                if now - last_progress >= 60.0:
                    count = stats["samples"]
                    print("  %.0fs: %d samples, %.2f mA, %.2f mW" % (
                        now - start,
                        count,
                        1000.0 * stats["sum_i"] / count if count else 0.0,
                        1000.0 * stats["sum_p"] / count if count else 0.0,
                    ), flush=True)
                    last_progress = now
    except OSError as error:
        # A detached meter must not prevent the summary from being written.
        stats.setdefault("error", f"meter read failed: {error}")
    finally:
        # The measurement window ends before the drain: draining exists only
        # to leave the meter's FIFO empty, and its samples are not part of the
        # run.
        window_seconds = time.monotonic() - start
        try:
            drain_until = time.monotonic() + 0.5
            while time.monotonic() < drain_until:
                readable, _, _ = select.select([fd], [], [], 0.1)
                if readable:
                    os.read(fd, REPORT_SIZE)
        except OSError as error:
            # A detached meter must not prevent the summary from being written.
            stats.setdefault("error", f"meter read failed during drain: {error}")
        finally:
            os.close(fd)

    wall_seconds = time.monotonic() - start
    count = stats["samples"]
    expected = window_seconds * NOMINAL_SAMPLE_RATE_HZ
    avg_a = stats["sum_i"] / count if count else None
    avg_w = stats["sum_p"] / count if count else None
    observed_rate = None
    if stats["reports"] > 1 and first_report is not None and last_report is not None and last_report > first_report:
        observed_rate = (stats["reports"] - 1) / (last_report - first_report)
    result = {
        "label": args.label,
        "start_epoch": stats["start_epoch"],
        "end_epoch": time.time(),
        "window_seconds": window_seconds,
        "wall_seconds": wall_seconds,
        "poll_interval_s": POLL_INTERVAL_S,
        "reports": stats["reports"],
        "samples": count,
        "expected_samples": expected,
        "sample_rate_hz": (count / window_seconds) if window_seconds else None,
        "observed_report_rate_hz": observed_rate,
        "sample_coverage_pct": (100.0 * count / expected) if expected else None,
        "poll_failures": poll_failures,
        "bad_crc": stats["bad_crc"],
        "avg_v": stats["sum_v"] / count if count else None,
        "avg_a": avg_a,
        "avg_ma": 1000.0 * avg_a if avg_a is not None else None,
        "avg_w": avg_w,
        "avg_mw": 1000.0 * avg_w if avg_w is not None else None,
        # A*s / 3.6 = mAh; W*s / 3600 = Wh.
        "charge_mah": avg_a * window_seconds / 3.6 if avg_a is not None else None,
        "energy_wh": avg_w * window_seconds / 3600.0 if avg_w is not None else None,
        "max_a": stats["max_i"],
        "max_w": stats["max_p"],
        "avg_temp_c": stats["sum_t"] / count if count else None,
    }
    if "error" in stats:
        result["error"] = stats["error"]
    with open(args.summary, "w") as summary:
        json.dump(result, summary, indent=2)
        summary.write("\n")
    print(json.dumps(result, indent=2))
    return 0 if count and "error" not in stats else 1


if __name__ == "__main__":
    sys.exit(main())
