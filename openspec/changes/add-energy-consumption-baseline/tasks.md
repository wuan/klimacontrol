# Tasks

> **Session 2026-11-28:** `v0.2.0` was built and flashed, the meter protocol was
> verified, and a diagnostic probe was captured. The meter then detached from
> USB and the board's CDC re-enumerated away from the fixed serial node, so no
> 30-minute window was recorded.
>
> **Session 2026-11-29:** `v0.2.0` was flashed before the campaign; the logger
> now polls the meter (`aa 83`) so a window streams continuously. Two
> console-attached 30-minute runs (`C1` and `C1-repeat`) completed with 100.0 %
> sample coverage, zero bad CRC, zero poll failures and no reset. The measurement
> host then reached the API and ran the six 30-minute load-ladder windows
> (`L1`–`L4`, `W2`, `W3`) from 11:35 to 15:00 UTC, restoring the stored baseline
> after every run. `B0` (board CDC not enumerated) was unavailable with the
> supplied wiring, and the exact power/data wiring is still unverified. See
> `docs/POWER_BASELINE.md` §Power usage by release; the change remains open.
>
> **Follow-up matrix (planned):** every WiFi TX-power value (`P8`–`P80`), every
> sleep mode (`S0`–`S2`) and display on/off (`DON`/`DOFF`) is measured in a
> 10-minute window after a 60-second warm-up. The matrix baseline keeps
> the display off; `P8`, `S2` and `DOFF` are baseline-value series measured with
> `--force`, and `DON` is the display-on comparison.
>
> **Execution model from 2026-11-29:** the campaign is host-side. The unit is
> preflashed with the target release as a prerequisite. A turn may update
> documentation or tooling, but the logger process runs outside the turn, on the
> measurement host. See `docs/POWER_MEASUREMENT_RUNBOOK.md`.

## 1. Prerequisites (outside the measurement window)

- [x] 1.1 Flash the unit with tag `v0.2.0` and the `adafruit_qtpy_esp32s2_idf`
      build before measuring; record the binary size (`firmware.bin`
      1,524,032 B; 1,523,674 B flash reported) and the MAC
      (`48:27:e2:46:c4:e4`). Building and flashing are prerequisites, not
      measurement steps; a window never rebuilds or reflashes the unit.
- [x] 1.2 Record the unit's MAC and device ID, the meter model/serial/
      resolution/accuracy (Joy-IT JT-UM120, FNIRSI FNB58-compatible, serial
      `077B70348830`), the USB supply and cable, the ambient temperature, and
      the WiFi AP/channel/RSSI at the device. Recorded: MAC/device ID
      `48:27:e2:46:c4:e4` / `46C4E4`; meter model/serial, resolution and stated
      accuracy; 5.188 V supply; meter onboard 24.6 °C at the start; AP `Thoth`,
      channel 1, RSSI −38 to −47 dBm.
- [x] 1.3 Prepare the measurement host: verify read/write access to
      `/dev/jtum120` under one consistent udev group, HTTP access to the device
      on port 80, Python 3, and a long-lived `tmux`/`systemd-run` process. The
      logger must run outside a turn; serial `/dev/qtpy2` access is optional.
      Verified for `C1`, `C1-repeat` and the six ladder windows; the logger
      stayed outside the turn.
- [ ] 1.4 Verify the power/data wiring before calling any run the baseline:
      record the exact cable arrangement and prove the meter carries the
      board's total USB-input current. If the data host also supplies VBUS, the
      meter is only seeing part of the load. **Open:** the exact arrangement is
      not recorded; the meter and board enumerated on separate host ports.
- [x] 1.5 Capture the baseline configuration through `GET /api/display`,
      `GET /api/settings/energy`, `GET /api/mqtt`, `GET /api/status`,
      `GET /api/about`, and `GET /api/measurements`; save the responses and
      verify display, WiFi, LED, MQTT and sensor settings. Saved as
      `measurements/baseline-*.json`: display on at 60 s, `wifi_power=8`,
      `wifi_sleep_mode=2`, `led_dark_after_s=60`, MQTT on at 15 s.
- [x] 1.6 Confirm how the JT-UM120 reports a 30-minute average. Resolved: it
      streams four voltage/current samples per 64-byte report at a nominal
      100 Hz and does not transmit integrated totals;
      `scripts/measure_usb_power.py` polls `aa 83 ... 9e` once per second,
      CRC-checks
      every report, averages the samples over the measured window, and derives
      charge and energy from the window-integrated means. `C1` decoded 180,008
      samples at 100.0 Hz with no poll failures.
- [x] 1.7 Confirm the unit is associated, MQTT is publishing, the display
      refreshes at its configured interval, no OTA update is in progress, and
      the boot log shows no reset or brownout for at least 5 minutes before
      measuring. Six-minute precondition: uptime 294 → 688 s, RSSI −37 to
      −39 dBm, channel 1, status `online`, no reset in the serial log.

## 2. Baseline runs (host-side, outside a turn)

- [ ] 2.1 Measure B0: baseline configuration with the board's USB CDC not
      enumerated, at least 5 minutes warm-up then exactly 30 minutes; record
      start/end state, window duration, average mA/W, integrated mAh/Wh,
      sample rate/coverage/poll failures, and the meter summary. **Blocked:**
      the charge-only/data-blocking wiring is not recorded and the wiring check
      is open.
- [ ] 2.2 Measure B0-repeat: reset to the same baseline, warm up, and run a
      second 30-minute window; compare the difference with the meter
      resolution. **Blocked:** no `B0` window yet. `C1-repeat` is not a
      `B0-repeat`.
- [x] 2.3 Measure C1: same baseline with the board's USB CDC enumerated;
      record the 30-minute average and the delta from B0. `C1` measured
      20.994 mA / 108.933 mW; the delta from `B0` is unavailable, and the result
      is provisional until task 1.4 verifies the data path and power wiring.
- [x] 2.4 Measure C1-repeat: repeat the console-attached run and record the
      difference from `C1` against the meter resolution and observed variation.
      `C1-repeat` measured 20.842 mA / 108.153 mW, −0.72 % from `C1`.
- [x] 2.5 Verify no run silently restarted, browned out, or changed
      RSSI/channel/display cadence in a way that invalidates comparison;
      discard and repeat any run with a stalled stream, bad CRC, or materially
      low sample coverage. Both runs had 100.0 % coverage, zero bad CRC, zero
      poll failures; uptime increased monotonically and serial diagnostics
      showed the same boot. RSSI moved −38 → −45 dBm (`C1`) and −47 → −44 dBm
      (`C1-repeat`); channel stayed 1.

## 3. Measure added load

For the 2026-11-29 runs below: reset to the baseline configuration, verify it
through the API, warm up at least 5 minutes, measure exactly 30 minutes, then
restore the baseline. Every load change is applied through the HTTP API only; do
not add an external resistive load or change the attached sensor set. The
follow-up matrix in tasks 3.10–3.20 uses 10-minute windows and measures the
baseline-value series instead of skipping it.

- [x] 3.1 L1 — set the display interval to 10 s (`POST /api/display` with the
      CSRF header), verify the stored value and refresh cadence, and record the
      30-minute average. Measured 20.581 mA / 106.778 mW, −0.413 mA vs `C1`; the
      `B0` delta is unavailable.
- [x] 3.2 L2 — set `led_dark_after_s=0` (`POST /api/settings/energy`), verify
      the LED stays active, and record the 30-minute average. Measured 20.815 mA
      / 108.000 mW, −0.179 mA vs `C1`; within the observed repeat variation.
- [x] 3.3 L3 — set the MQTT publish interval to 5 s (`POST /api/mqtt`), verify
      the stored interval and publish rate, and record the 30-minute average.
      Measured 22.981 mA / 119.235 mW, +1.987 mA vs `C1`.
- [x] 3.4 L4 — disable the display (`POST /api/display` with
      `{"enabled": false}`), verify the panel is blank and the display makes no
      refreshes, and record the 30-minute average as a negative control.
      Measured 17.409 mA / 90.332 mW, −3.585 mA vs `C1`.
- [x] 3.5 W1 — set `wifi_power=8` (2 dBm, the lowest accepted value) through
      `POST /api/settings/energy`, verify the value survives the restart and the
      device re-associates, warm up again, and record the 30-minute average.
      Skipped: the baseline already stores `8`.
- [x] 3.6 W2 — set `wifi_power=80` (20 dBm, the highest accepted value), verify
      the value survives the restart and re-association, warm up again, and
      record the 30-minute average. Measured 20.318 mA / 105.425 mW, −0.676 mA
      vs `C1`; the direction is not treated as a saving without a repeat.
- [x] 3.7 W3 — set `wifi_sleep_mode=1` (`WIFI_PS_MIN_MODEM`), verify the value
      survives the restart and re-association, warm up again, and record the
      30-minute average. Measured 25.940 mA / 134.586 mW, +4.946 mA vs `C1`.
- [x] 3.8 W4 — set `wifi_sleep_mode=2` (`WIFI_PS_MAX_MODEM`), verify the value
      survives the restart and re-association, warm up again, and record the
      30-minute average. Skipped: the baseline already stores `2`.
- [x] 3.9 Restore the unit's pre-measurement configuration, verify every
      restored endpoint matches the record from task 1.5, and note any setting
      that could not be restored. `run_power_campaign.py` restored the baseline
      after every run; the stored TX power, sleep mode, display interval, LED
      threshold and MQTT configuration matched the baseline snapshot.

The tasks above are the 2026-11-29 30-minute ladder. The follow-up matrix below
uses **10-minute windows** and sweeps every WiFi TX-power value, every WiFi sleep
mode, and display on/off. Use `--matrix-baseline` to turn the display off before
starting, and restore it afterwards; the WiFi baseline values come from the
unit's stored configuration (Phase 4: TX `8`, sleep `MAX_MODEM`), with the
60-second warm-up before each window. `P8`, `S2` and
`DOFF` are baseline-value series measured with `--force`; the wrapper does not
POST or restart for them. `DON` is the display-on comparison.

- [ ] 3.10 P8 — measure the baseline TX-power series (`wifi_power=8`) for 600 s
      after warm-up; record the average and the difference from the other P runs.
- [ ] 3.11 P34 — set `wifi_power=34`, wait for restart/warm-up, measure 600 s.
- [ ] 3.12 P52 — set `wifi_power=52`, wait for restart/warm-up, measure 600 s.
- [ ] 3.13 P68 — set `wifi_power=68`, wait for restart/warm-up, measure 600 s.
- [ ] 3.14 P80 — set `wifi_power=80`, wait for restart/warm-up, measure 600 s.
- [ ] 3.15 S0 — set `wifi_sleep_mode=0` (`NONE`), wait for restart/warm-up,
      measure 600 s.
- [ ] 3.16 S1 — set `wifi_sleep_mode=1` (`MIN_MODEM`), wait for
      restart/warm-up, measure 600 s.
- [ ] 3.17 S2 — measure the baseline sleep-mode series (`wifi_sleep_mode=2`,
      `MAX_MODEM`) for 600 s after warm-up.
- [ ] 3.18 DOFF — with the display off, measure the display baseline series for
      600 s after warm-up.
- [ ] 3.19 DON — enable the display, verify it refreshes, measure 600 s.
- [ ] 3.20 Restore the stored configuration and verify the baseline snapshot;
      append the matrix results to `docs/POWER_BASELINE.md` only after every
      run has an artifact.

## 4. Document the result

- [x] 4.1 Create `docs/POWER_BASELINE.md` with the provenance table, method,
      raw runs, results, reproduction sequence, and limitations described in
      design D6. The report records the two reference windows, the six historical
      ladder windows, a `v0.2.0` entry under §Power usage by release, and the
      planned 10-minute WiFi/display matrix; it explicitly marks the missing
      `B0` and wiring verification.
- [x] 4.2 Record the historical API load ladder and the WiFi
      TX-power/sleep-mode comparisons, marking any delta below the meter
      resolution or repeat-run variation as **not distinguishable** rather than
      zero. The ladder is reported against `C1` because `B0` is unavailable;
      `L1`/`W2` are not treated as savings and `L2` is within the observed
      variation. The 10-minute full matrix remains task 3.10–3.20.
- [x] 4.3 Update `POWER_OPTIMIZATION.md` with a dated link to
      `docs/POWER_BASELINE.md` at the top and in "Testing & Verification", and
      verify every remaining mA figure that is still an estimate is still
      labelled as one. The measured `C1` figure is added while the planning
      estimates remain labelled as estimates.
- [x] 4.4 Add a dated cross-reference in `docs/BUILD_PARITY_BASELINE.md` §1.5
      and §Phase 4 pointing to the measured baseline, without changing the
      2026-11-17 observations. Both sections carry the 2026-11-29 follow-up and
      keep the historical observations intact.
- [x] 4.5 Create `docs/POWER_MEASUREMENT_RUNBOOK.md` and verify the report's
      reproduction steps use the real endpoint names, CSRF header, accepted
      ranges, the device IP rather than mDNS, and a host-side logger command.
- [ ] 4.6 Commit the raw CSV/JSON and baseline API snapshots for every measured
      window so the averages can be checked from data. **Pending:** the
      artifacts exist under `measurements/` but are not committed.
- [x] 4.7 Run `openspec validate --all --strict --no-interactive` and verify it
      passes; run the USB meter logger and campaign-wrapper unit tests and the
      repository's documentation/format checks.
- [x] 4.8 Add `scripts/run_power_campaign.py` to apply one API setting per run,
      verify it, wait for restart/warm-up, run the logger, and restore the
      baseline. The default window is now 600 s and the full matrix labels are
      supported; `--force` measures baseline-value series. Verified with
      `--dry-run` and unit tests; the wrapper refuses `B0` while `lsusb` still
      shows the board CDC.

## 5. Close out

- [x] 5.1 Review the completed report against design D1–D5 and verify no claim
      exceeds the single unit, USB-input boundary, wiring caveat, or measured
      window.
- [ ] 5.2 Archive the change with `/opsx:archive` after the documentation lands.
      Not archived: `B0`, `B0-repeat` and the wiring check are still open, so the
      change remains active.
