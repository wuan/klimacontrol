# Tasks

> **Session 2026-11-28:** `v0.2.0` was built and flashed, the meter protocol was
> verified, and a diagnostic probe was captured. The meter then detached from
> USB and the board's CDC re-enumerated away from the fixed serial node, so no
> 30-minute window was recorded. Tasks 1.1 and 1.5 are complete; task 1.2 is
> partly recorded; tasks 1.3–5.2 remain open. See `docs/POWER_BASELINE.md`.
>
> **Session 2026-11-29:** the meter enumerated again and the logger decoded a
> 3 s / 304-sample probe (about 100 Hz, 19.5 mA, 101 mW). That is a diagnostic
> probe, not a baseline; serial/HTTP access to the board is still not restored.

## 1. Prepare the measurement

- [x] 1.1 Check out tag `v0.2.0`, build with `pio run -e adafruit_qtpy_esp32s2_idf`, flash the unit, record the binary size (`firmware.bin` 1,524,240 B; 1,523,882 B flash reported), and verify the MAC through the ROM bootloader (`48:27:e2:46:c4:e4`). `/api/status` verification is part of task 1.3 because API access was lost after the flash.
- [ ] 1.2 Record the unit's MAC and device ID, the meter model/serial/resolution/accuracy (Joy-IT JT-UM120, FNIRSI FNB58-compatible, serial `077B70348830`), the USB supply and cable, the ambient temperature, and the WiFi AP/channel/RSSI at the device — verify every field has a value before the first run. Already recorded: MAC/device ID, meter model/serial, meter resolution and stated accuracy, supply voltage. Still missing: cable identification, ambient thermometer reading, WiFi AP/channel/RSSI.
- [ ] 1.3 Restore serial and HTTP API access (replug the meter, reopen/reset the board's serial console so `/dev/qtpy2` points at the current CDC instance), verify `/api/status` reports `v0.2.0` and the expected commit, then capture the baseline configuration through `GET /api/display`, `GET /api/settings/energy`, `GET /api/mqtt`, `GET /api/status`, `GET /api/about`, and `GET /api/measurements`; save the responses and verify the display, WiFi, LED, MQTT and sensor settings are the ones the report will name.
- [ ] 1.4 Confirm the unit is associated, MQTT is publishing, the display refreshes at its configured interval, no OTA update is in progress, and the boot log shows no reset or brownout — verify the condition holds for at least 5 minutes before measuring.
- [x] 1.5 Confirm how the JT-UM120 reports a 30-minute average — integrated mAh/Wh, or a sampling interval — and verify the chosen method can produce one average current and one average power figure without changing the device state. Resolved: the meter streams four voltage/current samples per 64-byte report at a nominal 100 Hz and does not transmit integrated totals; `scripts/measure_usb_power.py` polls `aa 83 ... 9e` once per second to keep reports flowing, CRC-checks and averages the samples over the measured window, then derives charge and energy from the window-integrated means. The 2026-11-29 5 s probe decoded 508 CRC-valid samples at 101.6 Hz with no poll failures.
- [ ] 1.6 Confirm the console control run's data path: verify whether the JT-UM120 carries USB data from its output to a downstream host. The meter's Micro-USB PC interface is separate from its power path. If the meter does not carry USB data, record C1 as not measurable with this instrument rather than moving the meter outside the measured path; if it does, record the cable arrangement used for C1.

## 2. Measure the baseline

- [ ] 2.1 Measure B0: baseline configuration with the board's USB CDC not enumerated, at least 5 minutes warm-up then exactly 30 minutes; record start/end meter readings, window duration, average mA, average W, integrated mAh/Wh, sample rate/coverage/poll failures, and the device state at both ends
- [ ] 2.2 Measure B0-repeat: reset to the same baseline, warm up, and run a second 30-minute window; verify the difference from B0 is recorded and compare it with the meter's resolution
- [ ] 2.3 Measure C1: same baseline with the board's USB CDC enumerated over a data path verified in task 1.6; record the 30-minute average and the delta from B0, so the console's contribution is visible rather than folded into the baseline. If the meter cannot carry USB data, record C1 as not measurable with this instrument
- [ ] 2.4 Verify no run silently restarted, browned out, or changed RSSI/channel/display cadence in a way that invalidates comparison; discard and repeat any run with a stalled stream, bad CRC, or materially low sample coverage

## 3. Measure added load

For every run below: reset to the baseline configuration, verify it through the API, warm up at least 5 minutes, measure exactly 30 minutes, then restore the baseline. Every load change in this section is applied through the HTTP API only; do not add an external resistive load or change the attached sensor set. If the baseline already stores a W value, skip that W run and record why.

- [ ] 3.1 L1 — set the display interval to 10 s (`POST /api/display` with the CSRF header), verify the stored value and refresh cadence, and record the 30-minute average and delta from B0
- [ ] 3.2 L2 — set `led_dark_after_s=0` (`POST /api/settings/energy`), verify the LED stays active, and record the 30-minute average and delta from B0
- [ ] 3.3 L3 — set the MQTT publish interval to 5 s (`POST /api/mqtt`), verify the stored interval and publish rate, and record the 30-minute average and delta from B0
- [ ] 3.4 L4 — disable the display (`POST /api/display` with `{"enabled": false}`), verify the panel is blank and the display makes no refreshes, and record the 30-minute average and delta from B0 as a negative control; skip if the baseline already has the display disabled
- [ ] 3.5 W1 — set `wifi_power=8` (2 dBm, the lowest accepted value) through `POST /api/settings/energy`, verify the value survives the restart and the device re-associates, warm up again, and record the 30-minute average and delta from B0; skip if the baseline already stores `8`
- [ ] 3.6 W2 — set `wifi_power=80` (20 dBm, the highest accepted value), verify the value survives the restart and re-association, warm up again, and record the 30-minute average and delta from B0
- [ ] 3.7 W3 — set `wifi_sleep_mode=1` (`WIFI_PS_MIN_MODEM`), verify the value survives the restart and re-association, warm up again, and record the 30-minute average and delta from B0
- [ ] 3.8 W4 — set `wifi_sleep_mode=2` (`WIFI_PS_MAX_MODEM`), verify the value survives the restart and re-association, warm up again, and record the 30-minute average and delta from B0; skip if the baseline already stores `2`
- [ ] 3.9 Restore the unit's pre-measurement configuration, verify every restored endpoint matches the record from task 1.3, and note any setting that could not be restored

## 4. Document the result

- [ ] 4.1 Create `docs/POWER_BASELINE.md` with the provenance table, method, raw runs, results, reproduction sequence, and limitations described in design D6 — verify every average has a 30-minute window, a build identity, and a configuration snapshot
- [ ] 4.2 Record the API load ladder and the WiFi TX-power/sleep-mode comparisons as deltas from B0, marking any delta below the meter resolution or repeat-run variation as **not distinguishable** rather than zero
- [ ] 4.3 After the measured runs exist, update `POWER_OPTIMIZATION.md` with a dated link to `docs/POWER_BASELINE.md` at the top and in "Testing & Verification", and verify every remaining mA figure that is still an estimate is still labelled as one. Do not replace the unmeasured statements while the baseline is incomplete.
- [ ] 4.4 After the measured runs exist, add a dated cross-reference in `docs/BUILD_PARITY_BASELINE.md` §1.5 and §Phase 4 pointing to the measured baseline, without changing the 2026-11-17 observations; verify the historical statements remain accurate for their date. Until then, link the status document only, without claiming a measured result.
- [ ] 4.5 Verify the reproduction steps in `docs/POWER_BASELINE.md` use the real endpoint names, CSRF header and accepted ranges, and that a reader can run them in order without guessing
- [ ] 4.6 Run `openspec validate --all --strict --no-interactive` and verify it passes; run any documentation link/format check the repository provides

## 5. Close out

- [ ] 5.1 Review the completed report against design D1–D5 and verify no claim exceeds the single unit, USB-input boundary, or the measured window
- [ ] 5.2 Archive the change with `/opsx:archive` after the documentation lands
