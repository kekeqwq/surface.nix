#!/usr/bin/env bash
# One awake clock-trace positive control, with no suspend or direct DSP commands.
set -euo pipefail
umask 077
[[ $EUID == 0 && $# == 1 && -t 0 ]]
[[ $(uname -r) == 7.4.0-rc4-Surface-ACWake ]]
[[ $(systemctl show systemd-suspend.service -p ActiveState --value) == inactive ]]
unit=$(systemctl show systemd-suspend.service -p ExecStartPre --value)
re=' (/nix/store/[^ ;]+-denali-fullio-suspend\.py) prepare keke (/nix/store/[^ ;]+/bin/pw-dump) '
[[ $unit =~ $re ]]
helper=${BASH_REMATCH[1]} dump=${BASH_REMATCH[2]}
root=/sys/kernel/tracing/instances
out=$(mktemp -d /var/log/denali-lpass-awake.XXXXXXXX)
i=$root/denali_lpass_awake_$$
mkdir "$i"
cleanup() {
    local rc=$?
    trap - EXIT
    echo 0 > "$i/tracing_on" || rc=1
    cp "$i/trace" "$out/trace.txt" || rc=1
    grep -H -E 'overrun:|dropped events:' "$i"/per_cpu/cpu*/stats > "$out/loss.txt" || rc=1
    rmdir "$i" || rc=1
    printf 'Saved %s (rc=%s)\n' "$out" "$rc"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
printf '0\n' > "$i/tracing_on"
printf 'boot\n' > "$i/trace_clock"
printf '128\n' > "$i/buffer_size_kb"
clks='name == "LPASS_CLK_ID_TX_CORE_MCLK" || name == "LPASS_CLK_ID_RX_CORE_TX_MCLK" || name == "LPASS_CLK_ID_WSA_CORE_TX_MCLK" || name == "LPASS_CLK_ID_WSA2_CORE_TX_MCLK" || name == "LPASS_HW_MACRO" || name == "LPASS_HW_DCODEC" || name == "fsgen"'
for op in prepare unprepare enable disable; do
    f=$i/events/clk/clk_${op}_complete
    printf '%s\n' "$clks" > "$f/filter"
    echo 1 > "$f/enable"
done
f=$i/events/rpm/rpm_status
printf '%s\n' 'name == "6d44000.codec" || name == "6b00000.codec"' > "$f/filter"
echo 1 > "$f/enable"
echo 1 > "$i/tracing_on"
echo denali_awake_lpass_control > "$i/trace_marker"
python3 "$1" "$helper" "$dump" --attended | tee "$out/observations.jsonl"
