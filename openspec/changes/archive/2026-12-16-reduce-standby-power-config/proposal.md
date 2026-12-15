# Proposal

## Why

Deployed units already run Wi-Fi `MAX_MODEM`, but the ESP-IDF build leaves the
remaining power-management and Wi-Fi sleep options off. On a 5 V-fed board the
regulator and the 3.3 V load turn every avoidable milliamp into enclosure heat,
and the receiver stays fully awake during outages — the state in which the
device can do nothing useful. These are build-configuration defaults, not new
behavior, so the change is a small, reversible step that can be measured
against `cpu_temp` and disconnect counts.

## What Changes

- Enable `CONFIG_ESP_WIFI_SLP_IRAM_OPT` so flash can power down during modem
  sleep, complementing the `MAX_MODEM` mode every deployed unit stores.
- Enable `CONFIG_ESP_WIFI_STA_DISCONNECTED_PM_ENABLE` so the station does not
  hold the receiver awake while disconnected.
- Enable `CONFIG_ESP_WIFI_SLP_BEACON_LOST_OPT` so a lost AP does not keep the
  station awake hunting for beacons.
- Disable `CONFIG_PM_PROFILING` in the shipped IDF build; the Phase 4 lock/mode
  counters are now recorded, and the bookkeeping sits on every acquire/release.
- Remove the inert `CONFIG_FREERTOS_USE_TICKLESS_IDLE=y` from the production
  sdkconfig: `main.cpp` pins `light_sleep_enable=false`, so the preset cannot
  take effect and must not read as "light sleep enabled".
- Record the options, expected effect, and verification caveats in
  `POWER_OPTIMIZATION.md`.

Deliberately out of scope: `CONFIG_FREERTOS_HZ` reduction, the fresh-device
`wifi_sleep_mode` default, sensor cadence, MQTT republish cadence, and the
3.3 V supply feed. Each needs its own timing review, spec delta, or wiring
change.

## Capabilities

### New Capabilities

None. This change alters build-time defaults only; no capability gains,
loses, or changes a requirement.

### Modified Capabilities

None. Reconnect interception, AP fallback, and supervision timing keep their
specified behavior; only the power state between events changes. The change
declares `skip_specs: true` accordingly.

## Impact

- `sdkconfig.defaults`, `sdkconfig.adafruit_qtpy_esp32s2_idf`,
  `sdkconfig.adafruit_qtpy_esp32s2_idf_production`
- `POWER_OPTIMIZATION.md`
- Static IRAM usage rises slightly from the sleep IRAM option; the app
  partition and heap budgets are unchanged in kind.
- The 15-minute diagnostics no longer print the PM lock/mode counter block.
- Wi-Fi supervision behavior is unchanged in contract, but reconnect and
  disconnect-detection latency must be re-observed on hardware before the
  options are kept.
