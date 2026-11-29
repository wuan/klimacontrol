# Proposal

## Why

Issue #48 asks for a measured baseline of the current firmware's energy
consumption: a USB-meter average over 30 minutes, then the same measurement
with load added and the difference recorded. The repository cannot answer that
today. `POWER_OPTIMIZATION.md` states plainly that no meter has been connected
and that every mA figure is a planning estimate; `docs/BUILD_PARITY_BASELINE.md`
records the same gap for both builds. Without a measured baseline there is no
reference point for the WiFi power-save experiment, the rejected light-sleep
work, or any later optimisation: a change cannot be shown to have helped, and a
regression cannot be shown to have hurt.

## What Changes

- Define one measurement protocol: the available Joy-IT JT-UM120 USB multimeter
  (FNIRSI FNB58-compatible) inline between a 5 V supply and the board, a
  30-minute average integrated from the meter's decoded samples per scenario, a
  fixed firmware build and configuration, and recorded provenance (meter model,
  serial, resolution and accuracy, supply, unit, ambient conditions).
- Separate measurement from the agent workflow. The unit is **preflashed with
  the target release as a prerequisite**; a turn may prepare documentation or
  tooling, but the 30-minute logger runs on the measurement host, outside the
  turn. This avoids the turn time limit and fixed Docker device nodes going
  stale when the meter or board re-enumerates.
- Require a wiring check before calling a run the baseline. The meter must carry
  the board's total USB-input current; if the data host also supplies VBUS, the
  reading is only a partial load.
- Measure a **baseline** on the current release build and a **console-attached
  control run**, so the USB CDC console's own draw is not silently folded into
  the baseline.
- Measure a **load ladder** from the same baseline. Application load is created
  only through the existing HTTP API: faster display refresh, status LED held
  active, faster MQTT publishing, and display off as a negative control. The
  same series also compares the stored WiFi TX power and WiFi sleep mode against
  alternative values, because those settings are the other power-relevant
  controls the firmware exposes.
- Publish the raw runs, averages, deltas and caveats in `docs/POWER_BASELINE.md`.
  The document starts as a status and provenance record; it becomes the baseline
  report only once the 30-minute windows exist.
- Update `POWER_OPTIMIZATION.md` and the power sections of
  `docs/BUILD_PARITY_BASELINE.md` to link to the measured baseline and stop
  presenting planning estimates as the only available figures — but only after
  the measured runs land, so an unfinished campaign is never presented as a
  result.
- Keep the historical 2026-11-17 parity record intact; the new document
  supersedes its unmeasured power items without rewriting what was observed
  then.

No firmware behaviour changes. This change produces a measurement record and
corrects the documentation that currently says no such record exists.

## Capabilities

### New Capabilities

None. The deliverable is a measurement and documentation artifact, not an
observable firmware behaviour, so no spec-level requirement changes. The change
sets `skip_specs: true` in `.openspec.yaml`.

### Modified Capabilities

None.

## Impact

- **Documentation**: new `docs/POWER_BASELINE.md` and
  `docs/POWER_MEASUREMENT_RUNBOOK.md`; edits to `POWER_OPTIMIZATION.md` and
  `docs/BUILD_PARITY_BASELINE.md`.
- **Tooling**: host-side logger `scripts/measure_usb_power.py` for the JT-UM120
  hidraw interface, its fake-report unit tests, and
  `scripts/run_power_campaign.py` to apply one API setting per run, verify the
  restart/warm-up, measure, and restore the baseline. The measurement is run on
  the host, not by an agent turn; flashing the target release is a prerequisite.
- **Firmware**: none.
- **Hardware**: one known QT Py ESP32-S2 unit, the available Joy-IT JT-UM120
  USB multimeter (FNIRSI FNB58-compatible, serial `077B70348830`), a 5 V USB
  supply, and the existing display/LED/sensor hardware used at baseline.
- **Out of scope**: optimising consumption, changing WiFi/LED/display defaults,
  battery-life claims, and characterising the 3.3 V regulator with an external
  resistive load.
