# Local Denali installation media

The `surface-live` development shell uses this repository's `flake.lock` for
its tools. Build the non-private AArch64 Linux base on a native AArch64 Linux
machine; the final remaster can also run on a Mac using `--base-iso`. Provide
one official MSI explicitly. Do not place the MSI, extracted firmware, or
output image in the source tree or Nix store. No disk is written by `build.py`.

## ZFS-capable installation and rescue Live (2026-11-29)

Use `.#surface-live-iso`, the only current Live output. It keeps `kekedepoly`
and `tmux`, and uses the installed system's mainline pin and base Kconfig
with the `7.4.0-rc4-Surface-Live` ABI and ISO9660/SquashFS modules. The
older Next24 and separate enrollment-only variants have been retired.
The mainline pin is still `b6a9fa34…`: the official tag recheck
returned `v7.3`, `v7.4-rc4` and `next-20261127` (`7922eb28…`). Retain the
RC that compiled the OpenZFS PR; the tested Next24 integration snapshot
failed the SPL `proc_ops` probe. OpenZFS is not auto-imported and does not
ask for dataset keys in Live.

```sh
nix build --no-link --max-jobs 1 --cores 4 .#checks.aarch64-linux.surface-live-zfs-recovery
base=$(nix build --no-link --print-out-paths --max-jobs 1 --cores 4 .#surface-live-iso)
nix develop .#surface-live -c python3 build.py \
  --base-iso "$base/iso/nixos-surface-live-aarch64.iso" \
  --msi /private/path/to/official.msi --out /private/path/to/surface-live-zfs.iso
```

The historical native rescue build at `7c70be7` (before the output names were consolidated) verified the SPL/ZFS signature sidecars and
module dependency, and the private remaster preserved the checked UKI and
Live squashfs. The official MSI was the same `26.094.41119.0` input below.
The verified output was 1,777,205,248 bytes, SHA-256
`5b8cd91c44ada828e0205281ac3a27f5b7ca9cf889d3f20272eee743e7160b62`.
The full written USB range and the owner's local Downloads copy matched
that hash. This is not yet a physical Live boot or ZFS module-load result.
Before formatting any target, boot this USB and run `modprobe zfs` and
`zfs version` on the hardware. Use `tmux new-session -s surface-install` for
long builds, with Bash `pipefail` if copying output to a log. Keep key
registration and passphrase entry on the local console and out of logs.

## Enrollment-only Live and isolated ZFS experiment (2026-11-29)

The existing enrollment-only Live is a recovery path, not a prerequisite
for ZFS qualification. It uses the Next24 source and Denali patches,
requests full OLED backlight, loads a 24×48 Terminus-derived TTY font after
boot (16×32 in early fbcon), and includes LVM utilities. No new ZFS Live
profile or private ISO is required.

On the local root console, first use `fdisk /dev/nvme0n1`, then `g` and `w`
**only on a disk you intend to erase**. With that empty GPT and one FIDO2 key
connected, run `kekedepoly --regkeys /dev/nvme0n1`. It creates an 889 MiB
FAT EFI partition plus a LUKS2 partition using the remainder. Set an
independent recovery passphrase, touch the Key during enrollment, and
use the recovery passphrase once more to leave `/dev/mapper/cryptroot`
open. Nothing is mounted and no root filesystem or system is installed.
Use a disposable target for acceptance. The archived r4 is unchanged.

The 2026-11-29 kernel.org recheck returned mainline `v7.3`, `v7.4-rc4`
and `next-20261127` (`7922eb28…`). This enrollment-only change keeps the
already USB-booted Next24 Live pin and patch stack; it does not depend on
new kernel changes or add ZFS to the recovery image.

The native ARM64 configuration check and build passed at `f255c7e`.
For this image, run `nix build --no-link --print-out-paths --max-jobs 1 --cores 4 .#surface-live-iso`
then `nix develop .#surface-live -c python3 build.py --base-iso /path/to/base.iso --msi /path/to/official.msi --out /private/path/to/new.iso`.
The official `26.094.41119.0` MSI SHA-256 was
`8b299016027a4a87f50cf168f69ca1fb8dedc9a0612fcd6cff89b9bc64135ec2`.
The verified private image was 1,679,622,144 bytes, SHA-256
`2539b66caece4faee036a20cc26063a51a41b64e2209c4b5f1da0cab089f694c`,
matching the complete USB readback and the owner's local download copy.
The mock tests checked GPT gating and the exact enroll/open order; an
AArch64 sparse test image checked GPT geometry and a RAM-only LUKS2 image
checked recovery passphrase acceptance and rejection. Physical USB boot
and FIDO2 enrollment with this image are not yet verified.

Build OpenZFS against the installed mainline kernel on native AArch64:

```sh
nix build --no-link --print-out-paths --max-jobs 1 --cores 4 .#surface-mainline-zfs
```

This uses the exact mainline daily derivation, pinned to official v7.4-rc4
commit `b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f`, and
[OpenZFS #19507](https://github.com/openzfs/zfs/pull/19507) at
`0d51cb602628f56d28c2bf4518cfdd1b5799fa37` with the source hash in
[`pkgs/openzfs-mainline.nix`](../pkgs/openzfs-mainline.nix). Its `META` still
lists Linux 7.3 as maximum. `nixosModules.denali-zfs-mainline` only provides
the module and userspace for that exact kernel. No ZFS service, initrd or
automatic pool import, or automatic key loading is configured.

On the installed mainline system verify `modprobe zfs`, `zfs version`, and
module vermagic. Identify a **second**, disposable USB by stable device ID
and cross-check its parent against the recovery stick, the internal NVMe,
mounted devices and active holders. Explicitly confirm that exact
local target before writing anything. Create one uniquely named test pool
without a persistent import cache; restrict imports to the designated
scratch device and that pool. Verify ordinary dataset write/read and
export/import first. Only after that passes, test a password-only encrypted
dataset in the same pool: export/reimport without loading keys, confirm the
ordinary dataset works and the private dataset stays locked, reject an
incorrect password, unlock manually with the correct password, verify the
data, then unmount, unload the key and confirm access is denied again.
The plain USB test does not qualify outer LUKS or a bootable ZFS root. Do not
import the Deck pools or write the installed Surface disk. If compile, load
or basic pool tests fail, record the first failure and keep the ordinary
Live/LUKS path, rather than downgrading the Surface kernel.

**Next24 result:** the AArch64 Live kernel built. After adapting the older
nixpkgs substitutions to this OpenZFS source layout, `configure` completed
but its `proc_ops` probe returned `no`. Next24 has `struct proc_ops`, but
not the `.proc_read`/`.proc_write` members used by the probe. The fallback
passes `struct file_operations` to `proc_create_data()`, which expects
`struct proc_ops`, and compilation stops at `spl-kstat.c:694`. Other SPL
users also still initialize `.proc_read`. This is distinct from the
packaging errors and is not fixed by forcing the probe result. PR #19507
was still open at the same revision. No ZFS module, experiment ISO, or
scratch-USB test was produced by that run.

**Installed mainline result:** the signed SPL and ZFS modules built against
and loaded on the running `7.4.0-rc4-Surface`. `zfs version` reported matching
`2.4.99-1` kernel and userspace. The RAM-only pool check
[`tests/denali-zfs-smoke.sh`](../tests/denali-zfs-smoke.sh) (without arguments) passed
ordinary data readback after export/import, default encryption lock, bad
password rejection, independent password unlock, encrypted data readback,
and unmount/relock. The RAM test passed without touching a physical disk.
After the owner cleared and authorized the disposable Cruzer Force USB,
`tests/denali-zfs-smoke.sh --usb /dev/disk/by-id/usb-…` ran the same
checks on its raw USB partition. The pool reimported from the verified USB
partition only, both datasets had the expected readback, `zpool status -x`
reported healthy, and the final export completed (`zfs-usb-exit:0`). The
temporary pool remains exported; the system disk stayed LUKS2/Btrfs. This
exercises native ZFS encryption but not ZFS root boot or an outer LUKS
mapping around the ZFS pool.

**Daily mainline migration:** retain the deployed Next24 kernel and recovery
medium until the candidate passes. The existing daily kernel patch queue was
checked in order on v7.4-rc4 (zero fuzz): the one remaining conflict was
`fullio/soundwire-transport.patch`, with seven rejected hunks in the Qualcomm
controller. The pinned upstream dependency series in
`pkgs/mainline-soundwire-backports.nix` reproduces the affected Next24
controller, stream implementation and binding byte for byte before the
local FullIO transport is applied. The native candidate build remains a
separate gate; do not substitute an unprotected audio path. Promote
only after native daily build and boot, input/display/network and deep
suspend checks, and protected FullIO at 0 dB / GainStep 30 plus independent
MicArray. Then move the mainline pin from RC to 7.4 final; replace the pinned
OpenZFS PR with a release once it officially supports 7.4 and passes the
same isolated media checks. No ZFS root or storage migration is implied.

## Baseline selection (2026-11-25)

Both official kernel.org tag queries succeeded. The latest reported mainline
RC was v7.4-rc4 (`a4d7daea…`, tag object), formal v7.3 was `091b0638…`, and
the latest reported integration tag was next-20261124 (`ecfab21e…`, peeled
`3dd8c790…`). Retain the current next pin and Denali patch stack for this
image: the other tags were already compared for the
[Next24 baseline](denali-next24-baseline.md), and there is no newer candidate
in this query to justify changing the tested Surface boot/driver baseline.

The 2026-11-26 recheck found the same formal and RC tags and
`next-20261125` (tag `47588e4c…`, peeled `94370469…`). The earlier
[Next25 source comparison](fullio-audio-acceptance.md) found the relevant
audio paths unchanged. This refresh keeps the already tested Next24
`fetchgit` pin and introduces no kernel or patch-stack change for Live.
The ISO derivation includes only its two inspection scripts, so edits to
unrelated FullIO tools no longer invalidate it.

The Live environment uses the text installer kernel/configuration; the
installed `flakes#surface` selects the Niri desktop and protected FullIO
configuration separately. The Live `system.stateVersion` is 26.11 for the
locked 26.11 release; this does not change the installed host's state version.

## Local build verification (2026-11-25)

The native AArch64 base and local private remaster passed inspection. The
examined private artifact had SHA-256
`40f93873f47f6d9b63a6125025e6a8a3752194d3aadbd8f6e237a2069aad4528`.
The base and remaster had the same EFI partition digest, Denali ARM64 zboot
UKI, and Live squashfs; the embedded three-file firmware payload matched the
hardware-tested MSI. No USB was written. Do not treat verified ISO contents
as a USB boot or an acceptance test of a freshly installed instance.

On 2026-11-26 the refreshed private image was written to USB and the
entire image range read back byte-for-byte (SHA-256
`0e53bdba6bb1ee7a5e612bd07584c8aa3966538ff2478cdd069897f0577b40d6`).
The owner later reached the boot menu on the Denali OLED, but selecting
Live left a black screen and did not expose a usable TTY. **This image
is not a verified bootable baseline.** The menu, ISO/ESP inspection and
USB readback do not distinguish early kernel failure, Live root mount
failure and display/console handoff failure. On the next image, retain a
visible boot log and verify the real device reaches a legible local TTY
with working input and the Live root mounted before attempting any disk
installation. Keep the failure investigation separate from the installed
system and do not repartition the internal disk to test it. Keep subsequent
private candidates outside Git, the Nix store, and iCloud while testing.
Archive a copy in the owner's iCloud only after the owner confirms real
USB boot and use of the Live TTY. The failed candidate is not a baseline.

### Live root mount fix

The old Live configuration evaluated `/nix/.ro-store` with `loop,threads=multi`.
The actual Next24 Live kernel build config has `SQUASHFS_COMPILE_DECOMP_SINGLE=y`
and no `SQUASHFS_CHOICE_DECOMP_BY_MOUNT`; its `squashfs_parse_param_threads_str()`
rejects `multi` with `EINVAL`. This is a concrete blocker for reaching stage 2,
independent of whether there is a second display problem. Keep the same
kernel and override the Live read-only store mount to use its compiled
SquashFS default, leaving ISO discovery and overlay unchanged. The native
configuration gate checks the effective mount flags, `SURFACE_LIVE` label,
and visible stage-1 status; an initial sub-option override that still left
`threads=multi` was rejected by the gate before packaging.

### Denali USB boot qualification

The Wi-Fi/HHKB candidate (`c7dbb7a`, 1,679,294,464 bytes, private ISO SHA-256
`05bbdeb12d62583c3114564b897c456ccc806034d9df1bf598d0c403b8825b73`)
passed a complete post-write USB readback. The owner booted it and used
the local text console; the running system showed the USB-backed ISO9660,
SquashFS and overlay mounts, HHKB enabled, Wi-Fi connected under
NetworkManager, and working Live-only root SSH. Both Git repositories
were reachable and all three embedded firmware hashes matched. The
internal NVMe was not mounted or modified. The prior run had USB disconnect
before SquashFS I/O errors; with USB left attached, the repeat boot had
no matching kernel faults. Keep the stick connected throughout use and
remove it only after shutdown (or select the installed system at reboot).

The booted medium's full hash differed from the preboot image; the same
new hash was observed locally on Surface and in a separate readback to
Mac. Do not archive that disk dump as the original ISO. This qualifies
Live boot and network/install-tool availability; LUKS enrollment and
first boot from a blank-disk installation have not been performed.

### Private r4 remaster for a fresh install

To add only the local fresh-install enrollment script to the verified r4,
run on the Mac; use new output paths outside the repo and Nix store:

```sh
nix shell \
  github:NixOS/nixpkgs/5e50e88b70dff025f88e08f2b56de55137a13fe3#xorriso \
  github:NixOS/nixpkgs/5e50e88b70dff025f88e08f2b56de55137a13fe3#mtools \
  -c python3 scripts/remaster-live-enrollment.py \
  --r4 /private/path/to/original-r4.iso --out /private/path/to/r4-fresh-key.iso
```

The remaster tool accepts only the recorded original r4 SHA-256 above and
checks that the ESP, loader, UKI, SquashFS and three firmware files are
unchanged. The first Mac remaster had SHA-256
`5e579db768902e40c6593a44c23414dfbe487c7dac9ffcc6034c8a7d9e1bdd48`.
This is an image-structure check, not a USB boot qualification. Do not
replace the archived r4 image with this remaster.

On the Live console, run `sudo bash /iso/surface-install/enroll-key.sh`
only when the target data is backed up or disposable. It checks the internal
Samsung NVMe and asks for explicit confirmation before replacing GPT, the ESP
and LUKS2. It does not reuse an old LUKS header, passphrase, key registration
or filesystem, and does not perform a whole-drive secure erase. The new
recovery passphrase is entered only on the local console. The script stops
with the new `cryptroot` mapping open; Btrfs and the normal GitHub-based
NixOS install follow separately.
