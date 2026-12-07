#!/usr/bin/env bash
# Attend a short awake-only PMIC header capture; no payload, no sleep request,
# no wake routing changes. Arguments are AArch64 C ABI, not interior offsets.
set -euo pipefail
umask 077
export PATH=/run/current-system/sw/bin
[[ $# == 1 && $1 == --awake && $EUID == 0 && $(uname -rm) == '7.4.0-rc4-Surface aarch64' ]] || exit 2
printf '%s  %s\n' \
  658eecba16fdf325c4cde697650044035b89d6885f1fca2eccbce512e7722568 /sys/kernel/notes \
  27ac7f180ddb4cddc9739355528912fed74018e7530d55d53d8d155aca44fbfd /sys/module/pmic_glink/notes/.note.gnu.build-id | sha256sum -c --status
[[ $(</sys/class/power_supply/ADP1/online) == 1 ]]
base=/sys/power/suspend_stats
stats() { printf '%s:%s\n' "$(<"$base/success")" "$(<"$base/fail")"; }
before=$(stats)
root=/sys/kernel/tracing
group=denali_pmic_header_$$
i=$root/instances/$group
out=$(mktemp -d /var/log/denali-pmic-header.XXXXXXXX)
registered=0
mkdir "$i"
cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    echo 0 > "$i/tracing_on" || rc=1
    cp "$i/trace" "$out/events" || rc=1
    grep -H -E 'overrun:|dropped events:' "$i"/per_cpu/cpu*/stats > "$out/losses" || rc=1
    rmdir "$i" || rc=1
    if (( registered )); then printf '%s\n' "-:$group/header" >> "$root/kprobe_events" || rc=1; fi
    [[ $(stats) == "$before" ]] || rc=1
    printf 'Private archive: %s\n' "$out" >&2
    # Emit only the small whitelist of battery/UCSI header fields. Retain the
    # unmodified ring and loss counters in the private root archive.
    awk -F: '$NF+0!=0 {bad=1} END {exit bad || !NR}' "$out/losses" || rc=1
    awk '/ header: / {sub(/^.* header: /, ""); print} /entries-in-buffer\/entries-written/ { print }' "$out/events" || rc=1
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 143' HUP TERM
trap 'exit 130' INT
echo 0 > "$i/tracing_on"
echo 64 > "$i/buffer_size_kb"
# Kernel kprobe fetches use nofault accesses. The filter rejects traffic
# shorter than struct pmic_glink_hdr; never fetch payload or a client pointer.
printf 'p:%s/header pmic_glink:pmic_glink_rpmsg_callback len=$arg3:s32 owner=+0($arg2):u32 type=+4($arg2):u32 opcode=+8($arg2):x32\n' "$group" >> "$root/kprobe_events"
registered=1
printf '%s\n' 'len >= 12 && (owner == 32778 || owner == 32779)' > "$i/events/$group/header/filter"
echo 1 > "$i/events/$group/header/enable"
echo 1 > "$i/tracing_on"
timeout 4 head -1 /sys/class/power_supply/qcom-battmgr-bat/status >&2
printf '%s\n' '现在保持 Surface 清醒，拔下磁吸，等约 5 秒再接回；不合盖，不挂起。采样将在 20 秒后结束。' >&2
sleep 20
timeout 4 head -1 /sys/class/power_supply/qcom-battmgr-bat/status >&2
