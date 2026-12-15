# Tasks

## 1. Source configuration

- [x] 1.1 Add `CONFIG_ESP_WIFI_SLP_IRAM_OPT=y`, `CONFIG_ESP_WIFI_STA_DISCONNECTED_PM_ENABLE=y` and `CONFIG_ESP_WIFI_SLP_BEACON_LOST_OPT=y` to `sdkconfig.defaults`, with a comment stating they complement the fleet's `MAX_MODEM` setting; verify the file contains each symbol once and no `is not set` duplicate remains.
- [x] 1.2 Set `CONFIG_PM_PROFILING` off in `sdkconfig.defaults` with a comment naming how to re-enable it for a measurement; verify no other line still enables it.
- [x] 1.3 Update `sdkconfig.adafruit_qtpy_esp32s2_idf_production`: remove `CONFIG_FREERTOS_USE_TICKLESS_IDLE=y`, add the three Wi-Fi options, and keep the light-sleep comment accurate; verify `grep -n "TICKLESS\|SLP_IRAM\|DISCONNECTED_PM\|BEACON_LOST\|PM_PROFILING"` reports the intended state in both sdkconfig files.

## 2. Build and size verification

- [x] 2.1 Build `adafruit_qtpy_esp32s2_idf` and verify it succeeds and the regenerated `sdkconfig.adafruit_qtpy_esp32s2_idf` carries the three options and profiling off.
- [x] 2.2 Build `adafruit_qtpy_esp32s2` and run `pio test -e native`; verify both succeed with no new failures.
- [x] 2.3 Compare the IDF build's image size and static IRAM/DRAM segments against the pre-change baseline; verify the image stays under the 1856 KB partition cap and record the IRAM delta from `CONFIG_ESP_WIFI_SLP_IRAM_OPT`.

## 3. Hardware verification

- [x] 3.1 Flash one unit and verify the boot log reports `Sleep=2` after association, with MQTT and HTTP both responsive.
- [x] 3.2 Power-cycle the AP and verify the disconnect is logged, `LinkMonitor` reconnects on its existing cadence, and no `BROWNOUT` reset appears in the following boot log.
- [x] 3.3 Disconnect WiFi deliberately and verify the AP-fallback path and reconnect timing behave as before the change, with `Reset reason` unchanged.
- [x] 3.4 Record `cpu_temp` at each 15-minute diagnostics interval across a fixed workload and confirm the PM lock/mode counter block is absent (profiling off); compare the readings against the pre-change window and record the observed delta.

## 4. Documentation

- [x] 4.1 Update `POWER_OPTIMIZATION.md` with the enabled options, why they complement `MAX_MODEM`, the 1-3 mA planning estimate, how to re-enable PM profiling, and the verification results; verify the guide does not present the estimate as a measurement.
- [x] 4.2 Run `openspec validate reduce-standby-power-config --strict` and verify the change is valid; note that `openspec validate --all --strict` still reports pre-existing long-requirement warnings in unrelated specs.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied and the hardware verification results are recorded.
