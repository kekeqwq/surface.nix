#!/usr/bin/env bash
# Attended normal BlueZ power cycle, with Wi-Fi, AC and sleep state unchanged.
set -euo pipefail
umask 077
[[ $EUID == 0 && -t 0 && $(uname -rm) == '7.4.0-rc4-Surface-ACWake aarch64' ]]
export LC_ALL=C
ctl() { timeout 8 bluetoothctl "$@"; }
powered() { ctl show | awk '$1 == "Powered:" {print $2}'; }
network() { ip -4 route get 192.168.2.1 | awk 'NR==1 {for(i=1;i<NF;i++) if($i=="dev" || $i=="src") printf "%s=%s ",$i,$(i+1)}'; }
epoch() {
    grep -H . /proc/sys/kernel/random/boot_id /sys/power/suspend_stats/{success,fail} \
        /sys/class/power_supply/{ADP1/online,qcom-battmgr-ac/online}
}
[[ $(ctl list | grep -c '^Controller ') == 1 && $(powered) == yes ]]
[[ -z $(ctl devices Connected) ]]
ctl show | grep -Eq '^[[:space:]]*Discovering: no$'
[[ $(systemctl show systemd-suspend.service -p ActiveState --value) == inactive ]]
wcn=/sys/bus/platform/devices/wcn7850-pmu
[[ $(basename "$(readlink -e "$wcn/driver")") == pwrseq-qcom_wcn &&
    -r $wcn/of_node/bt-enable-gpios && -r $wcn/of_node/wlan-enable-gpios ]]
route=$(network)
[[ $route == 'dev=wlP4p1s0 src='* ]]
initial=$(epoch)
out=$(mktemp -d /var/log/denali-wcn-awake.XXXXXXXX)
root=/sys/kernel/tracing
group=denali_wcn_awake_$$
i=$root/instances/$group
mkdir "$i"
probes=()
restore=0
cleanup() {
    local rc=$? e
    trap - EXIT INT TERM HUP
    if (( restore )); then ctl power on || rc=1; fi
    echo 0 > "$i/tracing_on" || rc=1
    cp "$i/trace" "$out/trace" || rc=1
    grep -H -E 'overrun:|dropped events:' "$i"/per_cpu/cpu*/stats > "$out/losses" || rc=1
    [[ ! -r $root/kprobe_profile ]] || awk -v p="_$group" '$1 ~ (p "$")' "$root/kprobe_profile" > "$out/kprobe-profile"
    rmdir "$i" || rc=1
    for e in "${probes[@]}"; do printf '%s\n' "-:$group/$e" >> "$root/kprobe_events" || rc=1; done
    printf 'Saved: %s (rc=%s)\n' "$out" "$rc"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
echo 0 > "$i/tracing_on"
echo global > "$i/trace_clock"
echo 64 > "$i/buffer_size_kb"
for radio in bt wlan; do
    for action in enable disable; do
        sym=pwrseq_qcom_wcn_${radio}_${action}
        e=${sym}_$group
        printf '%s\n' "p:$group/$e $sym" >> "$root/kprobe_events"
        probes+=("$e")
        echo 1 > "$i/events/$group/$e/enable"
    done
done
printf '%s\n%s\n' "$initial" "$route" > "$out/before"
[[ -z $(ctl devices Connected) && $(powered) == yes && $(epoch) == "$initial" && $(network) == "$route" ]]
echo 1 > "$i/tracing_on"
echo denali_bt_power_off > "$i/trace_marker"
restore=1
ctl power off
[[ $(powered) == no && $(network) == "$route" && $(epoch) == "$initial" ]]
echo 'Powered=no; Wi-Fi route unchanged' > "$out/off"
sleep 2
echo denali_bt_power_on > "$i/trace_marker"
ctl power on
[[ $(powered) == yes ]]
restore=0
[[ $(network) == "$route" && $(epoch) == "$initial" ]]
echo 'Powered=yes; Wi-Fi route, AC and suspend counters unchanged' > "$out/after"
