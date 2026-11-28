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
(FNIRSI FNB58-compatible, USB ID `2e3c:5558`, serial `077B70348830`). It is a
USB pass-through meter with integrated charge/energy logging; its model, serial,
resolution and stated accuracy are recorded in the report's provenance table
rather than assumed.

## Goals / Non-Goals

**Goals:**

- Produce one reproducible 30-minute average for a labelled build and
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

### D1: Baseline build and unit

Use the **current release build**: tag `v0.2.0`, built with
`pio run -e adafruit_qtpy_esp32s2_idf`, flashed to one known unit. Record the
tag, commit SHA, binary size and the `/api/status` version string. The IDF
build is chosen because it is the release path and because its power management
is the state future changes will be compared against.

Use the Phase 4 test unit (MAC `48:27:e2:46:c4:e4`, device ID `46C4E4`) unless
it is unavailable, in which case record the substitute unit's MAC and device
ID. The unit must have the display attached and at least one I2C sensor so the
baseline and console runs use a stable hardware set; the sensor set is recorded
once at the start and is not changed during the load ladder, because load is
created only through the HTTP API.

Alternative considered: the Arduino build. Rejected as the primary baseline
because it cannot enable DFS and is no longer the release path; it would
measure a build the project does not ship.

### D2: Measure at the USB input, with and without the console

The JT-UM120 sits between a 5 V USB supply and the board. The primary baseline
is measured with **no USB data host**: a charger through the meter, so the USB
CDC peripheral is not enumerated and the reading represents a deployed device.
A separate control run uses a host-attached USB cable through the meter to
quantify the console's contribution. The JT-UM120 is a pass-through meter, but
its data-path behaviour with the host must be verified during the session; if
the meter does not pass USB data, place the meter upstream of a powered hub and
record that arrangement so the console run is reproducible.

Alternatives considered:

- **Host-attached for every run** — easier logging, but folds USB CDC and host
  charging behaviour into the baseline and makes it unrepresentative.
- **Measure the 3.3 V rail with a shunt** — more direct, but requires opening
  the hardware and is not the instrument the issue specifies.
- **Measure at the wall socket** — includes charger losses; the USB meter is the
  intended boundary.

The report SHALL state that the figures are USB-input power and include the
board's regulator losses, not 3.3 V rail power.

### D3: Integrated energy over a 30-minute window

For each scenario: boot, associate, confirm MQTT and display operation, then
discard a warm-up period (at least 5 minutes; 10 minutes preferred) and start
the 30-minute window. Record the meter's start and end integrated charge
(mAh) and energy (Wh) where available, plus instantaneous current at the
start/end if the meter displays it. Average current is integrated charge
divided by 0.5 h; average power is integrated energy divided by 0.5 h. If the
meter reports charge but not energy, derive average power from the recorded
average voltage and current and state that assumption. If the meter only
exposes instantaneous readings, sample at a fixed interval (at most 30 s) and
report the arithmetic mean, stating the sampling method.

A 30-minute window at a 60 s display interval contains at least 30 refreshes,
and at the default 15 s MQTT interval at least 120 publish cycles, so it spans
the bursty parts of normal operation rather than a quiet moment.

Alternative considered: a short 5-minute run. Rejected because display refresh
and WiFi TX are bursty; a short window would be dominated by where it started.

### D4: One load change at a time, with a reset between runs

Start from a documented **current-deployment baseline** and change one
variable per run. Each load run is 30 minutes after the same warm-up, on the
same unit, supply, cable and meter. Reset the configuration to baseline between
runs and verify the reset through the API before starting the meter.

Baseline configuration, recorded from the device rather than assumed:

| Setting | Baseline value |
|---|---|
| Firmware | `v0.2.0`, IDF build |
| Meter | Joy-IT JT-UM120 (FNIRSI FNB58-compatible), serial `077B70348830`, firmware/resolution/accuracy recorded |
| Display | enabled, interval as stored (record it; expected 60 s), current rotation/fields |
| WiFi TX power | as stored on the unit (record it; expected `52`, 13 dBm) |
| WiFi sleep mode | as stored on the unit (record it; expected `0`, `WIFI_PS_NONE`) |
| LED dark mode | as stored on the unit (record it) |
| MQTT | enabled, interval as stored (record it; expected 15 s), publishing |
| Sensors | whatever is attached (record the set; do not change it during the ladder) |
| Console | not attached for the primary run |

Load ladder, each compared with the baseline. Application load is created only
through the HTTP API; no external resistive load or extra sensor is added:

| Run | Change from baseline | What it isolates |
|---|---|---|
| B0 | none | Current deployment |
| B0-repeat | none | Run-to-run variation |
| C1 | USB CDC host attached | Console/USB peripheral cost |
| L1 | display interval 10 s | Refresh cadence |
| L2 | `led_dark_after_s=0` | Status LED held active |
| L3 | MQTT interval set to 5 s | Radio publish cadence |
| L4 | display disabled | Display's share, as a negative control |
| W1 | `wifi_power=8` (2 dBm) | Lowest TX power against the stored setting |
| W2 | `wifi_power=80` (20 dBm) | Highest TX power against the stored setting |
| W3 | `wifi_sleep_mode=1` (`MIN_MODEM`) | Modem sleep against the stored setting |
| W4 | `wifi_sleep_mode=2` (`MAX_MODEM`) | Maximum modem sleep against the stored setting |

L3 uses a 5 s MQTT interval, which is faster than the 15 s default and is
accepted by the route. W1–W4 use values accepted by `POST /api/settings/energy`
(`wifi_power` ∈ {8, 34, 52, 68, 80}; `wifi_sleep_mode` ∈ {0, 1, 2}) and restart
the device, so the warm-up restarts with them. If the baseline already stores
one of the W values, that run is skipped and the report says so. Each W run is
compared with B0, not with the previous W run.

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
with this instrument**, not as zero and not as a saving. Where the meter
provides both instantaneous and integrated readings, the integrated value is
authoritative for the 30-minute average; instantaneous figures are context
only.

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
4. Results — baseline, console control, repeatability, API load ladder including
   the WiFi TX power and sleep-mode comparisons, with deltas and resolution
   caveats.
5. Reproduction — exact API calls and sequence.
6. Limitations — USB-input boundary, single unit, WiFi environment, no battery
   or sleep-current claim.

`POWER_OPTIMIZATION.md` gains a dated link at the top and in the
"Testing & Verification" section, and its remaining mA figures stay labelled
as estimates where they are still estimates. `docs/BUILD_PARITY_BASELINE.md`
gains a dated cross-reference in §1.5/§Phase 4 stating that the measured
baseline now exists, without changing the 2026-11-17 observations.

Alternative considered: put the results in `POWER_OPTIMIZATION.md` directly.
Rejected because that guide is advice and history; a baseline report with raw
runs and provenance needs its own stable document.

## Risks / Trade-offs

- **Meter resolution is too coarse for small load deltas** → use integrated
  charge/energy over 30 minutes, and report sub-resolution deltas as not
  distinguishable; do not claim a saving.
- **USB CDC changes the reading** → primary run has no data host; a separate
  console-attached control run quantifies it.
- **WiFi environment drift** → record RSSI/channel/IP and keep the unit and AP
  in the same place; repeat the baseline and treat a difference larger than the
  repeat-run variation as a warning about comparability.
- **Display refresh is bursty** → 30-minute window and recorded interval;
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
| 0 | Verify build/unit, meter, baseline configuration | Reproducible provenance recorded |
| 1 | Measure baseline and console control | 30-minute windows complete; repeat run within meter resolution |
| 2 | Measure load ladder one change at a time | Each run resets to baseline; deltas recorded |
| 3 | Write `docs/POWER_BASELINE.md` and update links | Every figure dated, attributed and labelled measured/estimate |
| 4 | Validate OpenSpec and review docs | `openspec validate --all --strict` green |

Rollback is simply discarding the measurement branch/document; no device state
is migrated. The unit's configuration is restored to its pre-measurement
values at the end and recorded.

## Open Questions

- **What does "adding load" mean here?** Review settled this: application load
  is created only through the HTTP API (display refresh, LED, MQTT cadence,
  display off), plus a comparison of the stored WiFi TX power and WiFi sleep
  mode settings. An external resistive load on the 3.3 V rail is out of scope.
- **What is the meter's resolution and accuracy?** The model and serial are
  known (Joy-IT JT-UM120, FNIRSI FNB58-compatible, serial `077B70348830`); the
  resolution and accuracy are recorded during the measurement session. If it
  cannot integrate over 30 minutes, the sampling fallback in D3 applies.
