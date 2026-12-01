# Power measurement runbook

This is the host-side procedure for the USB-input baseline and energy-option
matrix. It runs **outside any OpenCode agent turn**: a turn may prepare
documentation or tooling, but it must not build, flash, or own a measurement
window. The matrix uses **10-minute windows**; the earlier 2026-11-29 runs used
30-minute windows and remain in the historical report.

Keeping the logger outside a turn avoids three failure modes seen on PR #49:

- the orchestrator's turn limit cutting a window short;
- a timed-out turn being replaced while its worktree is still in use;
- Docker's fixed `/dev/jtum120` / `/dev/qtpy2` nodes going stale when USB
  re-enumerates after a flash or a meter replug.

## Prerequisites

1. **The unit is already flashed with the target release.** For this campaign
   that is `v0.2.0`, built with `adafruit_qtpy_esp32s2_idf`, with its stored
   configuration and NVS preserved. Building and flashing are prerequisites,
   not measurement steps. Record the tag, commit, binary size and unit MAC.
2. **The meter is accessible on the measurement host.** The host needs
   read/write access to `/dev/jtum120` (JT-UM120 `2e3c:5558`, HID interface).
   Use one udev group for the meter and make the rule and the operator's group
   membership agree. Do not leave two rules setting different groups: the
   meter library's `90-usb-power-meter.rules` uses `usbmeter`, while the
   orchestrator's `99-simple-orchestrator-usb.rules` uses `dialout`.

   Pick one group and apply it everywhere. For example, to keep the
   orchestrator's `dialout` convention:

   ```sh
   sudo usermod -aG dialout "$USER"          # then log out and back in
   sudo rm /etc/udev/rules.d/90-usb-power-meter.rules
   sudo udevadm control --reload-rules
   sudo udevadm trigger --subsystem-match=hidraw
   ```

   Removing the meter library's duplicate rule is enough when the orchestrator
   rule remains the authoritative `dialout` rule. If another tool needs
   `usbmeter`, align both rules to `usbmeter` instead and add `usbmeter` to the
   orchestrator's `environment.groups`.
3. **The Web API is reachable from the measurement host.** Check it directly
   with the device IP, not mDNS:
   `curl -sS http://<device-ip>/api/status`. The measurement host must reach
   port 80; an outbound-only MQTT path is not enough for the energy-option
   matrix.
4. **The unit is stable.** Confirm association, MQTT, display refresh and no
   reset/brownout through the 60-second warm-up before the first matrix window.
5. **The wiring is recorded and verified.** The meter must see the board's
   total USB-input current. If the board is also powered from the data host's
   VBUS, the meter reading is only part of the load. Record the exact cable
   arrangement (for example a data-only cable with VBUS blocked, with the board
   powered from the meter output through the 5 V pad). If this cannot be shown,
   do not present the result as the USB-input baseline.

## Run a window

Capture the configuration before changing anything:

```sh
DEVICE=http://<device-ip>
for path in status about display settings/energy mqtt measurements; do
  curl -sS "$DEVICE/api/$path" > "baseline-$(echo "$path" | tr / -).json"
done
```

After warm-up, start the logger in a process that outlives the shell and is not
inside an agent turn:

```sh
tmux new-session -d -s power-p52 \
  "python3 scripts/measure_usb_power.py --seconds 600 \
     --output run-p52.csv --summary run-p52.json --label P52"
```

`systemd-run --user --unit=power-p52 ...` is equivalent. Keep one process open
for the whole window. Do not start it from inside a turn that may be terminated
at 30 minutes.

If the measurement host cannot grant the operator `dialout` membership, the
same host-side run can use Docker without joining a group on the host:

```sh
docker run --rm --user "$(id -u):$(id -g)" \
  --group-add "$(getent group dialout | cut -d: -f3)" \
  --device /dev/jtum120:/dev/jtum120 \
  -v "$PWD:/work" -w /work python:3.12-slim \
  python3 scripts/measure_usb_power.py --seconds 600 \
    --output run-p52.csv --summary run-p52.json --label P52
```

This is still outside an agent turn, but the container's device node is fixed
when it starts. If the meter is replugged, restart the container so it resolves
the new `hidraw` minor.

For the energy-option matrix, `scripts/run_power_campaign.py` wraps the API
change, verification, restart/warm-up, measurement, and baseline restore:

```sh
python3 scripts/run_power_campaign.py \
  --device http://192.168.110.243 \
  --runs P8 P34 P52 P68 P80 S0 S1 S2 DOFF DON --force --matrix-baseline
```

It defaults to **10-minute windows** and a **60-second warm-up**, writes baseline
snapshots and `campaign-summary.json`, and skips a run whose setting already
matches the baseline. `--matrix-baseline` turns the display off before the
snapshot and restores the pre-campaign display state at the end, so you do not
have to set the display by hand; the stored WiFi values stay the recorded
baseline. `--force` then measures the baseline-value series (`P8`, `S2`, `DOFF`)
without posting or restarting, so every exposed WiFi TX-power value, sleep mode
and display state has its own artifact; `DON` is the display-on comparison. Use
`--dry-run` to inspect the plan without changing the device. The earlier
`L1`–`L4`/`W2`/`W3` labels remain accepted for reproducing the 2026-11-29 ladder.
`B0`/`C1` are accepted labels with no API patch; `B0` is refused if `lsusb` still
shows the QT Py CDC, but the power-only wiring remains manual.

Run `B0` with the board's USB CDC not enumerated: disconnect the data host or
use a charge-only cable/data-blocking adapter on the data path, while power
still comes through the meter. Run `C1` with the console data path attached. The
two arrangements must be recorded separately; `C1` includes the console and is
not the baseline.

## Energy-option matrix

The follow-up campaign sweeps every exposed WiFi energy setting and the display
state. Apply one change at a time through the HTTP API and verify the stored
value before measuring. Run a **10-minute window** after the 60-second warm-up,
then restore the baseline configuration and verify every endpoint.

| Series | Values | Run labels |
|---|---|---|
| WiFi TX power | `8`, `34`, `52`, `68`, `80` raw `wifi_power_t` (2, 8.5, 13, 17, 20 dBm) | `P8`, `P34`, `P52`, `P68`, `P80` |
| WiFi sleep mode | `0` (`NONE`), `1` (`MIN_MODEM`), `2` (`MAX_MODEM`) | `S0`, `S1`, `S2` |
| Display | off (baseline), on | `DOFF`, `DON` |

`--matrix-baseline` turns the display off before the campaign for the matrix
baseline (`DOFF`) and restores the stored display state afterwards. TX power
(`8`, `P8`) and sleep mode (`MAX_MODEM`, `S2`) come from the unit's stored
baseline and are recorded, not forced. With `--force`, `P8`, `S2` and `DOFF` are
measured as explicit baseline series without an API POST or restart; they double
as repeatability checks across the campaign. `DON` is the display-on comparison;
every other label changes exactly one setting and restores it afterwards.

State-changing requests carry the CSRF header:

```sh
curl -sS -X POST "$DEVICE/api/settings/energy" \
  -H 'X-Requested-With: KlimaControl' -H 'Content-Type: application/json' \
  -d '{"wifi_power":52}'

curl -sS -X POST "$DEVICE/api/display" \
  -H 'X-Requested-With: KlimaControl' -H 'Content-Type: application/json' \
  -d '{"enabled":false}'
```

`wifi_power` and `wifi_sleep_mode` restart the unit, so warm up again after
those runs. The display setting applies live.

## Recovery

If the meter detaches or freezes, stop the logger, replug the meter, and wait
for `/dev/jtum120` to point at the new `hidraw` node before restarting. A
running container cannot recover from that re-enumeration because its device
node was fixed when the container started; the host-side process can.

`run_power_campaign.py` repeats a rejected window once (`--retries 1`). If the
meter node is still missing, it records the run as failed in
`campaign-summary.json`, restores the baseline, and stops rather than applying
the remaining settings. `run_measurement_campaign.sh` waits up to 120 s for a
replugged meter (`--meter-wait 120`); pass `--meter-wait 0` to fail immediately.

If the board resets or re-enumerates, re-check the API and the boot/MQTT state.
Serial access is optional for the measurement; the API and MQTT state are what
the report needs.

## Artifacts

Keep the CSV and JSON for every window, plus the baseline API snapshots and the
run log. The report is not reproducible from averages alone. Do not commit
machine-specific paths or credentials.
