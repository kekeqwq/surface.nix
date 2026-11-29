#!/usr/bin/env bash
# Collect one attended cycle. Never selects a mode; requests sleep only on opt-in.
set -euo pipefail
umask 077
root=/sys/kernel/tracing
snapshot=$(dirname -- "${BASH_SOURCE[0]}")/denali-power-snapshot.sh
name=denali_suspend_$$
instance=$root/instances/$name
registered=()
created=0

usage() { echo "usage: sudo $0 {deep|s2idle} NEW_OUTPUT_DIRECTORY [--request|--request-after-auth|--arm-check] [--wsa-votes|--psci-system|--psci-result|--adsp-glink|--rpmh-votes|--gpu-stop|--xo-votes]" >&2; exit 2; }
[[ $# -ge 2 && ( $1 == deep || $1 == s2idle ) ]] || usage
mode=$1
output=$2
shift 2
request=
wsa_votes=0
psci_system=0
psci_result=0
adsp_glink=0
rpmh_votes=0
gpu_stop=0
xo_votes=0
for opt; do
    case $opt in
        --request|--request-after-auth|--arm-check) [[ -z $request ]] || usage; request=$opt ;;
        --wsa-votes|--psci-system|--psci-result|--adsp-glink|--rpmh-votes|--gpu-stop|--xo-votes)
            (( ! wsa_votes && ! psci_system && ! adsp_glink && ! rpmh_votes && ! gpu_stop && ! xo_votes )) || usage
            case $opt in
                --wsa-votes) wsa_votes=1 ;;
                --psci-system|--psci-result)
                    [[ $mode == s2idle ]] || usage
                    psci_system=1
                    if [[ $opt == --psci-result ]]; then psci_result=1; fi ;;
                --adsp-glink) [[ $mode == s2idle ]] || usage; adsp_glink=1 ;;
                --rpmh-votes) rpmh_votes=1 ;;
                --gpu-stop) gpu_stop=1; [[ $mode != s2idle ]] || psci_system=1 ;;
                --xo-votes) [[ $mode == deep ]] || usage; xo_votes=1 ;;
            esac ;;
        *) usage ;;
    esac
done
[[ $EUID == 0 ]] || { echo 'Run as root.' >&2; exit 2; }
if [[ $request != --arm-check && ! ( -t 0 && -t 1 ) ]]; then
    echo 'Suspend capture requires an attended terminal.' >&2
    exit 2
fi
[[ -d $root/instances && -r $snapshot ]] || { echo 'tracefs and the power snapshot script are required.' >&2; exit 2; }
sleep_modes=$(</sys/power/mem_sleep)
[[ " $sleep_modes " == *" [$mode] "* ]] || { echo "Current mode is $sleep_modes, requested $mode; no change made." >&2; exit 2; }
[[ -w $root/kprobe_events ]] || { echo 'Wake IRQ tracing requires writable kprobe_events.' >&2; exit 2; }
if [[ $mode == deep ]]; then
    grep -qE '[[:space:]]psci_system_suspend_enter$' /proc/kallsyms || {
        echo 'No psci_system_suspend_enter symbol; cannot distinguish firmware return.' >&2; exit 2;
    }
fi
clock_counts() {
    local clk file path value
    for clk; do
        for file in clk_prepare_count clk_enable_count; do
            path=/sys/kernel/debug/clk/$clk/$file
            if [[ -r $path ]] && value=$(<"$path") && [[ $value =~ ^[0-9]+$ ]]; then
                printf '%s/%s=%s\n' "$clk" "$file" "$value"
            else
                printf '%s/%s=unavailable\n' "$clk" "$file"
            fi
        done
    done
}
mkdir -- "$output"

cleanup() {
    local status=$? probe
    trap - EXIT
    if (( created )); then
        echo 0 >"$instance/tracing_on" || status=1
        for probe in "${registered[@]}"; do
            echo 0 >"$instance/events/$name/$probe/enable" || status=1
        done
        rmdir -- "$instance" || status=1
    fi
    for probe in "${registered[@]}"; do
        printf '%s\n' "-:$name/$probe" >>"$root/kprobe_events" || status=1
    done
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir -- "$instance"
created=1
printf '0\n' >"$instance/tracing_on"
if (( adsp_glink )); then buffer_kb=2048; else buffer_kb=128; fi
printf '%s\n' "$buffer_kb" >"$instance/buffer_size_kb"
# The default local clock can hide elapsed time while the CPUs are suspended.
printf 'boot\n' >"$instance/trace_clock"
printf '1\n' >"$instance/events/power/suspend_resume/enable"
printf '1\n' >"$instance/events/power/wakeup_source_activate/enable"
add_probe() {
    local type=$1 probe=$2
    shift 2
    printf '%s:%s/%s %s\n' "$type" "$name" "$probe" "$*" >>"$root/kprobe_events"
    registered+=("$probe")
    printf '1\n' >"$instance/events/$name/$probe/enable"
}
add_probe p wake_irq 'pm_system_irq_wakeup irq=$arg1:u32'
if (( gpu_stop )); then
    # Call-path diagnostics, not a DMA fence or a register/firmware ACK.
    for sym in adreno_system_suspend msm_gpu_pm_suspend a6xx_gmu_wait_for_idle; do
        add_probe p "${sym}_entry_$name" "$sym"
        add_probe r "${sym}_return_$name" "$sym"' result=$retval:s32'
    done
    for sym in a6xx_gmu_stop a6xx_gmu_force_off a6xx_rpmh_stop; do
        add_probe p "${sym}_entry_$name" "$sym"
    done
fi
# In s2idle the RPMh callbacks can fire many times per second on the
# idle CPU and overwrite the narrow WSA trace. Keep them for other runs.
if [[ $rpmh_votes == 0 && ( $mode == deep || ( $wsa_votes == 0 && $psci_system == 0 && $adsp_glink == 0 ) ) ]] &&
    grep -qE '[[:space:]]rpmh_rsc_pd_callback$' /proc/kallsyms; then
    add_probe p rpmh_pd_enter 'rpmh_rsc_pd_callback action=$arg2:u64'
    add_probe r rpmh_pd_return 'rpmh_rsc_pd_callback result=$retval:x32'
    add_probe r rpmh_flush_return 'rpmh_flush result=$retval:s32'
fi
if [[ $mode == deep ]]; then
    add_probe r psci_return 'psci_system_suspend_enter psci_ret=$retval:s32'
fi

if (( wsa_votes )); then
    for op in vote unvote; do
        sym=q6prm_${op}_lpass_core_hw
        entry=wsa_${op}_entry_$name
        add_probe p "$entry" "$sym"' core=$arg2:u32'
        # 1 = LPASS macro, 2 = digital codec in the pinned Q6PRM ABI.
        printf 'core == 1 || core == 2\n' >"$instance/events/$name/$entry/filter"
        add_probe r "wsa_${op}_return_$name" "$sym"' result=$retval:s32'
    done
    clock_counts LPASS_HW_MACRO LPASS_HW_DCODEC >"$output/wsa-before.txt"
fi
if (( psci_system )); then
    psci_param=$(python3 - <<'PY'
from pathlib import Path
root = Path('/sys/firmware/devicetree/base')
state = (root / 'cpus/domain-idle-states/domain-sleep-0').resolve()
refs = (root / 'psci/power-domain-system/domain-idle-states').read_bytes()
handle = (state / 'phandle').read_bytes()
param = (state / 'arm,psci-suspend-param').read_bytes()
if len(handle) != 4 or refs != handle or len(param) != 4 or not any(param):
    raise SystemExit('Unexpected Denali PSCI system idle state; not arming')
print(int.from_bytes(param, 'big'))
PY
    )
    if (( psci_result )); then
        # Capture the C wrapper status with its original argument. The filter
        # includes awake SS3 too; correlate with the s2idle enter/exit on CPU.
        probe=psci_cpu_result_$name
        printf '%s\n' "r128:$name/$probe psci_cpu_suspend_enter state=\$arg1:u32 result=\$retval:s32" >>"$root/kprobe_events"
        registered+=("$probe")
        printf 'state == %s\n' "$psci_param" >"$instance/events/$name/$probe/filter"
        printf '1\n' >"$instance/events/$name/$probe/enable"
    fi
    for phase in enter exit; do
        event=$instance/events/power/psci_domain_idle_$phase
        printf 's2idle == 1 && state == %s\n' "$psci_param" >"$event/filter"
        printf '1\n' >"$event/enable"
    done
fi
if (( adsp_glink )); then
    # IPCC client LPASS (3), signal GLINK/QMP (0).
    matches=()
    for irqdir in /sys/kernel/irq/[0-9]*; do
        if [[ -r $irqdir/chip_name && -r $irqdir/hwirq && -r $irqdir/actions &&
              $(<"$irqdir/chip_name") == ipcc && $(<"$irqdir/hwirq") == 196608 &&
              $(<"$irqdir/actions") == glink-smem ]]; then
            matches+=("${irqdir##*/}")
        fi
    done
    (( ${#matches[@]} == 1 )) || { echo 'Cannot uniquely resolve ADSP GLINK IRQ; not arming.' >&2; exit 2; }
    glink_irq=${matches[0]}
    event=$instance/events/irq/irq_handler_entry
    printf 'irq == %s\n' "$glink_irq" >"$event/filter"
    printf '1\n' >"$event/enable"
    printf 'action == "machine_suspend"\n' >"$instance/events/power/suspend_resume/filter"
    # Metadata only: no message bytes; record RX commands on all edges
    # because multiple edges can share the same trace label.
    for command in tx_data rx_done read_notif intent rx_intent_req rx_intent_req_ack; do
        event=$instance/events/qcom_glink/qcom_glink_cmd_$command
        printf 'tx == 0\n' >"$event/filter"
        printf '1\n' >"$event/enable"
    done
fi
if (( rpmh_votes )); then
    for file in cmd-db interconnect/interconnect_summary; do
        [[ -r /sys/kernel/debug/$file ]] || { echo "Missing debugfs $file; not arming." >&2; exit 2; }
    done
    cat /sys/kernel/debug/cmd-db >"$output/cmd-db.txt"
    cat /sys/kernel/debug/interconnect/interconnect_summary >"$output/icc-before.txt"
    event=$instance/events/rpmh/rpmh_send_msg
    # Pinned Next24 tcs.h: sleep=0, wake=1, active-only=2.
    printf 'state == 0 || state == 1\n' >"$event/filter"
    printf '1\n' >"$event/enable"
    # Distinguish cache reuse, dirty rebuild, and an incomplete rebuild.
    # kprobe_profile reports bare event names: make the two names unique.
    add_probe p "rpmh_invalidate_$name" 'rpmh_rsc_invalidate'
    add_probe r "rpmh_flush_return_$name" 'rpmh_flush result=$retval:s32'
    printf 'action == "machine_suspend"\n' >"$instance/events/power/suspend_resume/filter"
fi
if (( xo_votes )); then
    xo_addr=$(awk '$2 == "xo.lvl" {sub(/:$/, "", $1); print $1}' /sys/kernel/debug/cmd-db)
    [[ $xo_addr =~ ^0x[0-9a-fA-F]+$ ]] || { echo 'Cannot uniquely find xo.lvl; not arming.' >&2; exit 2; }
    for action in prepare_complete unprepare_complete; do
        event=$instance/events/clk/clk_$action
        printf 'name == "bi_tcxo" || name == "bi_tcxo_ao"\n' >"$event/filter"
        printf '1\n' >"$event/enable"
    done
    # Record TCS programming for the single resource, including active-only.
    # No trace row is not an effective vote readback.
    event=$instance/events/rpmh/rpmh_send_msg
    printf 'addr == %s\n' "$((xo_addr))" >"$event/filter"
    printf '1\n' >"$event/enable"
    clock_counts bi_tcxo bi_tcxo_ao >"$output/xo-before.txt"
fi
if [[ $request == --arm-check ]]; then
    # All opt-in event registrations and filters have succeeded; do not
    # enable the instance, snapshot the machine, or request suspend.
    printf 'Trace setup accepted for %s; no suspend requested.\n' "$mode"
    exit 0
fi
cat /proc/interrupts >"$output/interrupts-before.txt"
bash "$snapshot" >"$output/before.txt"
{
    printf 'mode=%s\n' "$mode"
    printf 'trace_clock=%s\n' "$(<"$instance/trace_clock")"
    printf 'booted_system=%s\n' "$(readlink -f /run/booted-system)"
    printf 'trace_group=%s\n' "$name"
    printf 'wsa_votes=%s\n' "$wsa_votes"
    printf 'psci_system_param=%s\n' "${psci_param:-disabled}"
    printf 'psci_result=%s\n' "$psci_result"
    printf 'adsp_glink_irq=%s\n' "${glink_irq:-disabled}"
    printf 'rpmh_votes=%s\n' "$rpmh_votes"
    printf 'gpu_stop=%s\n' "$gpu_stop"
    printf 'xo_addr=%s\n' "${xo_addr:-disabled}"
} >"$output/session.txt"
printf '1\n' >"$instance/tracing_on"
if [[ $request == --request-after-auth ]]; then
    before_success=$(</sys/power/suspend_stats/success)
    before_fail=$(</sys/power/suspend_stats/fail)
    [[ " $(</sys/power/mem_sleep) " == *" [$mode] "* ]] || { echo 'Selected mode changed; no suspend requested.' >&2; exit 2; }
    printf 'Trace armed for %s. Requesting one cycle now.\n' "$mode"
    systemctl --no-block suspend
elif [[ $request == --request ]]; then
    printf 'Trace armed for %s. Type SUSPEND then Enter to request one cycle.\n' "$mode"
    printf 'After about 30 seconds, wake with the power button and press Enter here to save.\n'
    if ! read -r -t 120 answer || [[ $answer != SUSPEND ]]; then
        echo 'No suspend requested.' >&2
        exit 2
    fi
    [[ " $(</sys/power/mem_sleep) " == *" [$mode] "* ]] || { echo 'Selected mode changed; no suspend requested.' >&2; exit 2; }
    systemctl --no-block suspend
else
    printf 'Trace armed for %s. Suspend once from another terminal, wake with the power button, then press Enter here.\n' "$mode"
fi
confirmed=0
counter_and_service_settled=not_checked
if [[ $request == --request-after-auth ]]; then
    # Auth authorizes a single request; it does not confirm a manual wake.
    counter_and_service_settled=0
    # Bash SECONDS on the target consumed the deadline during a valid deep
    # sleep. Bound awake polling time instead (CLOCK_MONOTONIC stops in suspend).
    awake_seconds() { python3 -c 'import time; print(time.monotonic_ns() // 10**9)'; }
    deadline=$(( $(awake_seconds) + 120 ))
    while (( $(awake_seconds) < deadline )); do
        if [[ $(</sys/power/suspend_stats/success) != "$before_success" || $(</sys/power/suspend_stats/fail) != "$before_fail" ]]; then
            state=$(systemctl show -p ActiveState --value systemd-suspend.service)
            if [[ $state == inactive || $state == failed ]]; then
                counter_and_service_settled=1
                break
            fi
        fi
        sleep 1
    done
    if [[ $counter_and_service_settled == 0 ]]; then
        printf 'Suspend counter and service did not settle before the deadline; saving available evidence.\n' >&2
    fi
elif read -r -t 240; then
    confirmed=1
else
    printf 'No operator confirmation; saving available evidence without a confirmed wake.\n' >&2
fi
printf '0\n' >"$instance/tracing_on"
cat "$instance/trace" >"$output/trace.txt"
if (( wsa_votes )); then
    clock_counts LPASS_HW_MACRO LPASS_HW_DCODEC >"$output/wsa-after.txt"
fi
if (( xo_votes )); then
    clock_counts bi_tcxo bi_tcxo_ao >"$output/xo-after.txt"
fi
if (( rpmh_votes )); then
    cat /sys/kernel/debug/interconnect/interconnect_summary >"$output/icc-after.txt"
fi
if (( wsa_votes || psci_system || adsp_glink || rpmh_votes || gpu_stop || xo_votes )); then
    for stats in "$instance"/per_cpu/cpu*/stats; do
        [[ -r $stats ]] || continue
        printf '\n--- %s ---\n' "$stats"
        cat "$stats"
    done >"$output/trace-buffer-stats.txt"
    if (( wsa_votes || rpmh_votes || gpu_stop || psci_result )) && [[ -r $root/kprobe_profile ]]; then
        awk -v suffix="_$name" '$1 ~ (suffix "$")' "$root/kprobe_profile" >"$output/kprobe-profile.txt"
    fi
fi
cat /proc/interrupts >"$output/interrupts-after.txt"
{
    printf 'operator_wake_confirmation=%s\n' "$confirmed"
    printf 'counter_and_service_settled=%s\n' "$counter_and_service_settled"
} >>"$output/session.txt"
bash "$snapshot" >"$output/after.txt"
python3 "${snapshot%/*}/denali-suspend-readout.py" "$output/before.txt" "$output/after.txt" >"$output/readout.json"
printf 'Saved trace and readout: %s\n' "$output"
[[ $counter_and_service_settled == 1 ]] || (( confirmed ))
