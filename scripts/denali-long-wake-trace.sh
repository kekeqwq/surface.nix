#!/usr/bin/env bash
# Passive one-night Denali capture. Run as a Type=notify transient service
# with RuntimeMaxSec=36h; never request suspend, inhibit it or set a wake alarm.
set -euo pipefail
umask 077
[[ $EUID == 0 && $(uname -rm) == '7.4.0-rc4-Surface aarch64' ]]
root=/sys/kernel/tracing
group=denali_long_wake_$$
i=$root/instances/$group
out=$(mktemp -d /var/log/denali-long-wake.XXXXXXXX)
probes=()
mkdir "$i"
cleanup() {
    local rc=$? e
    trap - EXIT
    echo 0 > "$i/tracing_on" || rc=1
    cp "$i/trace" "$out/final.trace" || :
    grep -H -E 'overrun:|dropped events:' "$i"/per_cpu/cpu*/stats > "$out/losses" || :
    rmdir "$i" || rc=1
    for e in "${probes[@]}"; do printf '%s\n' "-:$group/$e" >> "$root/kprobe_events" || rc=1; done
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 0' TERM INT
probe() {
    printf 'p:%s/%s %s\n' "$group" "$1" "$2" >> "$root/kprobe_events"
    probes+=("$1")
    echo 1 > "$i/events/$group/$1/enable"
}
echo 0 > "$i/tracing_on"
echo boot > "$i/trace_clock"
echo 256 > "$i/buffer_size_kb"
echo 1 > "$i/events/power/suspend_resume/enable"
echo 1 > "$i/events/power/wakeup_source_activate/enable"
probe wake_irq 'pm_system_irq_wakeup irq=$arg1:u32'
# Reviewed AArch64 instruction sites: only the validated notification subtype
# and occurrence of a status reply, never a payload or a pointer dereference.
# Match the loaded module, not just its kernel version.
id=$(sha256sum /sys/module/qcom_battmgr/notes/.note.gnu.build-id)
[[ ${id%% *} == 8a609e4cc30791c9425bfe63b83889f063d43b1519289216d5e8a97f99e56793 ]]
probe battery_notification 'qcom_battmgr:qcom_battmgr_callback+0x220 subtype=%x2:u8'
probe status_response 'qcom_battmgr:qcom_battmgr_callback+0x68'
{
    date -Is; head -1 /proc/sys/kernel/random/boot_id; uname -r; echo "$id"
    head -1 "$i/trace_clock"; grep -H . /sys/power/{mem_sleep,suspend_stats/success,suspend_stats/fail}
    grep -H . /sys/class/drm/card*-*/status
    grep -H . /sys/class/power_supply/ADP1/online
    head -1 /sys/module/mshw0485_touch/srcversion
} > "$out/baseline"
cp /proc/interrupts "$out/interrupts-before"
cp /sys/bus/spi/devices/spi0.0/behavior_stats "$out/touch-before"
ln -sfn "$out" /run/denali-long-wake-evidence
# Keep a low-volume ring as well as a periodic snapshot after return. A
# trace_pipe reader can leave a lone marker buffered, so readiness is checked
# against the actual ring, without consuming records or relying on a pipe.
echo 1 > "$i/tracing_on"
echo denali_early_wake_armed > "$i/trace_marker"
grep denali_early_wake_armed "$i/trace" > "$out/armed"
systemd-notify --ready --status="Armed: $out"
read -r last < /sys/power/suspend_stats/success
while sleep 2; do
    read -r count < /sys/power/suspend_stats/success
    if [[ $count != "$last" ]]; then
        cp "$i/trace" "$out/resume-$count.trace"
        cp /proc/interrupts "$out/interrupts-after-$count"
        cp /sys/bus/spi/devices/spi0.0/behavior_stats "$out/touch-after-$count"
        grep -H -E 'overrun:|dropped events:' "$i"/per_cpu/cpu*/stats > "$out/losses-$count" || :
        last=$count
    fi
done
