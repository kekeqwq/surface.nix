#!/usr/bin/env bash
# Installed-kernel smoke test. The default uses RAM; --usb writes an empty test disk.
set -euo pipefail
die() { echo "$*" >&2; exit 2; }
[[ $EUID == 0 ]] || die 'Run as root.'
usb=
if (($#)); then
    [[ $# == 2 && $1 == --usb && $2 == /dev/disk/by-id/usb-* && $2 != *-part[0-9]* ]] \
        || die 'Usage: denali-zfs-smoke.sh [--usb /dev/disk/by-id/usb-…]'
    usb=$2
fi
[[ $(findmnt -nro FSTYPE --target /dev/shm) == tmpfs ]] || { echo '/dev/shm is not tmpfs' >&2; exit 2; }
work=$(mktemp -d /dev/shm/denali-zfs.XXXXXXXX)
pool=denali_smoke_${work##*.}
vdev=$work/vdev
mounts=$work/mounts
owns_pool=0
cleanup() {
    local err=$?
    if ((owns_pool)) && zpool list -H -o name "$pool" >/dev/null 2>&1; then
        if ! zpool export "$pool"; then
            echo "Could not export $pool; retained $work" >&2
            return 1
        fi
    fi
    rm -rf -- "$work"
    return "$err"
}
trap cleanup EXIT
umask 077
zpool list -H -o name "$pool" >/dev/null 2>&1 && { echo 'Pool already exists' >&2; exit 2; }
zfs version
mkdir "$mounts"
force=()
if [[ -n $usb ]]; then
    disk=$(readlink -e -- "$usb") || die 'USB ID absent'
    [[ -b $disk && $(lsblk -dnro TYPE,TRAN -- "$disk") == 'disk usb' ]] || die 'Not a USB disk'
    [[ $(lsblk -nrpo NAME -- "$disk") == "$disk" ]] || die 'USB disk has partitions or holders'
    [[ -z $(lsblk -nro FSTYPE,MOUNTPOINTS -- "$disk" | tr -d '[:space:]') ]] \
        || die 'USB disk has a filesystem or is in use'
    shopt -s nullglob
    holders=("/sys/class/block/${disk##*/}/holders/"*)
    ((${#holders[@]} == 0)) || die 'USB disk has active holders'
    sigs=$(wipefs --noheadings --output TYPE -- "$disk")
    [[ -z $sigs || -z $(grep -Ev '^(gpt|PMBR|dos)$' <<<"$sigs") ]] \
        || die "USB disk has non-partition-table signatures: $sigs"
    [[ $(readlink -e -- "$usb") == "$disk" ]] || die 'USB identity changed'
    printf 'Using explicitly authorized, unmounted USB: %s -> %s\n' "$usb" "$disk"
    vdev=$usb
    force=(-f)
else
    truncate -s 384M -- "$vdev"
    [[ -f $vdev && ! -L $vdev ]]
fi
owns_pool=1
zpool create "${force[@]}" -o cachefile=none -R "$mounts" -O mountpoint=/pool "$pool" "$vdev"
if [[ -n $usb ]]; then
    udevadm settle
    vdev=$usb-part1
    [[ $(readlink -e -- "$usb") == "$disk" && -b $vdev ]] || die 'ZFS data partition not found'
    [[ $(lsblk -dnro PKNAME -- "$(readlink -e -- "$vdev")") == "${disk##*/}" ]] \
        || die 'ZFS data partition parent changed'
fi
zfs create "$pool/ordinary"
printf 'ordinary test data\n' > "$mounts/pool/ordinary/sample"
password="$(< /proc/sys/kernel/random/uuid)"
printf '%s\n%s\n' "$password" "$password" | zfs create -o encryption=on \
    -o keyformat=passphrase -o keylocation=prompt -o canmount=noauto "$pool/private"
zfs mount "$pool/private"
printf 'private test data\n' > "$mounts/pool/private/sample"
zpool export "$pool"
zpool import -N -o cachefile=none -R "$mounts" -d "$vdev" "$pool"
[[ $(zfs get -H -o value keystatus "$pool/private") == unavailable ]]
if zfs mount "$pool/private"; then echo 'Locked dataset was mountable' >&2; exit 1; fi
zfs mount "$pool/ordinary"
grep -Fx 'ordinary test data' "$mounts/pool/ordinary/sample"
if printf 'incorrect-test-value\n' | zfs load-key "$pool/private"; then
    echo 'Wrong password was accepted' >&2; exit 1
fi
[[ $(zfs get -H -o value keystatus "$pool/private") == unavailable ]]
printf '%s\n' "$password" | zfs load-key "$pool/private"
unset password
zfs mount "$pool/private"
grep -Fx 'private test data' "$mounts/pool/private/sample"
zfs unmount "$pool/private"
zfs unload-key "$pool/private"
[[ $(zfs get -H -o value keystatus "$pool/private") == unavailable ]]
if zfs mount "$pool/private"; then echo 'Relocked dataset was mountable' >&2; exit 1; fi
zpool status -x "$pool"
zpool export "$pool"
printf 'PASS: pool import and independent passphrase unlock/relock (%s; %s)\n' "$pool" "${usb:-RAM}"
