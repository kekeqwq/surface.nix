#!/usr/bin/env bash
# Gen 11 awake control: metadata only, one read-only status query, no suspend.
set -eu -o pipefail
umask 077
root=/sys/kernel/tracing
[[ $# == 0 && $EUID == 0 && $(uname -rm) == '7.4.0-rc4-Surface aarch64' ]] || { echo 'Requires root and the Denali rc4 AArch64 kernel.' >&2; exit 2; }
# The two instruction offsets below are specific to this *loaded* ELF. Do
# not use a version string/srcversion alone, or follow offsets across builds.
id=$(sha256sum /sys/module/qcom_battmgr/notes/.note.gnu.build-id)
[[ ${id%% *} == 8a609e4cc30791c9425bfe63b83889f063d43b1519289216d5e8a97f99e56793 ]] || { echo 'Unreviewed qcom_battmgr ELF.' >&2; exit 2; }
out=$(mktemp -d /var/log/denali-awake-panel.XXXXXXXX)
name=denali_awake_${BASHPID}
i=$root/instances/$name
registered=()
mkdir "$i"
cleanup() {
    local rc=$? e
    trap - EXIT
    echo 0 > "$i/tracing_on" || rc=1
    rmdir "$i" || rc=1
    for e in "${registered[@]}"; do echo "-:$name/$e" >> "$root/kprobe_events" || rc=1; done
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
probe() {
    local kind=$1 e=$2 spec=$3
    printf '%s:%s/%s %s\n' "$kind" "$name" "$e" "$spec" >> "$root/kprobe_events"
    registered+=("$e")
    echo 1 > "$i/events/$name/$e/enable"
}
snapshot() {
    date -Is; cat /proc/sys/kernel/random/boot_id
    grep -H . /sys/power/suspend_stats/{success,fail} /sys/class/drm/card*-eDP-1/{enabled,dpms}
    cat /sys/bus/spi/devices/spi0.0/behavior_stats
}
echo 0 > "$i/tracing_on"
echo boot > "$i/trace_clock"; echo 128 > "$i/buffer_size_kb"
# On the verified ELF the function starts at 0xc0. At 0x2e0 the driver
# has already checked opcode 7 AND len 16 and loaded the subtype into w2.
# At 0x128 the X1 path has checked opcode 1 and len - 12 == 0x1c.
# No pointers, unvalidated reads or battery payloads needed at either site.
probe p battery_notification 'qcom_battmgr:qcom_battmgr_callback+0x220 subtype=%x2:u8'
probe p status_response 'qcom_battmgr:qcom_battmgr_callback+0x68'
for phase in prepare enable disable unprepare; do
    probe r "panel_$phase" "panel_samsung_atna33xc20:atana33xc20_$phase"' result=$retval:s32'
done
probe p touch_worker 'mshw0485_touch:g6ts_recovery_work'
probe p touch_resume 'mshw0485_touch:g6ts_resume'
probe p wake_irq 'pm_system_irq_wakeup irq=$arg1:u32'
echo 1 > "$i/events/power/suspend_resume/enable"
echo 1 > "$i/events/power/wakeup_source_activate/enable"
snapshot > "$out/before"
echo "Output: $out"
echo 1 > "$i/tracing_on"
echo awake_status_begin > "$i/trace_marker"
timeout 4 head -1 /sys/class/power_supply/qcom-battmgr-bat/status > "$out/query-status" || echo 'Status query failed' >&2
echo awake_status_end > "$i/trace_marker"
echo 'Armed for 120 s. No suspend requested.'
sleep 120
echo 0 > "$i/tracing_on"
cat "$i/trace" > "$out/trace"
for f in "$i"/per_cpu/cpu*/stats; do grep -H -E 'overrun:|dropped events:' "$f"; done > "$out/buffer-stats"
snapshot > "$out/after"
grep -E 'awake_status|status_response:|battery_notification:|panel_(prepare|enable|disable|unprepare):|touch_worker:|wake_irq:' "$out/trace" | tail -60 || :
for f in "$out"/{before,after}; do echo "$f"; grep -E '^(initialization_stage|mode_enabled|heat_frames|recovery_failures|accepted_contacts)=|eDP-1/(enabled|dpms):|suspend_stats/(success|fail):' "$f"; done
