# Power measurements

This folder holds host-side USB-power measurements for the JT-UM120. The
measurement is not run by the firmware and is not owned by an agent turn.

The report is [`../docs/POWER_BASELINE.md`](../docs/POWER_BASELINE.md); the
full host-side procedure is
[`../docs/POWER_MEASUREMENT_RUNBOOK.md`](../docs/POWER_MEASUREMENT_RUNBOOK.md).

## Prerequisites

- The QT Py is **already flashed** with the target release (`v0.2.0` for the
  current report). Building and flashing are prerequisites; a measurement
  window never rebuilds or reflashes the unit.
- `/dev/jtum120` is readable and writable by the measurement user. On this host
  the effective udev group is `dialout`; the conflicting
  `90-usb-power-meter.rules` rule has been removed.
- The device HTTP API is reachable from the measurement host. Use the device
  IP, not mDNS.
- The power/data wiring has been recorded and checked: the meter must see the
  board's total USB-input current.

A quick access check:

```sh
test -r /dev/jtum120 && test -w /dev/jtum120 && echo meter-ok
curl -sS http://192.168.110.243/api/status
```

## Run a window

From a normal terminal, from the repository root:

```sh
cd /home/agent/workspace/wuan/klimacontrol
mkdir -p measurements

python3 scripts/measure_usb_power.py \
  --seconds 600 \
  --output measurements/run-p52.csv \
  --summary measurements/run-p52.json \
  --label P52
```

The process runs in the foreground for 10 minutes, prints progress about once a
minute, and writes the CSV and JSON summary when it exits. **No systemd is
required.** Keep the terminal open for the whole window.

If the terminal may disconnect, keep the same process alive with `tmux`:

```sh
tmux new-session -d -s power-p52 -c /home/agent/workspace/wuan/klimacontrol \
  "python3 scripts/measure_usb_power.py --seconds 600 \
     --output measurements/run-p52.csv \
     --summary measurements/run-p52.json \
     --label P52 2>&1 | tee measurements/run-p52.log"
```

or `nohup`:

```sh
nohup python3 scripts/measure_usb_power.py \
  --seconds 600 \
  --output measurements/run-p52.csv \
  --summary measurements/run-p52.json \
  --label P52 \
  > measurements/run-p52.log 2>&1 &
```

Start the logger only after the 60-second warm-up. Do not start it from inside
an agent turn: the orchestrator's turn limit can end the turn while the logger
is still running.

## Automated parameter runs

For the energy-option matrix, `scripts/run_power_campaign.py` applies one API
setting, verifies it, waits for any restart and the warm-up, runs the logger,
and restores the baseline before the next run:

```sh
python3 scripts/run_power_campaign.py \
  --device http://192.168.110.243 \
  --runs P8 P34 P52 P68 P80 S0 S1 S2 DOFF DON --force --matrix-baseline
```

Defaults are `--seconds 600` (10 minutes), `--warmup 60`, and
`--output-dir measurements`. It writes `baseline-*.json`, `run-<label>.csv/json`,
and `campaign-summary.json`. A failed window is repeated once by default; the
wrapper then stops instead of applying more settings and records the run with
`status: "failed"` in the summary. `run_measurement_campaign.sh` waits up to
120 s for a replugged meter (`--meter-wait 120`) before giving up.

| Label | Setting |
|---|---|
| `P8`, `P34`, `P52`, `P68`, `P80` | WiFi TX-power raw value (2, 8.5, 13, 17, 20 dBm) |
| `S0`, `S1`, `S2` | WiFi sleep mode `NONE`, `MIN_MODEM`, `MAX_MODEM` |
| `DON`, `DOFF` | display enabled/disabled |

`--matrix-baseline` sets the display **off** before the snapshot — the matrix
baseline — and restores the pre-campaign display state after the last run. The
stored WiFi TX-power and sleep-mode values are the recorded baseline (on the
Phase 4 unit: `8` (`P8`) and `MAX_MODEM` (`S2`)); they are not forced. `--force`
measures the baseline series (`P8`, `S2`, `DOFF`) without an API POST or restart;
`DON` is the display-on comparison and the other labels change one setting and
restore it.
The earlier `L1`–`L4`/`W2`/`W3` labels remain accepted for reproducing the
2026-11-29 ladder.

Useful options:

```sh
# Show the plan without changing the device.
python3 scripts/run_power_campaign.py \
  --device http://192.168.110.243 \
  --runs P8 P52 S0 DON DOFF --force --matrix-baseline --dry-run

# A short smoke run; not a baseline.
python3 scripts/run_power_campaign.py \
  --device http://192.168.110.243 \
  --runs P52 --seconds 2 --warmup 0
```

`B0` and `C1` labels are accepted but do not apply an API setting. Before `B0`,
the wrapper checks `lsusb` and refuses to run if the QT Py CDC is still present;
the power-only wiring itself remains a manual prerequisite.

## Baseline configuration

Capture the device configuration before changing anything:

```sh
DEVICE=http://192.168.110.243
for path in status about display settings/energy mqtt measurements; do
  curl -sS "$DEVICE/api/$path" > "measurements/baseline-$(echo "$path" | tr / -).json"
done
```

The current baseline is:

- display enabled, interval 60 s;
- `wifi_power=8`, `wifi_sleep_mode=2` (`MAX_MODEM`);
- `led_dark_after_s=60`;
- MQTT enabled, interval 15 s.

Record any change from these values before starting a window.

## B0 — power-only baseline

B0 means the QT Py is powered through the meter but its USB CDC is **not**
enumerated on the host. The meter's Micro-USB PC interface is the logger path;
it is not the board console.

### Option A: charge-only cable into the QT Py USB-C port

```text
5 V supply -> meter input
meter output -> QT Py USB-C via a charge-only cable
meter Micro-USB PC -> measurement host
no board USB data cable
```

### Option B: power through the 5V/GND pads

```text
5 V supply -> meter input
meter output 5V -> QT Py 5V pad
meter output GND -> QT Py GND pad
meter Micro-USB PC -> measurement host
no USB-C cable connected to the board
```

Use the 5V/GND pads only if your board revision documents them as a 5 V input;
verify polarity before connecting. For C1, use the same power path and add a
**data-only** USB-C cable from the board to the host, with VBUS disconnected or
blocked. If the data host also supplies VBUS, the meter reads only part of the
load and the run is invalid.

Verify B0 before measuring:

```sh
lsusb | grep -E '2e3c|239a|303a'
ls /dev/serial/by-id
readlink -f /dev/qtpy2
```

Expected: the meter `2e3c:5558` is present; the QT Py (`239a:8111`) and ROM
bootloader (`303a:0002`) are absent; `/dev/qtpy2` does not point at a stale
`ttyACM`. Then verify `/api/status` and `/api/mqtt` still report the unit online.

Run B0 with:

```sh
python3 scripts/measure_usb_power.py \
  --seconds 600 \
  --output measurements/run-b0.csv \
  --summary measurements/run-b0.json \
  --label B0
```

Then repeat the same arrangement as `B0-repeat`. C1 is the console-attached
control run; its delta from B0 is the USB CDC contribution.

## Energy-option matrix

Apply one change at a time through the HTTP API, verify the stored value, warm
up **60 seconds**, measure exactly **10 minutes**, then restore the baseline.
The 2026-11-29 `C1`/`C1-repeat` reference used 30-minute windows.

State-changing requests use the CSRF header:

```sh
curl -sS -X POST "$DEVICE/api/settings/energy" \
  -H 'X-Requested-With: KlimaControl' \
  -H 'Content-Type: application/json' \
  -d '{"wifi_power":52}'

curl -sS -X POST "$DEVICE/api/display" \
  -H 'X-Requested-With: KlimaControl' \
  -H 'Content-Type: application/json' \
  -d '{"enabled":false}'
```

The planned runs are:

| Run | Change |
|---|---|
| `P8` | `wifi_power=8` (baseline series) |
| `P34` | `wifi_power=34` |
| `P52` | `wifi_power=52` |
| `P68` | `wifi_power=68` |
| `P80` | `wifi_power=80` |
| `S0` | `wifi_sleep_mode=0` (`NONE`) |
| `S1` | `wifi_sleep_mode=1` (`MIN_MODEM`) |
| `S2` | `wifi_sleep_mode=2` (`MAX_MODEM`, baseline series) |
| `DOFF` | display disabled (baseline series) |
| `DON` | display enabled |

`P8`, `S2` and `DOFF` match the baseline and are measured with `--force`
without an API POST or restart. `wifi_power` and `wifi_sleep_mode` restart the unit;
warm up again. The measurement host must reach port 80; MQTT alone does not
expose these settings.

## Valid run checks

After each window, inspect the summary:

```sh
cat measurements/run-c1.json
```

Accept a run only when:

- `poll_failures` is `0`;
- `bad_crc` is `0`;
- sample rate is near the nominal 100 Hz and coverage is near 100 %;
- the unit did not reset or brown out during the window;
- the configuration and WiFi state are the recorded baseline.

If the meter detaches, stop the run, replug the meter, wait for
`/dev/jtum120` to resolve, and start a fresh window. Do not join two halves.

## Current status

| Run | Avg mA | Avg mW | Energy Wh | Check |
|---|---|---|---|---|
| `P8` | 23.12 | 120.0 | 0.02000 | ok |
| `P34` | 23.11 | 119.9 | 0.01998 | ok |
| `P52` | 23.28 | 120.8 | 0.02013 | ok |
| `P68` | 23.09 | 119.8 | 0.01997 | ok |
| `P80` | 23.09 | 119.8 | 0.01997 | ok |
| `S0` | 70.66 | 366.4 | 0.06106 | ok |
| `S1` | 27.09 | 140.5 | 0.02343 | ok |
| `DON` | 26.06 | 135.2 | 0.02253 | ok |

The table is generated from the `run-*.json` summaries with
`scripts/summarize_power.py`; re-run it after every campaign instead of editing
the numbers by hand. Add `--baseline LABEL` for delta columns against a chosen
run, for example `--baseline P8`, or `--one-line` for a single compact line of
all measurements.

The continuous history across campaigns and firmware releases is
[`POWER_HISTORY.md`](POWER_HISTORY.md), backed by the append-only
`power-history.jsonl` registry. Update both after a campaign:

```sh
python3 scripts/summarize_power.py \
  --update-history measurements/power-history.jsonl \
  --output measurements/POWER_HISTORY.md
```

Rows are keyed by label and start time, so rerunning the same artifact does not
duplicate a row; a new measurement with the same label adds a new row. Firmware
and device ID are taken from `baseline-status.json` when the row is first added.

`P8`–`P80`, `S0`, `S1` and `DON` were measured on 2026-12-01 with 10-minute
windows and 60-second warm-ups. `S2` and `DOFF` were skipped because the
baseline already matched, so they have no artifact and no row here. `B0` and
`B0-repeat` remain open.

`C1`, `C1-repeat` and the six API load-ladder windows (`L1`–`L4`, `W2`, `W3`)
were measured on 2026-11-29. The exact power/data wiring was not recorded, so
the figures remain provisional. The per-release entry is in
[`../docs/POWER_BASELINE.md`](../docs/POWER_BASELINE.md#power-usage-by-release);
existing artifacts are `baseline-*.json`, `run-*.csv/json` and
`campaign-summary.json`. No measurement is fabricated or inferred from a
planning estimate.
