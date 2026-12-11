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

usage() { echo "usage: sudo $0 {deep|s2idle} NEW_OUTPUT_DIRECTORY [--request|--request-after-auth|--passive-once|--arm-check|--awake-check] [--wsa-votes|--psci-system|--psci-result|--adsp-glink|--rpmh-votes|--gpu-stop|--xo-votes|--lpass-clocks|--lpass-rpmh|--lpass-arc|--arc-active] [--panel-rail] [--active-rails] [--wcn-power] [--awake-holder-control]" >&2; exit 2; }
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
arc_active=0
gpu_stop=0
xo_votes=0
lpass_clocks=0
lpass_rpmh=0
awake_holder_control=0
panel_rail=0
active_rails=0
wcn_power=0
for opt; do
    case $opt in
        --awake-holder-control) (( ! awake_holder_control )) || usage; awake_holder_control=1 ;;
        --wcn-power) [[ $mode == deep && $wcn_power == 0 ]] || usage; wcn_power=1 ;;
        --active-rails) [[ $mode == deep && $active_rails == 0 ]] || usage; active_rails=1 ;;
        --panel-rail) [[ $mode == deep && $panel_rail == 0 ]] || usage; panel_rail=1 ;;
        --request|--request-after-auth|--passive-once|--arm-check|--awake-check) [[ -z $request ]] || usage; request=$opt ;;
        --wsa-votes|--psci-system|--psci-result|--adsp-glink|--rpmh-votes|--gpu-stop|--xo-votes|--lpass-clocks|--lpass-rpmh|--lpass-arc|--arc-active)
            (( ! wsa_votes && ! psci_system && ! adsp_glink && ! rpmh_votes && ! gpu_stop && ! xo_votes && ! lpass_clocks && ! arc_active )) || usage
            case $opt in
                --wsa-votes) wsa_votes=1 ;;
                --psci-system|--psci-result)
                    [[ $mode == s2idle ]] || usage
                    psci_system=1
                    if [[ $opt == --psci-result ]]; then psci_result=1; fi ;;
                --adsp-glink) [[ $mode == s2idle ]] || usage; adsp_glink=1 ;;
                --rpmh-votes) rpmh_votes=1 ;;
                --arc-active) rpmh_votes=1; arc_active=1 ;;
                --gpu-stop) gpu_stop=1; [[ $mode != s2idle ]] || psci_system=1 ;;
                --xo-votes) [[ $mode == deep ]] || usage; xo_votes=1 ;;
                --lpass-clocks) [[ $mode == deep ]] || usage; lpass_clocks=1 ;;
                --lpass-rpmh|--lpass-arc)
                    [[ $mode == deep ]] || usage
                    lpass_rpmh=1; lpass_clocks=1; wsa_votes=1; rpmh_votes=1
                    if [[ $opt == --lpass-arc ]]; then arc_active=1; fi ;;
            esac ;;
        *) usage ;;
    esac
done
# Both options would configure the same tracepoint with different filters.
(( ! active_rails || ( ! rpmh_votes && ! xo_votes ) )) || usage
[[ $request != --awake-check ]] || (( lpass_rpmh )) || usage
(( ! awake_holder_control )) || [[ $request == --awake-check ]] || usage
if (( arc_active )); then
    [[ $mode == deep && ( $request == --arm-check || $request == --passive-once ) ]] || usage
    case $(uname -rm) in
        '7.4.0-rc4-Surface-ACWake aarch64'|'7.4.0-rc4-Surface-ACWake-GMU aarch64') ;;
        *) echo 'ARC request capture requires the audited ACWake or ACWake-GMU ABI.' >&2; exit 2 ;;
    esac
fi
if (( lpass_rpmh )); then
    [[ $request == --arm-check || $request == --passive-once || $request == --awake-check ]] || usage
    case $(uname -rm) in
        '7.4.0-rc4-Surface-ACWake aarch64'|'7.4.0-rc4-Surface-ACWake-GMU aarch64') ;;
        *) echo 'LPASS/RPMh correlation requires the audited ACWake or ACWake-GMU ABI.' >&2; exit 2 ;;
    esac
fi
[[ $EUID == 0 ]] || { echo 'Run as root.' >&2; exit 2; }
if [[ $request == --awake-check ]]; then
    # Keep an attended input for early stop, but allow tee to save the output.
    [[ -t 0 ]] || { echo 'Awake check requires an attended input terminal.' >&2; exit 2; }
elif [[ $request != --arm-check && $request != --passive-once && ! ( -t 0 && -t 1 ) ]]; then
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
if [[ $rpmh_votes == 0 && $lpass_clocks == 0 && ( $mode == deep || ( $wsa_votes == 0 && $psci_system == 0 && $adsp_glink == 0 ) ) ]] &&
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
        # 1 = LPASS macro, 2 = digital codec in the pinned Q6PRM ABI.
        if (( lpass_rpmh )); then
            probe=wsa_${op}_return_$name
            add_probe r128 "$probe" "$sym"' core=$arg2:u32 result=$retval:s32'
        else
            probe=wsa_${op}_entry_$name
            add_probe p "$probe" "$sym"' core=$arg2:u32'
            add_probe r "wsa_${op}_return_$name" "$sym"' result=$retval:s32'
        fi
        printf 'core == 1 || core == 2\n' >"$instance/events/$name/$probe/filter"
    done
    if [[ $request != --arm-check ]]; then
        clock_counts LPASS_HW_MACRO LPASS_HW_DCODEC >"$output/wsa-before.txt"
    fi
fi
if (( lpass_rpmh )); then
    # q6prm.h wire IDs, not qcom,q6dsp-lpass-ports.h DT indices. Record
    # the return with its original arguments: rate=0 is a release request.
    probe=q6prm_mclk_result_$name
    add_probe r128 "$probe" 'q6prm_set_lpass_clock id=$arg2:u32 rate=$arg5:u32 result=$retval:s32'
    printf '%s\n' 'id == 0x30c || id == 0x312 || id == 0x314 || id == 0x316' >"$instance/events/$name/$probe/filter"
fi
if (( lpass_clocks )); then
    # Names resolved from the Denali booted DT and pinned clock providers.
    # ID 57 is shared by TX and VA; a CCF edge is not a per-consumer vote.
    lpass_names=(LPASS_CLK_ID_TX_CORE_MCLK LPASS_CLK_ID_RX_CORE_TX_MCLK
                 LPASS_CLK_ID_WSA_CORE_TX_MCLK LPASS_CLK_ID_WSA2_CORE_TX_MCLK
                 LPASS_HW_MACRO LPASS_HW_DCODEC fsgen)
    clk_filter=
    for clk in "${lpass_names[@]}"; do
        [[ -r /sys/kernel/debug/clk/$clk/clk_prepare_count && -r /sys/kernel/debug/clk/$clk/clk_enable_count ]] || {
            echo "Cannot verify live clock $clk; not arming." >&2; exit 2;
        }
        clk_filter+="${clk_filter:+ || }name == \"$clk\""
    done
    for edge in prepare unprepare enable disable; do
        printf '%s\n' "$clk_filter" >"$instance/events/clk/clk_${edge}_complete/filter"
        printf '1\n' >"$instance/events/clk/clk_${edge}_complete/enable"
    done
    for pair in power/device_pm_callback_start:device power/device_pm_callback_end:device rpm/rpm_status:name; do
        event=${pair%:*} field=${pair##*:} dev_filter=
        for addr in 6aa0000 6ac0000 6ae0000 6b00000 6d44000; do
            dev_filter+="${dev_filter:+ || }$field == \"$addr.codec\""
        done
        printf '%s\n' "$dev_filter" >"$instance/events/$event/filter"
        printf '1\n' >"$instance/events/$event/enable"
    done
    if (( lpass_rpmh )); then
        # A closed PCM is not necessarily runtime-idle. Keep the device's
        # usage/depth/child counters and runtime-PM return alongside CCF.
        for edge in rpm_idle rpm_suspend rpm_usage rpm_return_int; do
            event=$instance/events/rpm/$edge
            printf '%s\n' "$dev_filter || name == \"sound\"" >"$event/filter"
            printf '1\n' >"$event/enable"
        done
    fi
    if [[ $request != --arm-check ]]; then clock_counts "${lpass_names[@]}" >"$output/lpass-before.txt"; fi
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
    if [[ $request != --arm-check ]]; then
        cat /sys/kernel/debug/cmd-db >"$output/cmd-db.txt"
        cat /sys/kernel/debug/interconnect/interconnect_summary >"$output/icc-before.txt"
    fi
    event=$instance/events/rpmh/rpmh_send_msg
    # Pinned Next24 tcs.h: sleep=0, wake=1, active-only=2.
    if (( arc_active )); then
        # ARC slave ID 3. Observe programming and, separately, API returns,
        # including sleep/wake requests cached without a TCS write.
        printf 'state == 0 || state == 1 || (state == 2 && addr >= 0x30000 && addr < 0x40000)\n' >"$event/filter"
        for api in rpmh_write rpmh_write_async; do
            probe="${api}_arc_return_$name"
            # tcs_cmd starts with u32 addr, u32 data; count is argument four.
            add_probe r "$probe" "$api"' state=$arg2:u32 addr=+0($arg3):x32 data=+4($arg3):x32 count=$arg4:u32 result=$retval:s32'
            printf 'addr >= 0x30000 && addr < 0x40000\n' >"$instance/events/$name/$probe/filter"
        done
    else
        printf 'state == 0 || state == 1\n' >"$event/filter"
    fi
    printf '1\n' >"$event/enable"
    # Distinguish cache reuse, dirty rebuild, and an incomplete rebuild.
    # kprobe_profile reports bare event names: make the two names unique.
    add_probe p "rpmh_invalidate_$name" 'rpmh_rsc_invalidate'
    add_probe r "rpmh_flush_return_$name" 'rpmh_flush result=$retval:s32'
    if (( arc_active )); then
        printf 'action == "suspend_enter" || action == "machine_suspend" || action == "dpm_suspend_noirq"\n' >"$instance/events/power/suspend_resume/filter"
    else
        printf 'action == "machine_suspend"\n' >"$instance/events/power/suspend_resume/filter"
    fi
fi
if (( wcn_power )); then
    # Function boundaries only: no radio commands, data or GPIO reads/writes.
    [[ $(uname -rm) == '7.4.0-rc4-Surface-ACWake aarch64' ]]
    wcn=/sys/bus/platform/devices/wcn7850-pmu
    [[ $(basename "$(readlink -e "$wcn/driver")") == pwrseq-qcom_wcn &&
        -r $wcn/of_node/bt-enable-gpios && -r $wcn/of_node/wlan-enable-gpios ]]
    for radio in bt wlan; do
        for op in enable disable; do
            sym=pwrseq_qcom_wcn_${radio}_${op}
            add_probe p "${sym}_entry_$name" "$sym"
        done
    done
    add_probe p "ath12k_power_down_$name" 'ath12k_pci_power_down suspend=$arg2:u8'
fi
if (( active_rails )); then
    # Active requests are outside the final sleep/wake rebuild. Pin identity
    # by live Command DB, not numeric addresses imported from another board.
    [[ $(uname -rm) == '7.4.0-rc4-Surface-ACWake aarch64' ]]
    db=/sys/kernel/debug/cmd-db
    [[ -r $db ]]
    terms='' seen=' '
    for resource in cx.lvl xo.lvl ldob12 ldob15; do
        base=$(awk -v r="$resource" '$2 == r { sub(/:$/, "", $1); print $1 }' "$db")
        [[ $base =~ ^0x[[:xdigit:]]+$ ]] || { echo "Missing/ambiguous Command DB name: $resource" >&2; exit 2; }
        offsets=(0)
        case $resource in
            ldob12|ldob15) offsets=(0 4 8) ;; # VRM voltage, enable, mode on the pinned driver
        esac
        for offset in "${offsets[@]}"; do
            addr=$((base + offset))
            [[ $seen != *" $addr "* ]] || { echo 'Overlapping Command DB resource mapping' >&2; exit 2; }
            seen+="$addr "
            terms+="${terms:+ || }addr == $addr"
            printf '%s +%d 0x%x\n' "$resource" "$offset" "$addr" >>"$output/active-rail-map.txt"
        done
    done
    event=$instance/events/rpmh/rpmh_send_msg
    printf 'state == 2 && (%s)\n' "$terms" >"$event/filter"
    printf '1\n' >"$event/enable"
fi
if (( panel_rail )); then
    panel=/sys/bus/dp-aux/devices/aux-aea0000.displayport-controller
    [[ $(basename "$(readlink -e "$panel/driver")") == samsung_atana33xc20 ]] || {
        echo 'Cannot identify the expected Denali OLED driver; not arming.' >&2; exit 2;
    }
    [[ $(grep -lx VREG_EDP_3P3 /sys/class/regulator/regulator.*/name | wc -l) == 1 ]] || {
        echo 'Cannot uniquely identify VREG_EDP_3P3; not arming.' >&2; exit 2;
    }
    for edge in enable disable enable_complete disable_complete; do
        event=$instance/events/regulator/regulator_$edge
        printf '%s\n' 'name == "VREG_EDP_3P3"' >"$event/filter"
        printf '1\n' >"$event/enable"
    done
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
if [[ $request == --awake-check ]]; then
    # No PM request in either awake path. --awake-holder-control expressly
    # delegates idle graph close/restore to the deployed guard.
    success_before=$(</sys/power/suspend_stats/success)
    fail_before=$(</sys/power/suspend_stats/fail)
    control_status=0
    if (( awake_holder_control )); then
        unit=$(systemctl show systemd-suspend.service -p ExecStartPre --value)
        re=' (/nix/store/[^ ;]+-denali-fullio-suspend\.py) prepare keke (/nix/store/[^ ;]+/bin/pw-dump) '
        [[ $unit =~ $re && -r ${snapshot%/*}/denali-lpass-awake-control.py ]] || {
            echo 'Cannot identify the deployed FullIO guard and control script.' >&2; exit 2;
        }
        helper=${BASH_REMATCH[1]} dump=${BASH_REMATCH[2]}
        [[ $(systemctl show systemd-suspend.service -p ActiveState --value) == inactive ]] || exit 2
        # Stack traces identify the callers of *observed* usage changes,
        # not the owners of references already present when tracing begins.
        printf '%s\n' 'stacktrace if name == "6b00000.codec" || name == "6d44000.codec"' \
            >"$instance/events/rpm/rpm_usage/trigger"
        printf 'Checking for other audio streams before a guarded idle-holder cycle; no suspend.\n'
        printf '1\n' >"$instance/tracing_on"
        python3 "${snapshot%/*}/denali-lpass-awake-control.py" "$helper" "$dump" --attended \
            --trace-marker "$instance/trace_marker" >"$output/observations.jsonl" || control_status=$?
    else
        printf '1\n' >"$instance/tracing_on"
        printf 'Awake trace ready for 45 s. Use audio normally; do not suspend. Enter saves early.\n'
        read -r -t 45 _ || :
    fi
    printf '0\n' >"$instance/tracing_on"
    cat "$instance/trace" >"$output/trace.txt"
    grep -hE 'overrun:|dropped events:' "$instance"/per_cpu/cpu*/stats >"$output/loss.txt"
    awk -v suffix="_$name" '$1 ~ (suffix "$")' "$root/kprobe_profile" >"$output/kprobe-profile.txt"
    if [[ $(</sys/power/suspend_stats/success) != "$success_before" ||
          $(</sys/power/suspend_stats/fail) != "$fail_before" ]] || grep -Fq 'machine_suspend[' "$output/trace.txt"; then
        echo 'Unexpected PM cycle; do not use as an awake control.' >&2
        exit 1
    fi
    printf 'Awake trace saved; suspend counters unchanged (%s/%s), holder control status=%d.\n' "$success_before" "$fail_before" "$control_status"
    exit "$control_status"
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
    printf 'arc_active=%s\n' "$arc_active"
    printf 'gpu_stop=%s\n' "$gpu_stop"
    printf 'xo_addr=%s\n' "${xo_addr:-disabled}"
    printf 'lpass_clocks=%s\n' "$lpass_clocks"
    printf 'lpass_rpmh=%s\n' "$lpass_rpmh"
    printf 'panel_rail=%s\n' "$panel_rail"
    printf 'active_rails=%s\n' "$active_rails"
    printf 'wcn_power=%s\n' "$wcn_power"
} >"$output/session.txt"
printf '1\n' >"$instance/tracing_on"
if [[ $request == --request-after-auth ]]; then
    before_success=$(</sys/power/suspend_stats/success)
    before_fail=$(</sys/power/suspend_stats/fail)
    [[ " $(</sys/power/mem_sleep) " == *" [$mode] "* ]] || { echo 'Selected mode changed; no suspend requested.' >&2; exit 2; }
    printf 'Trace armed for %s. Requesting one cycle now.\n' "$mode"
    systemctl --no-block suspend
elif [[ $request == --passive-once ]]; then
    before_success=$(</sys/power/suspend_stats/success)
    before_fail=$(</sys/power/suspend_stats/fail)
    printf 'Trace armed for %s. Waiting for one manually initiated suspend.\n' "$mode"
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
if [[ $request == --request-after-auth || $request == --passive-once ]]; then
    # A manually initiated cycle need not have a surviving SSH terminal.
    counter_and_service_settled=0
    # Bash SECONDS on the target consumed the deadline during a valid deep
    # sleep. Bound awake polling time instead (CLOCK_MONOTONIC stops in suspend).
    awake_seconds() { python3 -c 'import time; print(time.monotonic_ns() // 10**9)'; }
    budget=120
    if [[ $request == --passive-once ]]; then budget=300; fi
    deadline=$(( $(awake_seconds) + budget ))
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
if (( lpass_clocks )); then
    clock_counts "${lpass_names[@]}" >"$output/lpass-after.txt"
fi
if (( xo_votes )); then
    clock_counts bi_tcxo bi_tcxo_ao >"$output/xo-after.txt"
fi
if (( rpmh_votes )); then
    cat /sys/kernel/debug/interconnect/interconnect_summary >"$output/icc-after.txt"
fi
if (( wsa_votes || psci_system || adsp_glink || rpmh_votes || gpu_stop || xo_votes || lpass_clocks || panel_rail || active_rails || wcn_power )); then
    for stats in "$instance"/per_cpu/cpu*/stats; do
        [[ -r $stats ]] || continue
        printf '\n--- %s ---\n' "$stats"
        cat "$stats"
    done >"$output/trace-buffer-stats.txt"
    if (( wsa_votes || rpmh_votes || gpu_stop || psci_result || wcn_power )) && [[ -r $root/kprobe_profile ]]; then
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
