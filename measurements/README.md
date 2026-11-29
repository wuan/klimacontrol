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
  --seconds 1800 \
  --output measurements/run-c1.csv \
  --summary measurements/run-c1.json \
  --label C1
```

The process runs in the foreground for 30 minutes, prints progress about once a
minute, and writes the CSV and JSON summary when it exits. **No systemd is
required.** Keep the terminal open for the whole window.

If the terminal may disconnect, keep the same process alive with `tmux`:

```sh
tmux new-session -d -s power-c1 -c /home/agent/workspace/wuan/klimacontrol \
  "python3 scripts/measure_usb_power.py --seconds 1800 \
     --output measurements/run-c1.csv \
     --summary measurements/run-c1.json \
     --label C1 2>&1 | tee measurements/run-c1.log"
```

or `nohup`:

```sh
nohup python3 scripts/measure_usb_power.py \
  --seconds 1800 \
  --output measurements/run-c1.csv \
  --summary measurements/run-c1.json \
  --label C1 \
  > measurements/run-c1.log 2>&1 &
```

Start the logger only after at least five minutes of warm-up. Do not start it
from inside an agent turn: the orchestrator's turn limit can end the turn while
the logger is still running.

## Automated parameter runs

For the load ladder, `scripts/run_power_campaign.py` applies one API setting,
verifies it, waits for any restart and the warm-up, runs the logger, and
restores the baseline before the next run:

```sh
python3 scripts/run_power_campaign.py \
  --device http://192.168.110.243 \
  --runs L1 L2 L3 L4 W2 W3
```

Defaults are `--seconds 1800`, `--warmup 300`, and `--output-dir measurements`.
It writes `baseline-*.json`, `run-<label>.csv/json`, and
`campaign-summary.json`.

Useful options:

```sh
# Show the plan without changing the device.
python3 scripts/run_power_campaign.py \
  --device http://192.168.110.243 \
  --runs L1 W2 --dry-run

# A short smoke run; not a baseline.
python3 scripts/run_power_campaign.py \
  --device http://192.168.110.243 \
  --runs L1 --seconds 2 --warmup 0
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
  --seconds 1800 \
  --output measurements/run-b0.csv \
  --summary measurements/run-b0.json \
  --label B0
```

Then repeat the same arrangement as `B0-repeat`. C1 is the console-attached
control run; its delta from B0 is the USB CDC contribution.

## Load ladder

Apply one change at a time through the HTTP API, verify the stored value, warm
up at least five minutes, measure exactly 30 minutes, then restore the baseline.

State-changing requests use the CSRF header:

```sh
curl -sS -X POST "$DEVICE/api/display" \
  -H 'X-Requested-With: KlimaControl' \
  -H 'Content-Type: application/json' \
  -d '{"interval":10}'
```

The planned runs are:

| Run | Change |
|---|---|
| L1 | display interval 10 s |
| L2 | `led_dark_after_s=0` |
| L3 | MQTT interval 5 s |
| L4 | display disabled |
| W2 | `wifi_power=80` |
| W3 | `wifi_sleep_mode=1` |

W1 (`wifi_power=8`) and W4 (`wifi_sleep_mode=2`) match the baseline and are
skipped. `wifi_power` and `wifi_sleep_mode` restart the unit; warm up again.
The measurement host must reach port 80; MQTT alone does not expose these
settings.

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

`C1` and `C1-repeat` were measured on 2026-11-29, but the exact power/data
wiring was not recorded, so they are provisional. `B0` and the load ladder are
still open. No measurement is fabricated or inferred from a planning estimate.
