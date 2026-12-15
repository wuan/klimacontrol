# Design

## Context

See `proposal.md` for motivation. The relevant current state:

- `sdkconfig.defaults` owns the IDF build's configuration; `CONFIG_PM_ENABLE=y`
  and `CONFIG_PM_PROFILING=y` are set, while `CONFIG_FREERTOS_USE_TICKLESS_IDLE`
  is deliberately absent because automatic light sleep panics in IDF 4.4.7.
- `main.cpp` configures DFS at 80/40 MHz with `light_sleep_enable=false`.
- Deployed units store `wifi_sleep_mode = 2` (`MAX_MODEM`); the compiled default
  for a fresh device is still `0` and is out of scope here.
- `Network::logDiagnostics()` prints the PM lock/mode counters only when
  `CONFIG_PM_PROFILING` is defined.
- `sdkconfig.adafruit_qtpy_esp32s2_idf_production` is a checked-in preset with
  no PlatformIO environment. It currently sets `CONFIG_FREERTOS_USE_TICKLESS_IDLE=y`,
  which cannot take effect because `main.cpp` pins light sleep off.

## Goals / Non-Goals

**Goals:**

- Turn on the three IDF Wi-Fi/PM options that complement `MAX_MODEM`.
- Remove profiling overhead from the shipped build while keeping the option
  easy to re-enable for a future measurement.
- Make the production preset honest about light sleep.
- Record the expected size of the effect so the guide does not overclaim.

**Non-Goals:**

- Changing `CONFIG_FREERTOS_HZ`, the fresh-device `wifi_sleep_mode` default,
  sensor or MQTT cadence, or the 5 V supply feed.
- Re-enabling light sleep or touching the IDF version.
- Adding a current meter or a new diagnostics endpoint.

## Decisions

**Put the options in `sdkconfig.defaults`, then regenerate the checked-in
generated configs.** The defaults file is the source of truth for the IDF
environment; hand-editing only the generated `sdkconfig.adafruit_qtpy_esp32s2_idf`
would be overwritten on the next build. The production preset is updated by hand
because nothing generates it.

**Enable `CONFIG_ESP_WIFI_SLP_IRAM_OPT` rather than the broader
`CONFIG_ESP32_WIFI_IRAM_OPT` / `RX_IRAM_OPT`.** The sleep-IRAM option targets
exactly the modem-sleep path and keeps the IRAM cost smaller; the broader
options were deliberately disabled during the memory-parity work and would
consume internal SRAM the OTA and network paths need.

**Keep `STA_DISCONNECTED_PM_ENABLE` and `SLP_BEACON_LOST_OPT` in scope, gated by
hardware verification.** They only affect the outage state, which is both the
hottest state and the least useful one. The alternative — leaving them off until
the 3.3 V supply work — would keep an avoidable load in every installation.

**Disable `CONFIG_PM_PROFILING` in the shipped build, not delete the code.**
The counter block is guarded by the macro, so the diagnostics simply omit it.
Re-enabling is one line when a future experiment needs the counters. Keeping it
on costs bookkeeping on every lock acquire/release for evidence that is already
recorded in `docs/BUILD_PARITY_BASELINE.md`.

**Correct the production preset instead of deleting it.** Removing the
`CONFIG_FREERTOS_USE_TICKLESS_IDLE=y` line and keeping the comment about the
reverted light-sleep experiment prevents a reader from trusting an inert switch.

## Risks / Trade-offs

- **[IRAM growth from the sleep option]** -> Check the IDF build's static
  IRAM/DRAM segments and boot heap log after the change; reject the option if
  headroom becomes tight.
- **[Reconnect and disconnect-detection latency changes]** -> Power-cycle the AP
  and disconnect WiFi deliberately; confirm `LinkMonitor` still detects the drop
  and the 30 s active-reconnect path still fires.
- **[Profiling loses field evidence]** -> The Phase 4 counters are already
  recorded in the baseline document; note in the guide how to re-enable them.
- **[Effect is small and unmeasured]** -> State a 1-3 mA planning estimate in
  the guide and verify with `cpu_temp` over fixed 15-minute windows rather than
  quoting a measured result.

## Migration Plan

Ship as an ordinary firmware release. No NVS keys, API shapes, or route
handlers change. Rollback is reverting the configuration commit and reflashing;
the device's stored energy configuration is untouched. Verify one unit on the
bench (association, MQTT, HTTP, brownout check) before rolling out.

## Open Questions

None that would change the approach or task breakdown. The exact milliwatt
effect is deferred to the verification tasks.
