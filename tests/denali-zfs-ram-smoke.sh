#!/usr/bin/env bash
# Installed-kernel smoke test. Never takes a block device or reads passwords.
set -euo pipefail
[[ $# == 0 && $EUID == 0 ]] || { echo 'Run as root without arguments.' >&2; exit 2; }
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
truncate -s 384M -- "$vdev"
[[ -f $vdev && ! -L $vdev ]]
mkdir "$mounts"
owns_pool=1
zpool create -o cachefile=none -R "$mounts" -O mountpoint=/pool "$pool" "$vdev"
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
zpool export "$pool"
echo 'PASS: RAM-only pool import and independent passphrase unlock/relock'
