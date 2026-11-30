# Design

## Context

See `proposal.md` — Why.

The project currently has two build environments. `adafruit_qtpy_esp32s2_idf`
is the release path used by `.github/workflows/release.yml`; the Arduino
environment remains buildable for parity work. Power management is only
available in the IDF build (`CONFIG_PM_ENABLE`, DFS 80/40 MHz). The test unit
used for the Phase 4 experiments has the display enabled and is configured with
`wifi_power=8` (8 dBm), `wifi_sleep_mode=2` (`MAX_MODEM`) and
`led_dark_after_s=60`. That is a valid current deployment, but it is not the
default configuration, so it cannot be used as an unlabelled baseline.

The current documentation is explicit that no meter was connected on
2026-11-17. `POWER_OPTIMIZATION.md` labels every mA figure as a planning
estimate; `docs/BUILD_PARITY_BASELINE.md` §1.5 and §Phase 4 report the same
gap. Those historical statements are accurate for their dates and must not be
rewritten.

The meter now available for the measurement session is a **Joy-IT JT-UM120**
(FNIRSI FNB58-compatible, USB ID `2e3c:5558`, serial `077B70348830`). It has
USB-A/USB-C power inputs and outputs plus a separate Micro-USB PC interface that
streams voltage/current samples; it does not transmit integrated charge or
energy, so the host logger integrates them. The manual does not document USB
data pass-through, so the console control run's data path still has to be
verified. The 2026-11-28 probe confirmed CRC-valid sample decoding, and
2026-11-29 probes validated the logger over 304 and 508 samples. Its model,
serial, resolution and stated accuracy are recorded in the report's provenance
table rather than assumed.

## Measurement execution model

The measurement campaign is a **host-side operation, not an agent turn**. A
turn may update this change, the logger, or the runbook, but it SHALL NOT build,
flash, or own a measurement window. The unit is preflashed with the target release
before the campaign starts; verifying the version and configuration is part of
the prerequisites.

This separation is deliberate:

- the orchestrator's turn limit is shorter than the campaign, so a window owned
  by a turn is interrupted;
- Docker binds `/dev/jtum120` and `/dev/qtpy2` when a container starts, so a
  meter replug or board re-enumeration makes those nodes stale mid-turn;
- a measurement host can keep one logger process alive across warm-up and the
  full window without exposing a turn to a 30-minute timeout.

The runbook is [`docs/POWER_MEASUREMENT_RUNBOOK.md`](../../../docs/POWER_MEASUREMENT_RUNBOOK.md).
The measurement host needs meter access under one consistent udev group, HTTP
access to the device on port 80 for the energy-option matrix, and Python 3.

## Goals / Non-Goals

**Goals:**

- Produce one reproducible window average for a labelled build and
  configuration, measured at the USB input with a meter.
- Record the measurement conditions well enough that another person can repeat
  the run and understand what changed.
- Measure API-created application load and the WiFi TX-power/sleep-mode
  alternatives one at a time against that baseline and report the delta,
  including when the delta is below the meter's resolution.
- Replace "unmeasured" as the project's only answer without pretending that a
  planning estimate became a measurement.

**Non-Goals:**

- Optimising power consumption or changing WiFi, LED, display or MQTT defaults.
- Measuring battery runtime, sleep current, or the 3.3 V regulator's efficiency
  with an external resistive load.
- Comparing every firmware build. The release build is the baseline; a second
  build comparison is a follow-up only if the baseline exposes a question that
  needs it.
- Adding firmware telemetry or a measurement mode. Existing HTTP endpoints and
  the meter are sufficient.

## Decisions

### D1: Preflashed baseline unit

Use the **current release build**: tag `v0.2.0`, built with
`pio run -e adafruit_qtpy_esp32s2_idf`, flashed to one known unit **before**
the measurement campaign starts. Record the tag, commit SHA, binary size and
the `/api/status` or boot-log version string. Building and flashing are
prerequisites, not measurement steps; a measurement window never rebuilds or
reflashes the unit. The IDF build is chosen because it is the release path and
because its power management is the state future changes will be compared
against.

Use the Phase 4 test unit (MAC `48:27:e2:46:c4:e4`, device ID `46C4E4`) unless
it is unavailable, in which case record the substitute unit's MAC and device
ID. The unit must have the display attached and at least one I2C sensor so the
baseline and console runs use a stable hardware set; the sensor set is recorded
once at the start and is not changed during the matrix, because load is
created only through the HTTP API.

Alternative considered: the Arduino build. Rejected as the primary baseline
because it cannot enable DFS and is no longer the release path; it would
measure a build the project does not ship.

### D2: Measure at the USB input, with and without the console

The JT-UM120 has a separate Micro-USB PC interface, so it can stream samples to
the logging host while its USB-A/USB-C path carries power to the board. The
primary baseline is measured with the board's **USB CDC not enumerated**:
connect a 5 V supply to the meter input, the board to the meter output, and the
meter's PC interface to the logging host. If the meter carries USB data, use a
charge-only cable or data-blocking adapter at its output; the arrangement is
recorded for every run.

A separate control run uses a data-carrying path with the board's USB CDC
enumerated to quantify the console's contribution. Whether the JT-UM120 carries
USB data must be verified during the session. If it does not, C1 cannot be
measured with the meter inline; record that limitation rather than moving the
meter outside the measured path and presenting the result as a console delta.

**Wiring SHALL be verified before C1 is called the baseline.** The meter must
carry the board's total USB-input current. If the board also receives VBUS from
the data host, the meter only measures part of the load. The runbook records
the exact arrangement (for example a data-only cable with VBUS blocked and the
board powered from the meter output through the 5 V pad). Until that check
passes, `C1` is a console-attached reference, not the baseline.

Alternatives considered:

- **Host-attached for every run** — easier logging, but folds USB CDC and host
  charging behaviour into the baseline and makes it unrepresentative.
- **Measure the 3.3 V rail with a shunt** — more direct, but requires opening
  the hardware and is not the instrument the issue specifies.
- **Measure at the wall socket** — includes charger losses; the USB meter is the
  intended boundary.

The report SHALL state that the figures are USB-input power and include the
board's regulator losses, not 3.3 V rail power.

### D3: A 10-minute window, integrated from decoded meter samples

For each scenario: start the preflashed unit, associate, confirm MQTT and
display operation, then discard the warm-up period and start the window. The
follow-up energy-option matrix uses a **60-second warm-up** and a **10-minute**
(600 s) window; the 2026-11-29 reference runs remain historical 5-minute
warm-ups and 30-minute windows. The logger is
started on the measurement host under `tmux`, `systemd-run`, or an equivalent
long-lived process; it is not owned by an agent turn. The JT-UM120 streams four samples per 64-byte HID report
at a nominal 100 Hz, emits reports as a finite burst unless polled, and does
not transmit integrated charge or energy totals. `scripts/measure_usb_power.py`
keeps one process open for the whole window, polls `aa 83 ... 9e` once per
second, drains every queued report, CRC-checks each one, writes 1 Hz CSV
buckets, and writes a JSON summary.

Average current and average power are the arithmetic mean of the decoded
samples over the measured window. Integrated charge is mean current × window
seconds / 3.6 (mAh); integrated energy is mean power × window seconds / 3600
(Wh). The summary records the window length, observed sample rate, coverage,
bad-CRC count and poll failures. A run with no reports for more than 5 s, bad
CRC counts, or coverage materially below the nominal 100 Hz is discarded and
repeated, because integration over the wall-clock window assumes roughly
uniform sampling. If the meter's own display shows integrated totals, record
them as a cross-check only; the host integration is authoritative because it is
the value the report can reproduce.

A 10-minute window at a 60 s display interval contains about 10 refreshes, and
at the default 15 s MQTT interval about 40 publish cycles, so it still spans the
bursty parts of normal operation rather than a quiet moment. It is long enough
to rank the energy options but shorter than the 30-minute reference; deltas
below the repeat-run variation still need a repeat.

Alternative considered: a 5-minute run. Rejected as too short to average the
refresh and WiFi TX bursts; 10 minutes is the accepted minimum.

### D4: One load change at a time, with a reset between runs

Start from a documented **current-deployment baseline** and change one
variable per run. Each matrix run is 10 minutes after the same warm-up, on the
same unit, supply, cable and meter. Reset the configuration to baseline between
runs and verify the reset through the API before starting the meter.

Baseline configuration, recorded from the device rather than assumed:

| Setting | Baseline value |
|---|---|
| Firmware | `v0.2.0`, IDF build, version string and commit recorded from `/api/status` |
| Meter | Joy-IT JT-UM120 (FNIRSI FNB58-compatible), serial `077B70348830`, firmware/resolution/accuracy recorded |
| Display | The historical deployment had it enabled at 60 s; the matrix baseline sets it **off** (`DOFF`) via `--matrix-baseline`, which restores the stored state afterwards |
| WiFi TX power | as stored on the unit (record it). The Phase 4 unit held `8` (2 dBm); the matrix measures every accepted value, including the baseline value |
| WiFi sleep mode | as stored on the unit (record it). The Phase 4 unit held `2` (`MAX_MODEM`); the matrix measures every mode, including the baseline mode |
| LED dark mode | as stored on the unit (record it). The Phase 4 unit held `60` s |
| MQTT | enabled, interval as stored (record it; the default is 15 s), publishing |
| Sensors | whatever is attached (record the set; do not change it during the matrix) |
| Console | USB CDC not enumerated for the primary run (charge-only cable or data-blocking adapter if the meter carries USB data) |

The unit is a **current deployment**, not a factory-default unit: its stored
values must be read from the device and recorded, never substituted with the
compiled defaults. The matrix still measures the baseline-value series; the
wrapper's `--force` option records them without changing the device.

The measurement host MUST reach the device's HTTP API on port 80. An
outbound-only MQTT path is not sufficient for the matrix, because the
firmware's MQTT command surface does not expose display, LED, MQTT-interval or
WiFi-power settings. If the host and device are on isolated VLANs, the network
is a prerequisite to fix before the ladder, not a reason to infer deltas.

A host-side wrapper, `scripts/run_power_campaign.py`, applies one patch,
verifies it, waits for a restart/warm-up, runs the meter logger, and restores
the baseline. It skips a baseline-matching run unless `--force` is set; `--force`
measures that series without an API POST. It refuses `B0` while `lsusb` still
shows the board CDC. It does not change the meter wiring.

The follow-up energy-option matrix sweeps every exposed WiFi setting and the
display state. Application load is created only through the HTTP API; no
external resistive load or extra sensor is added:

| Run | Change from baseline | What it isolates |
|---|---|---|
| P8 | `wifi_power=8` (baseline value) | Baseline series / repeatability |
| P34 | `wifi_power=34` | Next TX-power step |
| P52 | `wifi_power=52` | Mid TX-power step |
| P68 | `wifi_power=68` | High TX-power step |
| P80 | `wifi_power=80` | Highest TX-power step |
| S0 | `wifi_sleep_mode=0` (`NONE`) | Sleep disabled |
| S1 | `wifi_sleep_mode=1` (`MIN_MODEM`) | Minimum modem sleep |
| S2 | `wifi_sleep_mode=2` (`MAX_MODEM`, baseline value) | Baseline series / repeatability |
| DOFF | display disabled (matrix baseline) | Baseline series / repeatability |
| DON | display enabled | Display's share |

The matrix baseline is display **off**, with TX power and sleep mode taken from
the unit's stored configuration (the Phase 4 unit held `8` and `MAX_MODEM`).
`run_power_campaign.py --matrix-baseline` turns the display off before the
snapshot and restores the pre-campaign display state after the last run, so the
display does not need to be set by hand. `P8`, `S2` and `DOFF` therefore match
the baseline configuration but are still measured as explicit series (`--force`)
so every setting has an artifact and the repeated baseline values expose drift. All WiFi labels use values accepted by
`POST /api/settings/energy` (`wifi_power` ∈ {8, 34, 52, 68, 80};
`wifi_sleep_mode` ∈ {0, 1, 2}) and restart the device, so warm-up restarts with
them. Each run is compared with the baseline, not with the previous run.

The earlier `L1`–`L4`/`W2`/`W3` ladder remains reproducible with the same
wrapper for the 2026-11-29 artifacts; the matrix above supersedes it for the
option sweep.

Alternatives considered:

- **Change several loads together** — saves time but makes the delta
  unattributable, which defeats the purpose.
- **Use only synthetic CPU load** — does not represent any shipped feature and
  cannot be mapped back to a user-visible setting.
- **Add a second I2C sensor** — rejected after review: load should be created
  through the Web API, and an extra sensor changes the hardware set rather than
  an application setting.

### D5: Report resolution, uncertainty and non-results honestly

Record the meter model (Joy-IT JT-UM120, FNIRSI FNB58-compatible), serial,
current/energy resolution, and stated accuracy. A delta smaller than the
resolution or repeat-run variation SHALL be reported as **not distinguishable
with this instrument**, not as zero and not as a saving. The window-integrated
mean from the logger is authoritative for the window average; instantaneous
peaks and the meter's own display values are context only. Sub-resolution deltas
are not rounded up into a claim.

The report SHALL include the device state at the start and end of every run:
version, uptime, RSSI/channel, IP, display interval and refresh count estimate,
MQTT interval, LED setting, sensor set, and any reset reason observed. This is
what lets a later reader decide whether a comparison is valid.

### D6: Documentation shape and historical preservation

Create `docs/POWER_BASELINE.md` with:

1. Provenance table — date, firmware tag/commit, build environment, unit,
   meter model/serial/resolution/accuracy, supply, ambient temperature, baseline
   configuration.
2. Method — meter placement, warm-up, window, reset procedure, calculations.
3. Raw runs — start/end meter readings, duration, derived averages.
4. Results — baseline, console control, repeatability, and the WiFi/display
   energy-option matrix, with deltas and resolution caveats.
5. Reproduction — exact API calls and sequence.
6. Limitations — USB-input boundary, single unit, WiFi environment, no battery
   or sleep-current claim.

`POWER_OPTIMIZATION.md` gains a dated link at the top and in the
"Testing & Verification" section, and its remaining mA figures stay labelled
as estimates where they are still estimates. `docs/BUILD_PARITY_BASELINE.md`
gains a dated cross-reference in §1.5/§Phase 4 stating that the measured
baseline now exists, without changing the 2026-11-17 observations.

Create `docs/POWER_MEASUREMENT_RUNBOOK.md` alongside the report. It records the
preflashed-unit prerequisite, host-side udev/API access, the `tmux` or
`systemd-run` logger command, the wiring checks, the matrix calls, and the
recovery steps. The report links to it instead of embedding a turn-length
procedure.

Alternative considered: put the results in `POWER_OPTIMIZATION.md` directly.
Rejected because that guide is advice and history; a baseline report with raw
runs and provenance needs its own stable document.

## Risks / Trade-offs

- **The orchestrator turn limit ends a run** → keep the logger outside the turn;
  the unit is preflashed and the measurement host owns the window.
- **A USB replug or board reset invalidates a fixed container node** → run the
  logger on the host, not inside a container bound to `/dev/jtum120` or
  `/dev/qtpy2`.
- **Meter resolution is too coarse for small load deltas** → use integrated
  charge/energy over the window, and report sub-resolution deltas as not
  distinguishable; do not claim a saving.
- **USB CDC changes the reading** → primary run leaves the board's CDC
  unenumerated; a separate console-attached control run quantifies it, or is
  recorded as not measurable if the meter cannot carry USB data.
- **WiFi environment drift** → record RSSI/channel/IP and keep the unit and AP
  in the same place; repeat the baseline and treat a difference larger than the
  repeat-run variation as a warning about comparability.
- **Display refresh is bursty** → 10-minute window and recorded interval;
  report estimated refresh count, not a single instantaneous peak.
- **Meter burden voltage or a poor cable causes a brownout** → verify boot and
  WiFi association on every run; if the meter itself destabilises the board,
  record that and use a shorter/quality cable rather than silently accepting
  resets.
- **Configuration reset is incomplete** → snapshot the relevant endpoints
  before each run and compare them with the baseline snapshot; abort the run if
  they differ.
- **The historical docs become contradictory** → every edit names its date and
  links to the baseline; the old "unmeasured" statements remain true for their
  observation date.
- **One unit is not the fleet** → the report bounds the claim to this unit and
  build; it does not claim a population average.

## Migration Plan

This change deploys no firmware and has no runtime migration. The sequence is:

| Phase | Work | Gate |
|---|---|---|
| 0 | Flash the unit with `v0.2.0` (prerequisite), verify unit/meter/API/wiring, record baseline configuration | Reproducible provenance recorded; measurement host can reach `/dev/jtum120` and port 80 |
| 1 | Measure baseline and console control on the host, outside a turn | Reference windows complete; repeat run within meter resolution |
| 2 | Measure the WiFi/display matrix one change at a time | Each 10-minute run resets to baseline; every option has an artifact |
| 3 | Write `docs/POWER_BASELINE.md` and update links | Every figure dated, attributed and labelled measured/estimate |
| 4 | Validate OpenSpec and review docs | `openspec validate --all --strict` green |

The measurement host, not an agent turn, owns phase 1–2. A turn that prepares
the campaign must not start a measurement window.

Rollback is simply discarding the measurement branch/document; no device state
is migrated. The unit's configuration is restored to its pre-measurement
values at the end and recorded.

## Open Questions

- **What does "adding load" mean here?** Review settled this: application load
  is created only through the HTTP API (display refresh, LED, MQTT cadence,
  display off), plus a comparison of the stored WiFi TX power and WiFi sleep
  mode settings. An external resistive load on the 3.3 V rail is out of scope.
- **What is the meter's resolution and accuracy?** Resolved and recorded:
  V/A/W resolution `0.00001`, capacity `0.00001 Ah`, energy `0.00001 Wh`;
  V ±(0.2 ‰ + 2 digits), A/W ±(0.5 ‰ + 2 digits). The vendor does not state a
  capacity or energy accuracy figure, so only their resolution is claimed.
  These are specifications, not a calibration certificate; repeat-run variation
  in D4 is the operative bound.
- **Does the JT-UM120 pass USB data to a downstream host?** Resolved: no. The
  meter's Micro-USB PC interface is separate from its power path, and the board
  enumerated its own USB CDC on a separate capture-host port while the meter
  measured its power draw. `C1` is therefore measurable as the console-attached
  run; `B0` needs a charge-only cable so the board's CDC is not enumerated.
- **Is the board powered only through the meter?** **Open.** The exact cable
  arrangement was not recorded, and the meter and board enumerated on separate
  host ports. Verify that the data path does not also supply VBUS; until then,
  `C1` is provisional for the baseline. This is the first check before `B0`.
- **Can the measurement host reach the device?** Resolved for the ladder. The
  host reached port 80 on 2026-11-29 and ran `L1`–`L4`, `W2` and `W3` from
  11:35 to 15:00 UTC; MQTT alone would not have been enough.
- **What is the unit's actual stored configuration?** Captured through the API
  as `measurements/baseline-*.json`: `wifi_power=8`, `wifi_sleep_mode=2`
  (`MAX_MODEM`), `led_dark_after_s=60`, display enabled at 60 s, MQTT enabled at
  15 s with prefix `sensors_test/Test`. The historical ladder skipped W1/W4
  because they matched the baseline; the follow-up matrix measures its
  baseline-value series as `P8`, `S2` and `DOFF` (display off).
- **Is the nominal 100 Hz sample stream stable for the window?** Resolved for
  the 30-minute reference windows: `C1` decoded 180,008 samples in 1800.6 s and
  `C1-repeat` decoded 180,020 samples in 1800.0 s, each at 100.0 % coverage,
  zero bad CRC and zero poll failures. The same checks apply to each 10-minute
  matrix window; the logger records sample rate, coverage and poll failures,
  and a run with gaps or low coverage is discarded.
