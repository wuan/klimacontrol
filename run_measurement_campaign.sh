#!/bin/bash
# Run the USB-power measurement campaign against one device.
#
# Usage:
#   ./run_measurement_campaign.sh <device-ip> [extra run_power_campaign.py args]
#
# With no extra arguments the standard energy matrix is measured.
#
# Examples:
#   ./run_measurement_campaign.sh 192.168.110.242
#   ./run_measurement_campaign.sh 192.168.110.242 --runs P8 S0 DON --force

set -euo pipefail

if [ "$#" -lt 1 ]; then
    echo "usage: $0 <device-ip> [extra args...]" >&2
    exit 2
fi

device="$1"
shift

# Accept a bare IP/hostname or an explicit URL; default to http://.
case "$device" in
    http://* | https://*) ;;
    *) device="http://${device}" ;;
esac

# Default to the standard campaign; explicit arguments override it. The wrapper
# applies the display-off matrix baseline itself and restores it afterwards.
if [ "$#" -eq 0 ]; then
    set -- --runs P8 P34 P52 P68 P80 S0 S1 S2 DOFF DON --force --matrix-baseline
fi

# Retry a rejected window once and allow the operator to replug the meter.
# Explicit arguments after the device IP override these defaults.
exec python3 -u scripts/run_power_campaign.py \
    --device "$device" \
    --retries 1 \
    --meter-wait 120 \
    "$@"
