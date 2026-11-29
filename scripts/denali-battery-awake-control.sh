#!/usr/bin/env bash
# Attended start of a 30-minute, locked, display-off awake battery comparison.
# Launch under sudo systemd-inhibit --what=sleep --mode=block. No suspend.
set -euo pipefail
umask 077
shopt -s nullglob
[[ $# == 1 && $EUID == 0 && -t 0 && -t 1 && ${SUDO_UID:-} =~ ^[1-9][0-9]*$ && -n ${SUDO_USER:-} ]] || {
    echo 'Requires the attended Denali desktop user and a sleep inhibitor.' >&2; exit 2;
}
out=$1
runtime=/run/user/$SUDO_UID
base=/sys/class/power_supply
status=/sys/power/suspend_stats
as_user() {
    runuser -u "$SUDO_USER" -- env XDG_RUNTIME_DIR="$runtime" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" "$@"
}
manager_env=$(as_user systemctl --user show-environment)
socket=$(printf '%s\n' "$manager_env" | awk -F= '$1 == "NIRI_SOCKET" {print substr($0, 13)}')
wayland=$(printf '%s\n' "$manager_env" | awk -F= '$1 == "WAYLAND_DISPLAY" {print substr($0, 17)}')
[[ $socket == "$runtime/"* && -S $socket && $wayland == wayland-* && -S $runtime/$wayland ]]
seat() { as_user env "NIRI_SOCKET=$socket" "WAYLAND_DISPLAY=$wayland" "$@"; }
charge_ok() {
    local charge
    charge=$(<"$base/BAT1/capacity")
    [[ $(<"$base/ADP1/online") == 0 && $(<"$base/BAT1/status") == Discharging ]] &&
        (( charge >= $1 && charge <= 80 ))
}
usb_empty() {
    local dev
    for dev in /sys/bus/usb/devices/*; do
        if [[ -f $dev/idVendor && ${dev##*/} != usb* ]]; then return 1; fi
    done
}
check_external() {
    local file
    for file in /sys/class/drm/card*-DP-*/status; do
        if [[ $(<"$file") == connected ]]; then return 1; fi
    done
}
playback_streams() {
    as_user pw-dump | python3 -c '
import json, sys
nodes = [n.get("info", {}) for n in json.load(sys.stdin) if n.get("type") == "PipeWire:Interface:Node"]
streams = [p.get("node.name") or "(unnamed)" for n in nodes for p in [n.get("props", {})]
           if n.get("state") == "running" and (p.get("media.class") or "").startswith("Stream/")]
for name in sorted(streams):
    print(name)'
}
check_playback() { [[ $(playback_streams) == fullio-graph-holder ]]; }
quiet_browser() {
    if check_playback; then return 0; fi
    [[ $(playback_streams) == $'Google Chrome\nfullio-graph-holder' ]] || return 1
    local player attempt
    player=$(as_user playerctl -l)
    [[ $player =~ ^chromium\.instance[0-9]+$ ]] || return 1
    [[ $(as_user playerctl --player "$player" status) == Playing ]] || return 1
    as_user playerctl --player "$player" pause || return 1
    echo 'Paused the existing Chromium player for the control; it will remain paused.'
    # Chrome/PipeWire can retain a RUNNING node after MPRIS pause. Wait
    # for actual graph quiescence; elapsed time alone never opens the gate.
    for attempt in {1..45}; do
        if check_playback; then return 0; fi
        sleep 1
    done
    return 1
}
read_clock() { python3 -c 'import time; print(time.monotonic_ns(), time.clock_gettime_ns(time.CLOCK_BOOTTIME))'; }
charge_ok 40 && check_external || { echo 'Battery/external-display preflight failed.' >&2; exit 2; }
[[ ! -e $out ]]
echo 'Unplug the USB key after authentication. The display turns off; leave the Surface untouched for 30 minutes. No further input needed.'
deadline=$((SECONDS+120))
while ! usb_empty; do
    if (( SECONDS >= deadline )); then echo 'USB device still present; no measurement.' >&2; exit 2; fi
    sleep 1
done
quiet_browser || { echo 'Unexpected or still-running client audio; no measurement.' >&2; exit 2; }
screens=(/sys/class/drm/card*-eDP-*/dpms)
[[ ${#screens[@]} == 1 && $(<"${screens[0]}") == On ]]
success=$(<"$status/success")
fail=$(<"$status/fail")
mkdir -- "$out"
restore_panel() {
    local rc=$?
    trap - EXIT
    seat niri msg action power-on-monitors || rc=1
    exit "$rc"
}
# Keep the already daemonizing locker out of the authentication pane's
# foreground process group. Closing the viewer must never signal the locker.
seat setsid --fork --wait "/etc/profiles/per-user/$SUDO_USER/bin/screen-lock" \
    </dev/null >>"$out/locker.log" 2>&1
pgrep -u "$SUDO_UID" -x swaylock >/dev/null
trap restore_panel EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
seat niri msg action power-off-monitors
sleep 10
printf 'Awake control ends around %s. The screen will turn itself back on.\n' "$(date -d '+30 minutes' '+%H:%M %Z')"
read -r start _ < <(read_clock)
last=$start
printf 'monotonic_ns boottime_ns energy_uWh capacity_percent\n' | tee "$out/samples.txt"
while :; do
    if ! charge_ok 30 || ! check_external || ! usb_empty || [[ $(<"${screens[0]}") != Off ]] ||
        [[ $(<"$status/success") != "$success" || $(<"$status/fail") != "$fail" ]] ||
        ! pgrep -u "$SUDO_UID" -x swaylock >/dev/null; then
        echo 'Control stopped: power, peripheral, display, lock, or system-suspend state changed.' >&2
        exit 2
    fi
    read -r last boot < <(read_clock)
    printf '%s %s %s %s\n' "$last" "$boot" "$(<"$base/BAT1/energy_now")" "$(<"$base/BAT1/capacity")" >> "$out/samples.txt"
    if (( last - start >= 1800000000000 )); then break; fi
    sleep 30
done
check_playback
python3 - "$out/samples.txt" <<'PY'
from pathlib import Path
import sys
samples = Path(sys.argv[1]).read_text().splitlines()[1:]
a, b = (list(map(int, row.split())) for row in (samples[0], samples[-1]))
seconds = (b[0] - a[0]) / 1e9
extra_sleep = ((b[1] - a[1]) - (b[0] - a[0])) / 1e9
if seconds < 1800 or abs(extra_sleep) > 0.1 or b[2] >= a[2]:
    sys.exit('inconclusive: interval, awake clock, or battery delta failed the gate')
wh = (a[2] - b[2]) / 1e6
print(f'Awake control: {seconds:.1f} s, {a[2]/1e6:.3f} to {b[2]/1e6:.3f} Wh, {wh * 3600/seconds:.3f} W interval mean')
PY
