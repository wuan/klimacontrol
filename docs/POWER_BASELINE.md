# Power Baseline — measurement status

**Status: incomplete.** The measurement session on 2026-11-28 built and flashed
the baseline, verified the meter protocol, and captured a short diagnostic
probe, but the meter detached from USB before the first 30-minute window. Two
2026-11-29 probes confirmed the meter and logger; the second also validated the
polling command that keeps the meter streaming, but no 30-minute average exists
yet. The figures below are not a baseline and must not be quoted as one.

The protocol and provenance are recorded here so the campaign can be resumed
without re-deriving them. Tasks 1.3–5.2 in
`openspec/changes/add-energy-consumption-baseline/tasks.md` remain open (1.1 and
1.5 are complete; 1.2 is partly recorded).

## Provenance

| Item | Value |
|---|---|
| Date | 2026-11-28 build/flash session; 2026-11-29 logger probes |
| Firmware tag / commit | `v0.2.0` / `4584116129a9ea9ff7504ccc3d96642b697dee78` |
| Build | `pio run -e adafruit_qtpy_esp32s2_idf` (ESP-IDF, platform `espressif32@7.1.3`) |
| Firmware image | 1,523,882 B flash used (80.2 % of 1,900,544 B app partition); `firmware.bin` 1,524,240 B |
| Unit | Adafruit QT Py ESP32-S2, MAC `48:27:e2:46:c4:e4`, device ID `46C4E4`, hostname `klima-46c4e4` |
| Meter | Joy-IT JT-UM120, USB `2e3c:5558`, serial `077B70348830` (FNIRSI FNB58-compatible); separate Micro-USB PC interface |
| Meter firmware | not read; the session did not open the settings menu |
| Meter resolution | V/A/W `0.00001`; capacity `0.00001 Ah`; energy `0.00001 Wh`; temperature `1 °C` |
| Meter accuracy | V ±(0.2 ‰ + 2 digits); A/W ±(0.5 ‰ + 2 digits); capacity/energy accuracy not stated by the vendor (resolution only) |
| Supply | host USB port, meter inline; 5.189 V measured at the meter |
| Cable | not separately identified; same cable throughout the session |
| Ambient | no separate thermometer; meter onboard temperature 28.8–30.3 °C during the probe |
| WiFi AP / channel / RSSI | not captured; API access was lost before the first run |
| Console | The board's USB CDC was enumerated on the capture host during the probe. B0 requires it not enumerated (charge-only cable or data-blocking adapter if the meter carries USB data); the actual arrangement is recorded per run. |

The meter is a USB-input instrument. Its readings include the board's regulator
losses and do not represent the 3.3 V rail.

## Method (planned)

For each run: boot the fixed firmware, associate, confirm MQTT and display
operation, discard at least five minutes of warm-up, then measure exactly 30
minutes. The meter streams four samples per 64-byte HID report at a nominal
100 Hz but only emits a finite burst unless the host polls it with
`aa 83 ... 9e`. `scripts/measure_usb_power.py` polls once per second, reads every
queued report, CRC-checks each one, and writes one CSV row per second plus a
JSON summary. Average current and power are the arithmetic mean of the samples
over the measured window; integrated charge is mean current × window seconds /
3.6 (mAh), and integrated energy is mean power × window seconds / 3600 (Wh).
The summary records window length, observed sample rate, coverage, bad-CRC
count and poll failures; a run with no reports for more than 5 s, bad CRC
counts, or coverage materially below nominal is discarded and repeated, because
the integration assumes roughly uniform sampling.

One variable changes per run. Application load is created only through the HTTP
API (display interval, LED dark-mode threshold, MQTT interval, display off),
plus the WiFi TX-power and sleep-mode comparisons. Each run starts from the
same recorded baseline configuration and is compared with B0.

## Session log

1. `v0.2.0` was built with the IDF environment, flashed to the unit, and the
   MAC was verified through the ROM bootloader (`48:27:e2:46:c4:e4`). The build
   reported 1,523,882 B flash used.
2. The meter protocol was validated: the `aa 81`, `aa 82`, `aa 82` start
   commands produced CRC-valid `aa 04` data reports. A short probe decoded 28
   samples at 5.18922–5.18961 V, 0.02200–0.02649 A, 0.114–0.137 W and
   28.8–30.3 °C onboard temperature. **This probe is diagnostic only; it is not
   a 30-minute run and is not the baseline.**
3. A later attempt to reopen the meter timed out while writing the start
   commands, and the meter then detached from the USB bus; it no longer
   enumerated as `2e3c:5558`. The meter's FIFO can freeze when a consumer stops
   reading while it is streaming, and a plain reopen does not clear it.
4. The board's USB CDC re-enumerated to a new tty minor, while the session's
   fixed serial-node mapping still pointed at the old minor. Serial and HTTP
   API access were therefore unavailable, so no run could be configured or
   verified.
5. Recovery: replug the meter, reopen/reset the board's serial console so the
   device node points at the current CDC instance, then resume at task 1.3.
6. On 2026-11-29 the meter enumerated again as `2e3c:5558`. A 3.0 s probe decoded
   304 CRC-valid samples at about 100.2 Hz: mean 5.18875 V, 19.48 mA, 101.1 mW,
   27.2 °C onboard temperature, derived 0.0164 mAh and 0.0000851 Wh. The
   logger's charge calculation was corrected during this probe (it had treated
   a sample interval as a whole hour). **This is diagnostic only, not a
   30-minute run.** Board serial/HTTP access was not restored, so no run could
   be configured or verified.
7. A later 5.0 s probe validated the polling path: 127 reports / 508 CRC-valid
   samples at 101.6 Hz with zero bad CRC and zero poll failures, mean 5.18892 V,
   20.50 mA, 106.4 mW, 27.3 °C onboard temperature, derived 0.0285 mAh and
   0.000148 Wh. This confirms that a 30-minute window can keep streaming; it is
   still **diagnostic only**, not a baseline.

## Results

No 30-minute run has been recorded. There are no baseline, repeatability,
console, load-ladder, or WiFi TX-power/sleep-mode deltas to report yet. Both
diagnostic probes are short, uncontrolled observations on an unverified
configuration; a delta from either would be meaningless and is deliberately not
calculated.

## Reproduction

```sh
git checkout v0.2.0
pio run -e adafruit_qtpy_esp32s2_idf
pio run -e adafruit_qtpy_esp32s2_idf -t upload --upload-port /dev/qtpy2
```

Capture the baseline configuration before changing anything:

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

Run one window after the warm-up:

```sh
python3 scripts/measure_usb_power.py --seconds 1800 \
  --output run-b0.csv --summary run-b0.json --label B0
```

## Limitations

- Single unit, one firmware build, one USB supply and cable.
- USB-input boundary, including regulator losses.
- No ambient-temperature record beyond the meter's onboard sensor.
- No WiFi AP/channel/RSSI record for the session.
- The meter's stated accuracy is a specification, not a calibration
  certificate; repeat-run variation must be measured before sub-resolution
  deltas are interpreted.
- The meter streams samples rather than totals; charge and energy are integrated
  on the host from the measured window, so sample gaps or a stalled stream
  invalidate the run. The summary's sample rate and coverage are part of the
  evidence.
- No battery-runtime, light-sleep, or 3.3 V-rail claim follows from this work.
