#!/usr/bin/env bash
# Passive, device-scoped ACWake display trace. Never requests a sleep or modsets.
set -euo pipefail
umask 077
[[ ( $# == 1 || ( $# == 2 && $2 == --panel-rail ) ) && ( $1 == --check || $1 == --observe || $1 == --awake-panel ) ]] || {
    echo "usage: sudo $0 {--check|--observe|--awake-panel} [--panel-rail]" >&2; exit 2;
}
mode=$1
panel_rail=${2:-}
if [[ $mode == --awake-panel ]]; then panel_rail=--panel-rail; fi
[[ $EUID == 0 && $(uname -rm) == '7.4.0-rc4-Surface-ACWake aarch64' ]]
[[ $(</sys/module/qcom_glink_smem/parameters/denali_deep_ac_wake_compare) == Y ]]
[[ $(</sys/power/mem_sleep) == 's2idle [deep]' && $(</sys/power/pm_test) == *'[none]'* ]]
grep -qx connected /sys/class/drm/card*-DP-2/status
if [[ $mode == --observe ]]; then
    [[ $(</sys/class/power_supply/ADP1/online) == 0 && $(</sys/class/power_supply/qcom-battmgr-ac/online) == 0 ]]
fi
root=/sys/kernel/tracing
icc=/sys/kernel/debug/interconnect/interconnect_summary
[[ -r $icc ]]
base=/sys/bus/platform/devices
for dev in ae98000.displayport-controller aea0000.displayport-controller ae01000.display-controller ae00000.display-subsystem fda000.phy; do
    [[ -d $base/$dev ]]
done
# The PHY suffix is assigned dynamically on each boot. Follow the live link
# rather than assuming the instance used in the earlier DP-2 capture.
shopt -s nullglob
phy_links=("$base/ae98000.displayport-controller"/supplier:phy:phy-fda000.phy.*)
[[ ${#phy_links[@]} == 1 && -e ${phy_links[0]} ]] || { echo 'Expected one live DP-2 combo PHY supplier' >&2; exit 2; }
phy_name=${phy_links[0]##*:}

out=$(mktemp -d /var/log/denali-dp-pm.XXXXXXXX)
i=$root/instances/denali_dp_pm_$$
mkdir "$i"
snapshot() {
    date -Ins
    for p in /proc/sys/kernel/random/boot_id /sys/power/suspend_stats/{success,fail} \
        /sys/class/power_supply/{ADP1/online,qcom-battmgr-ac/online} \
        /sys/class/drm/card*-{DP-2,eDP-1}/{status,enabled} \
        "$base"/{ae98000.displayport-controller,aea0000.displayport-controller,ae01000.display-controller,ae00000.display-subsystem,fda000.phy}/power/{runtime_status,runtime_usage}; do
        if [[ -r $p ]]; then grep -H . "$p" || :; fi
    done
}
cleanup() {
    local rc=$?
    trap - EXIT TERM INT
    echo 0 > "$i/tracing_on" || rc=1
    cp "$i/trace" "$out/trace" || rc=1
    grep -H -E 'overrun:|dropped events:' "$i"/per_cpu/cpu*/stats > "$out/losses" || rc=1
    cp "$icc" "$out/icc-after" || rc=1
    snapshot > "$out/after" || rc=1
    rmdir "$i" || rc=1
    printf 'Saved: %s (rc=%s)\n' "$out" "$rc"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 0' TERM INT

event() {
    local e=$i/events/$1
    [[ -r $e/format ]]
    if [[ $# == 2 ]]; then
        printf '%s\n' "$2" > "$e/filter"
        cp "$e/filter" "$out/${1//\//-}.filter"
    fi
    echo 1 > "$e/enable"
}
expr_for() {
    local field=$1 name sep=''
    shift
    for name in "$@"; do
        printf '%s%s == "%s"' "$sep" "$field" "$name"
        sep=' || '
    done
}
all=(ae98000.displayport-controller aea0000.displayport-controller ae01000.display-controller ae00000.display-subsystem fda000.phy "$phy_name")
owners=(ae98000.displayport-controller aea0000.displayport-controller ae01000.display-controller ae00000.display-subsystem)
if [[ $panel_rail ]]; then
    panel=aux-aea0000.displayport-controller
    [[ $(basename "$(readlink -e "/sys/bus/dp-aux/devices/$panel/driver")") == samsung_atana33xc20 ]]
    [[ $(grep -lx VREG_EDP_3P3 /sys/class/regulator/regulator.*/name | wc -l) == 1 ]]
    all+=("$panel")
fi
echo 0 > "$i/tracing_on"
echo global > "$i/trace_clock"
echo 128 > "$i/buffer_size_kb"
event power/suspend_resume
for e in start end; do event "power/device_pm_callback_$e" "$(expr_for device "${all[@]}")"; done
for e in rpm_suspend rpm_resume rpm_status rpm_usage rpm_return_int; do event "rpm/$e" "$(expr_for name "${all[@]}")"; done
for e in icc_set_bw icc_set_bw_end; do event "interconnect/$e" "$(expr_for dev "${owners[@]}")"; done
if [[ $panel_rail ]]; then
    # This is completion in Linux's regulator framework, not voltage telemetry.
    for e in enable disable enable_complete disable_complete; do
        event "regulator/regulator_$e" 'name == "VREG_EDP_3P3"'
    done
fi
cp "$icc" "$out/icc-before"
snapshot > "$out/before"
echo 1 > "$i/tracing_on"
echo denali_dp_pm_armed > "$i/trace_marker"
grep -q denali_dp_pm_armed "$i/trace"
printf 'Ready: %s (%s)\n' "$out" "$mode"
if [[ $mode == --observe ]]; then
    # Userspace-only deadline; no RTC or alarm timer. Stop after one attended cycle.
    sleep 1500 &
    wait "$!"
elif [[ $mode == --awake-panel ]]; then
    sleep 45 &
    wait "$!"
fi
