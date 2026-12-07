#!/usr/bin/env bash
# One awake snapshot using the *in-tree* ChargerPD log reader. Not a boot
# service or sleep hook. Do not leave this manually-loaded poller attached.
set -eu -o pipefail
umask 077
export PATH=/run/current-system/sw/bin
mod=pmic_pdcharger_ulog
event=$mod:${mod}_msg
fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ $# == 1 && $1 == --awake && $EUID == 0 ]] || fail 'Usage (attended root): denali-pd-log-snapshot.sh --awake > PRIVATE_EVENTS'
[[ ! -t 1 ]] || fail 'Redirect stdout to a private file for the firmware log'
tr '\0' '\n' < /sys/firmware/devicetree/base/compatible | grep -Fxq 'microsoft,denali-oled' || fail 'Not Denali OLED'
[[ $(uname -r) == 7.4.0-rc4-Surface ]] || fail 'Unqualified running kernel'
exec 9>/run/denali-pd-log-snapshot.lock
flock -n 9 || fail 'A collection is already active'
shopt -s nullglob
ports=(/sys/bus/rpmsg/devices/*PMIC_LOGS_ADSP_APPS*)
[[ ${#ports[@]} == 1 && $(<"${ports[0]}/name") == PMIC_LOGS_ADSP_APPS ]] || fail 'Missing or ambiguous log endpoint'
[[ ! -e /sys/module/$mod && ! -L ${ports[0]}/driver ]] || fail 'Existing driver or endpoint owner: leaving it alone'
[[ $(readlink -e /run/booted-system/kernel-modules) == "$(readlink -e /run/current-system/kernel-modules)" ]] || fail 'Module tree changed since boot'
ko=$(readlink -e "$(modinfo -n "$mod")")
expected=/run/booted-system/kernel-modules/lib/modules/$(uname -r)/kernel/drivers/soc/qcom/$mod.ko.zst
[[ -f $expected && $ko == "$(readlink -e "$expected")" ]] || fail 'Not the booted system module'
[[ $(< /sys/class/power_supply/ADP1/online) == 1 ]] || fail 'Expected external power'
trace=/sys/kernel/tracing
out=$(mktemp -d /var/log/denali-pd-log.XXXXXXXX)
inst=$trace/instances/denali_pd_log_$$
stats=/sys/power/suspend_stats
before=$(<"$stats/success"):$(<"$stats/fail")
{ date -Is; head -1 /proc/sys/kernel/random/boot_id; uname -r; modinfo -n "$mod"; echo "$before"; } > "$out/baseline"
owned=0
mkdir "$inst"
cleanup() {
    local rc=$?
    trap - EXIT HUP INT TERM
    set +e
    echo 0 > "$inst/tracing_on" || rc=1
    cp "$inst/trace" "$out/events" || rc=1
    grep -H -E 'overrun:|dropped events:' "$inst"/per_cpu/cpu*/stats > "$out/losses" || rc=1
    # Drops this instance's event refs before unloading exactly one module.
    rmdir "$inst" || rc=1
    if (( owned )); then rmmod "$mod" || rc=1; fi
    [[ ! -e /sys/module/$mod && ! -L ${ports[0]}/driver ]] || { echo 'WARNING: module/endpoint not released' >&2; rc=1; }
    [[ $(<"$stats/success"):$(<"$stats/fail") == "$before" ]] || { echo 'Sleep counters changed' >&2; rc=1; }
    local lines
    lines=$(grep -c " ${mod}_msg:" "$out/events")
    printf 'Private archive: %s; firmware log lines: %s\n' "$out" "$lines" >&2
    if [[ -f $out/events ]]; then awk '1' "$out/events" || rc=1; fi
    (( lines > 0 )) || rc=1
    awk -F: '$NF+0 != 0 {exit 1}' "$out/losses" || rc=1
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
echo 0 > "$inst/tracing_on"
echo 256 > "$inst/buffer_size_kb"
# Register the event before probe sends its first GET_CHG_ULOG_REQ.
printf '%s:mod:%s\n' "$event" "$mod" > "$inst/set_event"
echo 1 > "$inst/tracing_on"
modprobe --first-time "$mod"
owned=1
[[ $(basename "$(readlink -e "${ports[0]}/driver")") == qcom_pmic_pdcharger_ulog_rpmsg ]] || fail 'Did not bind the log endpoint'
sleep 4
