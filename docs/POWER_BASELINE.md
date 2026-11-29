# Power Baseline — USB-input measurement

**Status: partial.** On 2026-11-29 the `v0.2.0` IDF build was rebuilt, flashed
and measured over two 30-minute windows at the USB input (`C1` and
`C1-repeat`). Both runs are **console-attached**; the charger-only baseline
(`B0`) and the API load ladder are still open because the test unit's web server
was unreachable from the measurement host. This report is a measured reference
for the configuration and wiring below, not a substitute for the missing runs.

## Provenance

| Item | Value |
|---|---|
| Date | 2026-11-29 (build/flash and `C1`); 2026-11-28 meter setup |
| Firmware tag / commit | `v0.2.0` / `4584116129a9ea9ff7504ccc3d96642b697dee78` |
| Build | `pio run -e adafruit_qtpy_esp32s2_idf` (ESP-IDF, platform `espressif32@7.1.3`) |
| Firmware image | 1,523,674 B flash used (80.2 % of 1,900,544 B app partition); `firmware.bin` 1,524,032 B |
| Unit | Adafruit QT Py ESP32-S2, MAC `48:27:e2:46:c4:e4`, device ID `46C4E4`, hostname `klima-46c4e4` |
| Device name | `Klima Test Display` (mDNS instance name) |
| Meter | Joy-IT JT-UM120, USB `2e3c:5558`, serial `077B70348830` (FNIRSI FNB58-compatible) |
| Meter interface | power path inline; the Micro-USB PC interface is separate from the measured board path |
| Meter firmware | not read; the session did not open the settings menu |
| Meter resolution | V/A/W `0.00001`; capacity `0.00001 Ah`; energy `0.00001 Wh`; temperature `1 °C` |
| Meter accuracy | V ±(0.2 ‰ + 2 digits); A/W ±(0.5 ‰ + 2 digits); capacity/energy accuracy not stated by the vendor (resolution only) |
| Supply | host USB port, meter inline; 5.188 V measured at the meter |
| Cable | not separately identified; same cable throughout the session |
| Ambient | no separate thermometer; meter onboard temperature 24.6 °C at the start, 27.4 °C average during `C1` and 28.5 °C during `C1-repeat` |
| WiFi AP / channel / RSSI | `Thoth`, channel 1; RSSI −38 → −45 dBm during `C1`, −47 → −44 dBm during `C1-repeat` |
| Network | IP `192.168.110.243`, mDNS `klima-46c4e4.local`, MQTT `mqtt.home.wuerl.net:1883`, prefix `sensors_test/Test` |
| Console | USB CDC enumerated on the capture host during `C1` and `C1-repeat`; charger-only wiring was not available for `B0` |
| Display | enabled, interval 60 s, rotation 0, second field humidity, third field sea-level pressure |
| WiFi settings | TX power 8 dBm, sleep mode `MAX_MODEM` (`2`) |
| Sensors | SHT4x (`0x44`) and BMP3xx; sensor set unchanged during the session |
| Control | target 18.0 °C, control disabled |
| LED dark threshold | not read; the web API was unreachable (see Session log) |

The meter is a USB-input instrument. Its readings include the board's regulator
losses and do not represent the 3.3 V rail.

## Method

For each run: boot the fixed firmware, associate, confirm MQTT and display
operation, discard at least five minutes of warm-up, then measure exactly 30
minutes.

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

One variable changes per run in a complete campaign. Application load is created
only through the HTTP API (display interval, LED dark-mode threshold, MQTT
interval, display off), plus the WiFi TX-power and sleep-mode comparisons. This
session measured the console-attached baseline; the API ladder was not
reachable.

## Session log

1. **2026-11-28:** `v0.2.0` was built and flashed, the meter protocol was
   verified, and a short diagnostic probe was captured. The meter then detached
   from USB and the board's CDC re-enumerated away from the fixed serial node,
   so no 30-minute window was recorded.
2. **2026-11-29 retry:** `v0.2.0` was rebuilt from the tag in a clean worktree
   and flashed at `0x10000` with the NVS partition preserved. The boot log
   reported WiFi association (`Thoth`, channel 1, RSSI −39), IP
   `192.168.110.243`, mDNS `klima-46c4e4.local`, MQTT connected, display enabled
   at 60 s, TX power 8 dBm and `MAX_MODEM`.
3. The unit was left to warm up. A six-minute precondition log showed uptime
   rising from 294 s to 688 s with RSSI −37 to −39 dBm, channel 1 and status
   `online` throughout; no reset or brownout appeared in the serial log.
4. `C1` was measured over a 30-minute window with the meter polling
   continuously: 45,002 reports / 180,008 samples, 100.0 % coverage, zero bad
   CRC and zero poll failures. The run completed without a reset; a serial
   diagnostic at uptime 2052 s was captured mid-run and showed the same boot.
5. The web API at `192.168.110.243:80` refused connections from the measurement
   host (the unit is on an isolated VLAN; MQTT is reachable outbound). The
   load-ladder runs in section 3 could therefore not be configured or verified,
   and `B0` (no USB data host) was not available with the supplied wiring. The
   change remains open.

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
this build, configuration and wiring. It includes the board's regulator losses
and the USB CDC console. It does **not** establish a charger-only (`B0`) figure
or the console's share, and it does not replace the planning estimates in
`POWER_OPTIMIZATION.md` for states that were not measured.

## Load ladder (not run)

The following planned runs were not executed because the web server was
unreachable from the measurement host. No delta is claimed for any of them.

| Run | Change from baseline | Status |
|---|---|---|
| B0 | board USB CDC not enumerated | not available with the supplied wiring |
| B0-repeat | none | superseded by `C1-repeat` |
| C1 | USB CDC host attached | measured (this report) |
| L1 | display interval 10 s | not run — API unreachable |
| L2 | `led_dark_after_s=0` | not run — API unreachable |
| L3 | MQTT interval 5 s | not run — API unreachable |
| L4 | display disabled | not run — API unreachable |
| W1 | `wifi_power=8` | already the baseline setting; would be skipped |
| W2 | `wifi_power=80` | not run — API unreachable |
| W3 | `wifi_sleep_mode=1` | not run — API unreachable |
| W4 | `wifi_sleep_mode=2` | already the baseline setting; would be skipped |

## Reproduction

Build and flash the tagged release:

```sh
git checkout v0.2.0
pio run -e adafruit_qtpy_esp32s2_idf
pio run -e adafruit_qtpy_esp32s2_idf -t upload --upload-port /dev/qtpy2
```

On the measurement host the PlatformIO uploader lost the fixed CDC node after
its 1200-bps touch; flashing `firmware.bin` at `0x10000` with esptool preserved
NVS and worked. The release upload command above remains the normal path.

Capture the baseline configuration before changing anything (requires the web
server to be reachable from the host):

```sh
for path in status about display settings/energy mqtt measurements; do
  curl -sS "http://klima-46c4e4.local/api/$path" > "baseline-$(echo "$path" | tr / -).json"
done
```

State-changing requests carry the CSRF header:

```sh
curl -sS -X POST http://klima-46c4e4.local/api/display \
  -H 'X-Requested-With: KlimaControl' -H 'Content-Type: application/json' \
  -d '{"interval":10}'
```

After at least five minutes of warm-up, run one window:

```sh
python3 scripts/measure_usb_power.py --seconds 1800 \
  --output run-c1.csv --summary run-c1.json --label C1
```

The logger polls the meter once per second; keep the process running for the
whole window. Replug the meter if it detaches (a plain reopen does not clear a
frozen FIFO).

To obtain `B0`, use a charge-only cable through the meter so the board's USB CDC
is not enumerated; record that arrangement explicitly. To run the load ladder,
the device and the measurement host must be able to reach each other on port 80.

## Limitations

- Single unit, one firmware build, one USB supply and cable.
- USB-input boundary, including regulator losses; not the 3.3 V rail.
- Only the console-attached run was measured. The USB CDC contribution is
  folded into the result; no `B0` delta is available.
- No API load ladder: display cadence, LED, MQTT cadence, display-off and WiFi
  TX-power/sleep-mode deltas were not measured.
- No ambient-temperature record beyond the meter's onboard sensor.
- The meter's stated accuracy is a specification, not a calibration
  certificate; repeat-run variation is reported before sub-resolution deltas
  are interpreted.
- No battery-runtime, light-sleep, or 3.3 V-rail claim follows from this work.
