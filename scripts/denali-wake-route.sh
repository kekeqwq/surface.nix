#!/usr/bin/env bash
# Read the driver's existing IPCC receive ID before ACK. No register reads,
# wake masks, inhibitors, scheduled wakeups or suspend requests from this tool.
set -euo pipefail
umask 077
mode=${1:-}
usage() { echo "Usage: $0 --awake-check | --next-deep [awake-seconds: 60..64800]" >&2; exit 2; }
case $mode in
    --awake-check) [[ $# == 1 ]] || usage ;;
    --next-deep)
        [[ $# -le 2 ]] || usage
        budget=${2-600}
        [[ $budget =~ ^[1-9][0-9]{1,4}$ ]] && (( budget >= 60 && budget <= 64800 )) || usage
        ;;
    *) usage ;;
esac
[[ $EUID == 0 && $(uname -rm) == '7.4.0-rc4-Surface aarch64' ]] || exit 2
check_id() { printf '%s  %s\n' "$1" "$2" | sha256sum --check --status; }
# Gen 22's SysV IPC rebuild relocated the IPCC routines but kept the
# reviewed instruction offsets and registers (checked against Image/System.map).
if ! check_id 50cc2d9d8486d9adba28388768d775fcb0a65e98e0890ad2492c27712d9bee92 /sys/kernel/notes &&
   ! check_id 658eecba16fdf325c4cde697650044035b89d6885f1fca2eccbce512e7722568 /sys/kernel/notes; then
    echo 'Unreviewed kernel ELF.' >&2
    exit 2
fi
check_id 8a609e4cc30791c9425bfe63b83889f063d43b1519289216d5e8a97f99e56793 /sys/module/qcom_battmgr/notes/.note.gnu.build-id || { echo 'Unreviewed battery module.' >&2; exit 2; }
root=/sys/kernel/tracing
name=denali_route_$$
i=$root/instances/$name
out=$(mktemp -d /var/log/denali-wake-route.XXXXXXXX)
echo "Output: $out"
probes=()
mkdir "$i"
cleanup() {
    local rc=$? event
    trap - EXIT
    echo 0 > "$i/tracing_on" || rc=1
    cp "$i/trace" "$out/events" || rc=1
    grep -H -E 'overrun:|dropped events:' "$i"/per_cpu/cpu*/stats > "$out/losses" || rc=1
    rmdir "$i" || rc=1
    for event in "${probes[@]}"; do printf '%s\n' "-:$name/$event" >> "$root/kprobe_events" || rc=1; done
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
probe() {
    printf 'p:%s/%s %s\n' "$name" "$1" "$2" >> "$root/kprobe_events"
    probes+=("$1")
    echo 1 > "$i/events/$name/$1/enable"
}
echo 0 > "$i/tracing_on"
echo boot > "$i/trace_clock"
echo 512 > "$i/buffer_size_kb"
# +0x2c is the non-sentinel branch. w19 is the already-read RECV_ID;
# the write to RECV_SIGNAL_CLEAR occurs later, at +0x54. Never read I/O
# a second time. The noirq callback's +0x48 sees w4 *including* 0xffffffff.
probe ipcc_preclear 'qcom_ipcc_irq_fn+0x2c id=%x19:x32'
probe ipcc_noirq 'qcom_ipcc_pm_resume+0x48 id=%x4:x32'
probe status_reply 'qcom_battmgr:qcom_battmgr_callback+0x68'
probe bat_notify 'qcom_battmgr:qcom_battmgr_callback+0x220 subtype=%x2:u8'
probe wake_irq 'pm_system_irq_wakeup irq=$arg1:u32'
probe end_window 'dpm_resume_early'
echo 1 > "$i/events/power/suspend_resume/enable"
echo 1 > "$i/events/irq/irq_handler_entry/enable"
cp /proc/interrupts "$out/irq-map"
{ date -Is; head -1 /proc/sys/kernel/random/boot_id; head -1 "$i/trace_clock"; } > "$out/baseline"
# Use the real PM filters even in the awake check (configuration, not a
# claim to have exercised the suspend branch). Only one deep return is saved.
arm="$i/events/power/suspend_resume/trigger"
stop="$i/events/$name/end_window/trigger"
# traceon and traceoff share a trigger type: one per event. The distinct
# dpm_resume_early entry is after the noirq phase (including IPCC readback).
printf '%s\n' 'traceon:1 if action == "machine_suspend" && val == 3 && start == 1' > "$arm"
printf '%s\n' 'traceoff:1' > "$stop"
grep -H 'traceon:\|traceoff:' "$arm" "$stop" > "$out/triggers"
read -r n < /sys/power/suspend_stats/success
if [[ $mode == --awake-check ]]; then
    # Record only a single ordinary status read, never a simulated wake or
    # input event. Parent IRQ, numeric pre-clear ID, child IRQ and status
    # reply must be in order on the same CPU and within the same dispatch.
    echo 1 > "$i/tracing_on"
    echo route_check_begin > "$i/trace_marker"
    timeout 3 head -1 /sys/class/power_supply/qcom-battmgr-bat/status >/dev/null
    echo route_check_end > "$i/trace_marker"
    echo 0 > "$i/tracing_on"
    [[ $(</sys/power/suspend_stats/success) == "$n" ]]
    awk '
      /tracing_mark_write: route_check_begin/ { active=1; next }
      /tracing_mark_write: route_check_end/ { active=0; next }
      active && match($0, /\[[0-9]+\]/) {
        c=substr($0,RSTART,RLENGTH)
        if (/irq_handler_entry:/) {
          if (/name=408000.mailbox$/) state[c]=1
          else if (state[c]==2 && /name=glink-smem$/) state[c]=3
          else state[c]=0
        } else if (/ipcc_preclear:/) state[c]=(state[c]==1 && /id=0x0*30000$/) ? 2 : 0
        else if (state[c]==3 && /status_reply:/) ok=1
      }
      END { if (!ok) { print "No qualified LPASS status-reply chain" > "/dev/stderr"; exit 1 } }
    ' "$i/trace"
    echo 'Awake check passed: parent -> IPCC 3:0 before clear -> GLINK -> status reply.'
else
    # Recheck both one-shot triggers just before advertising readiness.
    grep -q 'traceon:count=1 if action == "machine_suspend" && val == 3 && start == 1' "$arm"
    grep -q '^traceoff:count=1$' "$stop"
    [[ $(<"$i/tracing_on") == 0 ]]
    status="Armed for ordinary deep sleep (${budget}s awake budget): $out"
    printf '%s\n' "$status"
    if [[ -n ${NOTIFY_SOCKET:-} ]]; then
        systemd-notify --ready --status="$status"
    fi
    # CLOCK_MONOTONIC excludes deep sleep; this isn't a wake-capable timer.
    # Kernel triggers, not the polling interval, determine the trace window.
    python3 - "$n" "$budget" <<'PY'
import sys, time
from pathlib import Path
p = Path('/sys/power/suspend_stats/success')
deadline = time.monotonic() + int(sys.argv[2])
while p.read_text().strip() == sys.argv[1]:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        sys.exit('Arm window expired.')
    time.sleep(min(30, remaining))
PY
    [[ $(<"$i/tracing_on") == 0 ]] && grep -q '^traceoff:count=0$' "$stop" || {
        echo 'PM stop trigger not observed.' >&2; exit 1;
    }
    awk '/suspend_resume: machine_suspend\[3\] end/ { deep=1 }
         deep && /suspend_resume: syscore_resume\[0\] end/ { core=1 }
         END { exit !core }' "$i/trace" || { echo 'No deep return boundary retained.' >&2; exit 1; }
    echo 'Early route snapshot saved; check marker order and losses before attributing anything.'
fi
