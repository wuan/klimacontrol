# Power measurement runbook

This is the host-side procedure for the USB-input baseline and load ladder. It
runs **outside any OpenCode agent turn**: a turn may prepare documentation or
tooling, but it must not build, flash, or own the 30-minute measurement window.

Keeping the logger outside a turn avoids three failure modes seen on PR #49:

- the orchestrator's 30-minute turn limit cutting a 30-minute window short;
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
   port 80; an outbound-only MQTT path is not enough for the load ladder.
4. **The unit is stable.** Confirm association, MQTT, display refresh and no
   reset/brownout for at least five minutes before the first window.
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
tmux new-session -d -s power-c1 \
  "python3 scripts/measure_usb_power.py --seconds 1800 \
     --output run-c1.csv --summary run-c1.json --label C1"
```

`systemd-run --user --unit=power-c1 ...` is equivalent. Keep one process open
for the whole window. Do not start it from inside a turn that may be terminated
at 30 minutes.

If the measurement host cannot grant the operator `dialout` membership, the
same host-side run can use Docker without joining a group on the host:

```sh
docker run --rm --user "$(id -u):$(id -g)" \
  --group-add "$(getent group dialout | cut -d: -f3)" \
  --device /dev/jtum120:/dev/jtum120 \
  -v "$PWD:/work" -w /work python:3.12-slim \
  python3 scripts/measure_usb_power.py --seconds 1800 \
    --output run-c1.csv --summary run-c1.json --label C1
```

This is still outside an agent turn, but the container's device node is fixed
when it starts. If the meter is replugged, restart the container so it resolves
the new `hidraw` minor.

For the load ladder, `scripts/run_power_campaign.py` wraps the API change,
verification, restart/warm-up, measurement, and baseline restore:

```sh
python3 scripts/run_power_campaign.py \
  --device http://192.168.110.243 \
  --runs L1 L2 L3 L4 W2 W3
```

It defaults to 30-minute windows and a 5-minute warm-up, writes baseline
snapshots and `campaign-summary.json`, and skips a run whose setting already
matches the baseline. Use `--dry-run` to inspect the plan without changing the
device. `B0`/`C1` are accepted labels with no API patch; `B0` is refused if
`lsusb` still shows the QT Py CDC, but the power-only wiring remains manual.

Run `B0` with the board's USB CDC not enumerated: disconnect the data host or
use a charge-only cable/data-blocking adapter on the data path, while power
still comes through the meter. Run `C1` with the console data path attached. The
two arrangements must be recorded separately; `C1` includes the console and is
not the baseline.

## Load ladder

Apply one change at a time through the HTTP API and verify the stored value
before measuring. State-changing requests carry the CSRF header:

```sh
curl -sS -X POST "$DEVICE/api/display" \
  -H 'X-Requested-With: KlimaControl' -H 'Content-Type: application/json' \
  -d '{"interval":10}'
```

Warm up again after any setting that restarts the unit (`wifi_power` and
`wifi_sleep_mode` restart; LED dark mode applies live), measure exactly 30
minutes, then restore the baseline configuration and verify every endpoint.

## Recovery

If the meter detaches or freezes, stop the logger, replug the meter, and wait
for `/dev/jtum120` to point at the new `hidraw` node before restarting. A
running container cannot recover from that re-enumeration because its device
node was fixed when the container started; the host-side process can.

If the board resets or re-enumerates, re-check the API and the boot/MQTT state.
Serial access is optional for the measurement; the API and MQTT state are what
the report needs.

## Artifacts

Keep the CSV and JSON for every window, plus the baseline API snapshots and the
run log. The report is not reproducible from averages alone. Do not commit
machine-specific paths or credentials.
