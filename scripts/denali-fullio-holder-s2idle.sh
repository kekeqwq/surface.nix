#!/usr/bin/env bash
# One attended, temporary FullIO holder-off A/B. No direct DSP commands.
set -euo pipefail
umask 077
[[ $# -ge 1 && $# -le 2 && $EUID == 0 && -t 0 && -t 1 && ${SUDO_UID:-} =~ ^[0-9]+$ && ${SUDO_UID:-0} != 0 ]] || {
    echo 'From the attended desktop session: sudo bash denali-fullio-holder-s2idle.sh NEW_OUTPUT_DIRECTORY [--adsp-glink|--rpmh-votes|--psci-system|--deep|--battery-psci-system|--battery-psci-result|--battery-gpu-stop]' >&2
    exit 2
}
output=$1
mode=s2idle
power=1
trace_args=()
case ${2:---adsp-glink} in
    --deep) mode=deep ;;
    --adsp-glink|--rpmh-votes|--psci-system) trace_args+=("${2:---adsp-glink}") ;;
    --battery-psci-system) power=0; trace_args+=(--psci-system) ;;
    --battery-psci-result) power=0; trace_args+=(--psci-result) ;;
    --battery-gpu-stop) power=0; trace_args+=(--gpu-stop) ;;
    *) echo 'Unknown holder-off diagnostic profile.' >&2; exit 2 ;;
esac
# Refuse missing diagnostics before changing the audio graph.
if [[ ${trace_args[0]:-} == --rpmh-votes ]]; then
    for f in /sys/kernel/debug/{cmd-db,interconnect/interconnect_summary} \
        /sys/kernel/tracing/events/rpmh/rpmh_send_msg/format; do
        [[ -r $f ]] || { printf 'Missing RPMh evidence source: %s\n' "$f" >&2; exit 2; }
    done
fi
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
user=${SUDO_USER:?}
uid=$SUDO_UID
runtime=/run/user/$uid
holder=fullio-graph-holder.service
keeper=fullio-endpoint-keeper.service
pcm=/proc/asound/card0/pcm0p/sub0/status
as_user() {
    runuser -u "$user" -- env XDG_RUNTIME_DIR="$runtime" \
        DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" "$@"
}
streams() {
    as_user pw-dump | python3 -c '
import json, sys
expected = sys.argv[1:]
actual = [p.get("node.name", "(unnamed)") for n in json.load(sys.stdin)
          if n.get("type") == "PipeWire:Interface:Node"
          for i in [n.get("info", {})] for p in [i.get("props", {})]
          if i.get("state") == "running" and (p.get("media.class") or "").startswith("Stream/")]
if sorted(actual) != sorted(expected):
    sys.exit(f"Unexpected running streams: {actual!r}; expected {expected!r}")
' "$@"
}
check_power() {
    [[ $(</sys/class/power_supply/ADP1/online) == "$power" ]] &&
      { [[ $power == 1 ]] || [[ $(</sys/class/power_supply/BAT1/status) == Discharging ]]; }
}
[[ $(</sys/power/mem_sleep) == 's2idle [deep]' ]]
check_power || { echo 'Unexpected power source; no suspend requested.' >&2; exit 2; }
! grep -qx connected /sys/class/drm/card*-DP-*/status
[[ ! -e $output && -r $pcm && $(<"$pcm") == 'state: RUNNING'* ]]
as_user systemctl --user is-active --quiet "$holder"
as_user systemctl --user is-active --quiet "$keeper"
streams fullio-graph-holder
stopped=0
mode_changed=0
restore() {
    local rc=$?
    trap - EXIT
    if (( mode_changed )) && [[ $(</sys/power/mem_sleep) == '[s2idle] deep' ]]; then
        printf 'deep\n' >/sys/power/mem_sleep || rc=1
    fi
    if (( stopped )); then
        if as_user systemctl --user is-active --quiet "$keeper"; then
            as_user systemctl --user start "$holder" || rc=1
        else
            echo 'Keeper inactive; not restarting holder automatically.' >&2
            rc=1
        fi
    fi
    exit "$rc"
}
trap restore EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
stopped=1
as_user systemctl --user stop "$holder"
for ((i=0; i<15; i++)); do
    [[ $(<"$pcm") == closed ]] && break
    sleep 1
done
[[ $(<"$pcm") == closed ]] || { echo 'PCM did not close; no suspend requested.' >&2; exit 2; }
streams
as_user systemctl --user is-active --quiet "$keeper"
check_power || { echo 'Power source changed; no suspend requested.' >&2; exit 2; }
if [[ $mode == s2idle ]]; then
    printf 's2idle\n' >/sys/power/mem_sleep
    mode_changed=1
fi
printf 'FullIO playback PCM closed. Requesting one %s cycle with the holder stopped.\n' "$mode"
bash "$repo/denali-suspend-trace.sh" "$mode" "$output" --request-after-auth "${trace_args[@]}"
