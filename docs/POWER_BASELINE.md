# Power Baseline — USB-input measurement

**Status: measured for `v0.2.0`; baseline caveats open.** On 2026-11-29 the
preflashed `v0.2.0` IDF build was measured over two 30-minute console-attached
windows (`C1`, `C1-repeat`) and six 30-minute API load-ladder windows (`L1`–`L4`,
`W2`, `W3`) at the USB input.

The API load ladder is now measured. A follow-up **10-minute matrix** covering
every WiFi TX-power value, every WiFi sleep mode and display on/off is planned
but not yet run. The charger-only baseline (`B0`), its repeat, and the
power/data wiring verification are still open. `C1` is a console-attached
reference, not a charger-only baseline, so the ladder deltas below are
comparisons against `C1`, not `B0` deltas. This report is a measured reference
for the configuration and wiring below, not a substitute for the missing `B0`
runs.

The campaign is now a **host-side measurement**, not part of an agent turn. The
unit is preflashed with the target release; a turn may update documentation or
tooling, but the logger process runs on the measurement host, outside the
orchestrator's turn limit. See
[`POWER_MEASUREMENT_RUNBOOK.md`](POWER_MEASUREMENT_RUNBOOK.md).

The measured result is **provisional until the wiring check confirms that the
meter sees the board's total USB-input current**. `C1` is a console-attached
reference, not a charger-only baseline.

## Provenance

| Item | Value |
|---|---|
| Date | 2026-11-29 (preflashed unit, `C1`/`C1-repeat` and the API load ladder); 2026-11-28 meter setup |
| Firmware tag / commit | `v0.2.0` / `4584116129a9ea9ff7504ccc3d96642b697dee78` |
| Build | Preflashed from tag; `pio run -e adafruit_qtpy_esp32s2_idf` (ESP-IDF, platform `espressif32@7.1.3`). Building/flashing is a prerequisite, not a measurement step |
| Firmware image | 1,523,674 B flash used (80.2 % of 1,900,544 B app partition); `firmware.bin` 1,524,032 B |
| Unit | Adafruit QT Py ESP32-S2, MAC `48:27:e2:46:c4:e4`, device ID `46C4E4`, hostname `klima-46c4e4` |
| Device name | `Klima Test Display` (mDNS instance name) |
| Meter | Joy-IT JT-UM120, USB `2e3c:5558`, serial `077B70348830` (FNIRSI FNB58-compatible) |
| Meter interface | power path inline; the Micro-USB PC interface is separate from the measured board path |
| Meter firmware | not read; the session did not open the settings menu |
| Meter resolution | V/A/W `0.00001`; capacity `0.00001 Ah`; energy `0.00001 Wh`; temperature `1 °C` |
| Meter accuracy | V ±(0.2 ‰ + 2 digits); A/W ±(0.5 ‰ + 2 digits); capacity/energy accuracy not stated by the vendor (resolution only) |
| Supply | host USB port, meter inline; 5.188 V measured at the meter |
| Cable | not separately identified; exact power/data arrangement still to be recorded (see Wiring verification) |
| Ambient | no separate thermometer; meter onboard temperature 24.6 °C at the start, 27.4 °C average during `C1`, 28.5 °C during `C1-repeat`, and 28.9–29.5 °C during the load ladder |
| WiFi AP / channel / RSSI | `Thoth`, channel 1; RSSI −38 → −45 dBm during `C1`, −47 → −44 dBm during `C1-repeat`. The ladder artifacts do not record RSSI per run; the baseline snapshot reported −45 dBm |
| Network | IP `192.168.110.243`, mDNS `klima-46c4e4.local` (use the IP; mDNS is not guaranteed on the measurement host), MQTT `mqtt.home.wuerl.net:1883`, prefix `sensors_test/Test` |
| Console | USB CDC enumerated on the capture host during `C1` and `C1-repeat`; the exact data/power path is not recorded, charger-only wiring was not available for `B0`, and the ladder artifacts do not record the console state per run |
| Display | enabled, interval 60 s, rotation 0, second field humidity, third field sea-level pressure |
| WiFi settings | TX power 8 dBm, sleep mode `MAX_MODEM` (`2`) |
| Sensors | SHT4x (`0x44`) and BMP3xx; sensor set unchanged during the session |
| Control | target 18.0 °C, control disabled |
| LED dark threshold | `led_dark_after_s=60` (baseline snapshot; restored after every ladder run) |

The meter is a USB-input instrument. Its readings include the board's regulator
losses and do not represent the 3.3 V rail.

## Wiring verification (open)

The JT-UM120 power path and the board's CDC data path must be documented
together. `lsusb -t` during the session showed the meter on USB port 4 and the
board on port 5, i.e. separate physical ports. The report does not record
whether the board was powered only through the meter or also received VBUS from
the data host.

Before `C1` is treated as the USB-input baseline, verify and record one of:

- a data-only cable with VBUS disconnected, with the board powered from the
  meter output through the 5 V pad; or
- another arrangement that demonstrably makes the meter carry the board's total
  input current.

If the board is powered from both the meter and the USB data host, the meter
reading is only a partial load and `C1` must be marked invalid as a baseline.

## Method

For each run: start from the **preflashed** target firmware, associate, confirm
MQTT and display operation, discard the warm-up period, then measure the window.
The 2026-11-29 windows used at least five minutes of warm-up and were 30 minutes
long; the follow-up energy-option matrix uses a **60-second warm-up** and a
**10-minute** (600 s) window, which covers about ten display refreshes at 60 s
and forty MQTT publishes at 15 s. The logger runs on the
measurement host, outside any agent turn; the unit is not built or flashed
during the measurement.

The meter streams four samples per 64-byte HID report at a nominal 100 samples/s
(one report every 40 ms), but only emits a finite burst unless the host polls it
with `aa 83 ... 9e`. `scripts/measure_usb_power.py` polls once per second, reads
every queued report, CRC-checks each one, and writes one CSV row per second plus
a JSON summary.

Average current and power are the arithmetic mean of the decoded samples over
the measured window. Integrated charge and energy use the window duration:

```text
charge_mAh = mean current_A × window_seconds / 3.6
energy_Wh  = mean power_W   × window_seconds / 3600
```

The summary records window length, observed sample rate, coverage, bad-CRC count
and poll failures. A run with no reports for more than 5 s, bad CRC counts, or
coverage materially below nominal is discarded and repeated.

One variable changes per run. The 2026-11-29 ladder varied display interval,
LED dark mode, MQTT interval, display off and WiFi settings. The follow-up
matrix varies every WiFi TX-power value, every sleep mode and display on/off.
All settings are changed only through the HTTP API. This session measured the
console-attached reference and the API ladder; `B0` still needs the separate
charger-only wiring.

The measurement host needs:

- read/write access to `/dev/jtum120` under one consistent udev group;
- HTTP access to the device on port 80 (an outbound-only MQTT path is not
  enough for the energy-option matrix);
- Python 3 and the repository's `scripts/measure_usb_power.py`;
- enough time to leave the logger running for the whole window without an agent
  turn timeout. Use `tmux`, `systemd-run`, or a dedicated host process.

`B0` requires the board's CDC not enumerated. `C1` requires the console data
path and includes the console's draw. The two wiring arrangements must be
recorded separately.

## Session log

1. **2026-11-28:** `v0.2.0` was built and flashed, the meter protocol was
   verified, and a short diagnostic probe was captured. The meter then detached
   from USB and the board's CDC re-enumerated away from the fixed serial node,
   so no 30-minute window was recorded.
2. **2026-11-29 retry:** `v0.2.0` was rebuilt from the tag in a clean worktree
   and flashed at `0x10000` with the NVS partition preserved. This flash is the
   **prerequisite** for the measurement; it is not repeated during a window.
   The boot log reported WiFi association (`Thoth`, channel 1, RSSI −39), IP
   `192.168.110.243`, mDNS `klima-46c4e4.local`, MQTT connected, display enabled
   at 60 s, TX power 8 dBm and `MAX_MODEM`.
3. The unit was left to warm up. A six-minute precondition log showed uptime
   rising from 294 s to 688 s with RSSI −37 to −39 dBm, channel 1 and status
   `online` throughout; no reset or brownout appeared in the serial log.
4. `C1` was measured over a 30-minute window with the meter polling
   continuously: 45,002 reports / 180,008 samples, 100.0 % coverage, zero bad
   CRC and zero poll failures. The run completed without a reset; a serial
   diagnostic at uptime 2052 s was captured mid-run and showed the same boot.
5. The measurement host reached the device API and ran the API load ladder on
   2026-11-29 from 11:35 to 15:00 UTC. `scripts/run_power_campaign.py` applied
   one setting at a time, verified it, waited through the restart/warm-up where
   needed, measured six 30-minute windows (`L1`–`L4`, `W2`, `W3`) and restored
   the stored baseline. All six runs had 100.0 % coverage, zero bad CRC and zero
   poll failures. `B0` (no USB data host) and the wiring check remain open.
6. The 30-minute logger windows are **host-side processes**. The earlier agent
   turn's 30-minute limit applied to preparation, not to the measurement. From
   this revision, a measurement must not be started inside a turn: the turn
   would be terminated while the logger is still running, and Docker's fixed
   device nodes would not survive a meter replug.

## Results

| Run | Window (UTC) | Duration | Samples / coverage | Avg V | Avg mA | Avg mW | Charge mAh | Energy Wh | Max mA / mW | Meter temp | Device state |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `C1` | 2026-11-29 08:39:20 → 09:09:21 | 1800.6 s | 180,008 / 100.0 % | 5.18880 | 20.994 | 108.933 | 10.50 | 0.05448 | 121.69 / 631.38 | 27.4 °C avg | uptime 493 → 2302 s, RSSI −38 → −45 dBm, channel 1, MQTT `online` |
| `C1-repeat` | 2026-11-29 09:10:15 → 09:40:16 | 1800.0 s | 180,020 / 100.0 % | 5.18915 | 20.842 | 108.153 | 10.42 | 0.05408 | 121.45 / 630.27 | 28.5 °C avg | uptime 2354 → 4157 s, RSSI −47 → −44 dBm, channel 1, MQTT `online` |

`C1-repeat` differs from `C1` by −0.152 mA (−0.72 %) and −0.780 mW
(−0.72 %). That is above the meter's 0.00001 A / 0.00001 W resolution but
defines the observed run-to-run variation of about 0.7 %; deltas smaller than
roughly 0.15 mA / 0.8 mW are therefore **not distinguishable** with one repeat.
Both windows had 100.0 % coverage, zero bad CRC and zero poll failures, and no
reset appeared in the serial log.

The measured `C1` average is **20.994 mA / 108.933 mW at the USB input** for
this build, configuration and recorded wiring. It includes the board's
regulator losses and the USB CDC console. It is **provisional** until the
wiring check confirms the meter carries the board's total input current. It
does **not** establish a charger-only (`B0`) figure or the console's share, and
it does not replace the planning estimates in `POWER_OPTIMIZATION.md` for
states that were not measured.

## Power usage by release

One entry per measured firmware release. Append new entries rather than
rewriting earlier ones, so consumption can be compared as the firmware evolves.
The 2026-11-29 figures are 30-minute USB-input averages on the same JT-UM120 and
unit. The follow-up energy-option matrix uses 10-minute windows and will be
appended to this entry once measured. `v0.2.0` is the first measured release;
earlier tags have no meter measurement.

### `v0.2.0` — measured 2026-11-29

| Field | Value |
|---|---|
| Firmware | `v0.2.0` / commit `4584116129a9ea9ff7504ccc3d96642b697dee78`, ESP-IDF (`adafruit_qtpy_esp32s2_idf`) |
| Baseline configuration | display on at 60 s; `wifi_power=8` (8 dBm); `wifi_sleep_mode=2` (`MAX_MODEM`); `led_dark_after_s=60`; MQTT on at 15 s; SHT4x + BMP3xx; control disabled |
| Console-attached reference | `C1` **20.994 mA / 108.933 mW**; `C1-repeat` **20.842 mA / 108.153 mW** (−0.72 %) |
| Measured range | **17.409 mA / 90.332 mW** (display off, `L4`) to **25.940 mA / 134.586 mW** (`MIN_MODEM`, `W3`) |
| Largest observed changes vs `C1` | display off −3.585 mA (−17.1 %); MQTT every 5 s +1.987 mA (+9.5 %); `MIN_MODEM` +4.946 mA (+23.6 %) |
| Run-to-run variation | `C1` vs `C1-repeat` ≈ 0.7 % (≈0.15 mA / 0.8 mW); smaller deltas are not distinguishable with one repeat |
| Caveats | `B0` and wiring verification open; ladder console state not recorded; single unit/build; deltas vs `C1` are not `B0` deltas |

## Load ladder (measured 2026-11-29)

The campaign started from the stored baseline above and changed one setting per
run through the HTTP API. All rows are 30-minute windows on the same unit and
meter; `W1` (`wifi_power=8`) and `W4` (`wifi_sleep_mode=2`) were skipped because
they match the baseline.

| Run | Window (UTC) | Change from baseline | Avg V | Avg mA | Avg mW | Charge mAh | Energy Wh | Δ mA / mW vs `C1` |
|---|---|---|---|---|---|---|---|---|
| `L1` | 11:35:10 → 12:05:10 | display interval 10 s | 5.18835 | 20.581 | 106.778 | 10.29 | 0.05339 | −0.413 / −2.155 (−1.97 %) |
| `L2` | 12:10:10 → 12:40:11 | `led_dark_after_s=0` | 5.18867 | 20.815 | 108.000 | 10.41 | 0.05400 | −0.179 / −0.933 (−0.85 %) |
| `L3` | 12:45:11 → 13:15:12 | MQTT interval 5 s | 5.18858 | 22.981 | 119.235 | 11.49 | 0.05962 | +1.987 / +10.302 (+9.46 %) |
| `L4` | 13:20:14 → 13:50:14 | display disabled | 5.18897 | 17.409 | 90.332 | 8.70 | 0.04517 | −3.585 / −18.601 (−17.08 %) |
| `W2` | 13:55:27 → 14:25:28 | `wifi_power=80` | 5.18875 | 20.318 | 105.425 | 10.16 | 0.05271 | −0.676 / −3.508 (−3.22 %) |
| `W3` | 14:30:47 → 15:00:48 | `wifi_sleep_mode=1` (`MIN_MODEM`) | 5.18846 | 25.940 | 134.586 | 12.97 | 0.06729 | +4.946 / +25.652 (+23.56 %) |

All six runs reported 100.0 % sample coverage, zero bad CRC and zero poll
failures. They were not repeated, so each row is a single-run estimate.

The changes that exceed the ≈0.7 % repeat variation and move in the expected
direction are `L3` (faster MQTT publishing), `L4` (display off) and `W3`
(`MIN_MODEM` instead of the baseline `MAX_MODEM`). `L3` and `W3` cost more than
the baseline; `L4` costs less. `L2` is essentially at the `C1-repeat` value
(20.815 vs 20.842 mA), so the always-on LED's share is not distinguishable here.

`L1` and `W2` measured lower than `C1` even though each adds refresh cadence or
transmit power. They are single runs taken hours after `C1`, with no per-run
RSSI record, so they are reported as measured values and **not** as savings; a
repeat is needed before attributing a direction to either change.

`B0` and `B0-repeat` remain unmeasured. No charger-only baseline, console share,
or total power reduction is claimed from this ladder.

## Energy-option matrix (planned, 10-minute windows)

The follow-up campaign sweeps every exposed WiFi energy setting and the display
state. It has not been run yet; no values are claimed here.

| Series | Values | Run labels |
|---|---|---|
| WiFi TX power | `8`, `34`, `52`, `68`, `80` raw `wifi_power_t` (2, 8.5, 13, 17, 20 dBm) | `P8`, `P34`, `P52`, `P68`, `P80` |
| WiFi sleep mode | `0` (`NONE`), `1` (`MIN_MODEM`), `2` (`MAX_MODEM`) | `S0`, `S1`, `S2` |
| Display | off (baseline), on | `DOFF`, `DON` |

The matrix baseline is display **off** (`DOFF`), with the stored WiFi TX power
and sleep mode (on the Phase 4 unit: `8` (`P8`) and `MAX_MODEM` (`S2`)).
`run_power_campaign.py --matrix-baseline` turns the display off before the
snapshot, so the baseline series are measured from the documented state, and
restores the pre-campaign display state after the last run; the display does not
need to be set by hand. With `--force`, `P8`, `S2` and `DOFF` are measured as
explicit baseline series without a further API POST or restart, so every setting
has its own artifact and the repeated baseline values also show drift across the
campaign. `DON` is the display-on comparison; every other label changes one
setting and restores it afterwards. Each run uses a 600 s window after a
60-second warm-up.

A 10-minute window is shorter than the 30-minute reference runs. It is intended
to rank the options, not to resolve deltas below the meter's repeat variation;
the baseline series and any suspicious result should be repeated before a
direction is claimed.

## Reproduction

The unit is a **prerequisite**: flash `v0.2.0` before measuring, then leave it
running. Building and flashing are not part of a measurement window.

```sh
git checkout v0.2.0
pio run -e adafruit_qtpy_esp32s2_idf
pio run -e adafruit_qtpy_esp32s2_idf -t upload --upload-port /dev/qtpy2
```

`platformio.ini` sets `board_upload.wait_for_upload_port = false` for both
environments, because the orchestrator container exposes the stable
`/dev/qtpy2` alias rather than a fresh `/dev/tty*` node after the uploader's
reset. If the upload still fails, flashing `firmware.bin` at `0x10000` with
esptool preserves NVS and is the fallback.

Capture the baseline configuration before changing anything (requires the web
server to be reachable from the host). Use the device IP; mDNS is not
guaranteed on the measurement host:

```sh
DEVICE=http://192.168.110.243
for path in status about display settings/energy mqtt measurements; do
  curl -sS "$DEVICE/api/$path" > "baseline-$(echo "$path" | tr / -).json"
done
```

State-changing requests carry the CSRF header:

```sh
curl -sS -X POST "$DEVICE/api/settings/energy" \
  -H 'X-Requested-With: KlimaControl' -H 'Content-Type: application/json' \
  -d '{"wifi_power":52}'

curl -sS -X POST "$DEVICE/api/display" \
  -H 'X-Requested-With: KlimaControl' -H 'Content-Type: application/json' \
  -d '{"enabled":false}'
```

After the 60-second warm-up, run one window **on the measurement host, outside
any agent turn**. The historical `C1` reference used 1800 s; the follow-up
matrix uses 600 s:

```sh
tmux new-session -d -s power-matrix \
  "python3 scripts/measure_usb_power.py --seconds 600 \
     --output run-p52.csv --summary run-p52.json --label P52"
```

The logger polls the meter once per second; keep the process running for the
whole window. Replug the meter if it detaches (a plain reopen does not clear a
frozen FIFO). Because a replug changes the `hidraw` node, do not run the logger
inside a container whose `/dev/jtum120` was fixed at creation. See
[`POWER_MEASUREMENT_RUNBOOK.md`](POWER_MEASUREMENT_RUNBOOK.md).

For the energy-option matrix, `scripts/run_power_campaign.py` applies the API
setting, verifies it, waits for the restart/warm-up, runs the logger, and
restores the baseline:

```sh
python3 scripts/run_power_campaign.py --device "$DEVICE" \
  --runs P8 P34 P52 P68 P80 S0 S1 S2 DOFF DON --force --matrix-baseline
```

To obtain `B0`, disconnect the board's USB data host or use a charge-only cable
or data-blocking adapter on the data path, so the board's USB CDC is not
enumerated while power still comes through the meter. Record that arrangement
explicitly. The matrix requires the device and the measurement host to reach
each other on port 80.

## Limitations

- Single unit, one firmware build, one USB supply and cable.
- USB-input boundary, including regulator losses; not the 3.3 V rail.
- The exact power/data wiring is not recorded; `C1` is provisional until the
  wiring check shows the meter sees the board's total input current.
- `C1` and `C1-repeat` are console-attached; the ladder's console state is not
  recorded. No `B0` delta or console share is available.
- The load ladder has one 30-minute run per setting. Display cadence, LED, MQTT
  cadence, display-off and WiFi TX-power/sleep-mode values are measured, but
  there is no repeat per setting and no per-run RSSI record.
- The follow-up WiFi/display matrix uses 10-minute windows and has not been run;
  its shorter window cannot resolve changes below the repeat variation.
- Raw CSV/JSON for the six ladder windows and the baseline API snapshots are in
  `measurements/`; the `C1`/`C1-repeat` summaries are recorded in this report.
- No ambient-temperature record beyond the meter's onboard sensor.
- The meter's stated accuracy is a specification, not a calibration
  certificate; repeat-run variation is reported before sub-resolution deltas
  are interpreted.
- No battery-runtime, light-sleep, or 3.3 V-rail claim follows from this work.
