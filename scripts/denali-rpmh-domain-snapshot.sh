#!/usr/bin/env bash
# Read the Linux genpd view only; no register accesses, writes, or suspend.
set -euo pipefail
export PATH=/run/current-system/sw/bin:/run/wrappers/bin
root=/sys/kernel/debug/pm_genpd
if (( EUID != 0 )) || [[ ! -r $root/pm_genpd_summary ]]; then
    echo 'Run as root with the existing genpd debugfs mounted.' >&2
    exit 1
fi
case $(uname -r) in
    7.4.0-rc4-Surface-ACWake|7.4.0-rc4-Surface-ACWake-GMU) ;;
    *) echo 'Unexpected kernel; recheck the X1E80100 provider layout.' >&2; exit 1 ;;
esac
read_file() {
    local f=$1
    printf '\n--- %s ---\n' "$f"
    if [[ -r $f ]]; then
        cat "$f" || printf '[read failed]\n'
    else
        printf '[not exposed]\n'
    fi
}
printf 'domain snapshot: awake; genpd software state, not final RPMh votes\n'
date -Is
uname -r
readlink -f /run/current-system
for f in /proc/sys/kernel/random/boot_id /sys/power/mem_sleep /sys/power/suspend_stats/{success,fail} \
    /sys/bus/platform/devices/17500000.rsc:power-controller/state_synced; do
    read_file "$f"
done
read_file "$root/pm_genpd_summary"
# Names from drivers/pmdomain/qcom/rpmhpd.c:x1e80100_rpmhpds.
for domain in cx cx_ao ebi gfx gmxc lcx lmx mmcx mmcx_ao mx mx_ao mxc nsp; do
    for item in current_state perf_state devices sub_domains; do
        read_file "$root/$domain/$item"
    done
done
for f in /sys/power/suspend_stats/{success,fail}; do read_file "$f"; done
