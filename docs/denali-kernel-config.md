# Denali OLED kernel configuration audit

## Reproduce the rc4 daily configuration (2026-12-16)

The source pin is Linux `b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f`,
with the daily patch stack and the compiler from the locked
`daily-kernel-nixpkgs` input. Use the repository, not a config copied from
another machine. Run on AArch64 Linux, on external power:

```sh
nix build --no-link -L --max-jobs 1 --cores 2 .#checks.aarch64-linux.denali-mainline-patch-stack
nix build --no-link -L --max-jobs 1 --cores 2 --print-out-paths .#checks.aarch64-linux.denali-mainline-kconfig
```

The second check runs the normal patched kernel's manual configuration
phase, then `listnewconfig` on the **input**. Removing `AF_UNIX_OOB`
must make the outstanding question visible. Finally it checks the complete
resolved config, not just individual drivers. Its output is a text file,
not a kernel. No MSI, previous installation, private receipt or device
access is required. Expected SHA-256:

- [Input](../pkgs/config-denali-mainline.aarch64): `0fbe8fb9f50fa9b97d30fe15cebaf92892491c387ae0630e7c9ef101da07352d`.
- Resolved rc4 config: `65f5e1fc40801e1023e21130e8679c96dd8fbbefd54a587ec900d6009297ff2e`
  (also verified against Gen 52's embedded and kernel development configs).

The first native PS883x control object built, but Kconfig prompted 17 times
and reported EOF on noninteractive stdin. The old seed
`8353b827fcc8a31b7e463bef2e80a056dc0cf05167821297311b26d02be013ac`
had the wrong ASIX symbol for rc4. The seed now records the actual
`USB_NET_AX88179_178A=m`, `AF_UNIX_OOB=y`, `RAID6_PQ_BENCHMARK=y`
and 14 disabled choices. These were already the resolved settings, not
new features or fixes for power draw. The inactive cutoff seed stays
identical except for its own module option. A changed derivation still
requires a coherent rebuild, not reuse of old external modules. For any
intentional config/toolchain change, review the resolved diff before
updating the digest.

## Gen 54 deployment (2026-12-16)

The formal host at `flakes` `8aedf280c84cfeb1af0bad1232689a72e3083ef4`
locks `surface.nix` `5b06739c11c57408cb43ade98070aedca17ee3ac`.
On the non-5G OLED, the [patch stack](denali-platform-qualification.md#补丁栈复现2026-12-16)
and explicit Kconfig answers are in the daily build. No kernel version,
OpenZFS pin, storage, authentication or wake policy change. No experimental
pen, Iris, PS883x, extra GMU or VBUS changes. Use the regular host repository
and its private [MSI staging](local-live-build.md), not old kernel objects:

```sh
cd ~/Repos/flakes
nix build --no-link --print-out-paths -L --max-jobs 1 --cores 2 \
  .#nixosConfigurations.surface.config.system.build.toplevel \
  .#checks.aarch64-linux.surface-boundaries
# Only after checking ESP headroom, booted generation retention and fallback:
sudo -n nixos-rebuild switch --flake .#surface
```

The native build and host checks passed. The kernel build had no outstanding
Kconfig prompts or fuzzy hunks. The config, auto.conf, Module.symvers, release,
System.map, final DTB and kernel parameters matched Gen 52/53. The raw Image
did **not** have the same SHA-256. Only two ranges differed: the 20-byte GNU
build ID (validate the note at `__start_notes`) and the 477-byte generated
X.509 certificate (`__module_cert_start` to `__module_cert_end`). Compute
offsets from `_text` in each System.map. With just those ranges zeroed in
memory both hash to `fc89c9bd431381c56dd7dc70b7ea40fc4ebbcacbfb3ce48a56b0079f8bf64055`.
This is a diagnostic comparison, not an integrity check for boot. Gen 54:

| Payload | SHA-256 |
| --- | --- |
| Image | `772616fafa0b127ea9120f83d33dc8a6e566c801241de60158658e04bc8931b6` |
| surface-boot/linux (zboot; expands to Image and zero padding) | `2a886cbefaffa65ead517fd2ef5226bf5c34558a58509fcd64dd2bf305c11b9b` |
| surface-boot/dtb | `587d1a856358e562c262141da016bcf0cf2d0bb1c01c1eee363b83065e08c379` |
| surface-boot/initrd (public portion) | `79d3a81dbff78535f2ddffc11cf11e84a7a930a8d4cba44dc7613a95ccb2f982` |

Following symlinks in both module trees gave 1,763 matching paths. All
1,760 in-tree compressed modules and native touch were byte-identical.
SPL and ZFS differ in appended signatures, build IDs and kernel development
store-path strings in .rodata, not code. Offline OpenSSL CMS verification
against the corresponding .ko.cer succeeded for all three external modules.
This does **not** establish kernel trust. The running Gen 52 modules show
taint E. The zboot builds do not inject the aggregate modules.cer, signing
is not enforced and Secure Boot is disabled. OpenZFS still warns that Linux
7.4 is experimental. Do not use this comparison to relax any of those checks.

At 23:58 UTC+8 the switch exited 0. The normal installer verified the new
private UKI; separate readback matched the kernel, DTB, initrd prefix, uname
and generation init for all three entries. Gen 54 default, Gen 53 and
booted Gen 52 UKIs unchanged, 579 MiB free. ZFS online, root/nix/home still
mounted, no failed system/user units. The attached USB's ISO EFI executable
was x86-64; do not assume that it is the archived Surface rescue image.
**Not rebooted or sleep-qualified.** The next new generation would evict
the last booted entry at limit three. Keep it until [attended acceptance](../TODO.md).

## Historical pruning baseline (next-20261120)

The following dependency review and timing predate the current ZFS
installation. They are **not** instructions to install a test boot entry,
replace an input or reproduce the old filesystem layout.

`pkgs/config-denali-mainline.aarch64` targets the **native Surface test desktop** in
`nixosConfigurations.surface`. It is not a general arm64 distro configuration.
The benchmark is a full compile on the Surface, not an incremental Kbuild run.

## Scope and retained dependencies

The review used the evaluated host (including initrd requests, filesystem and
service options), the enabled nodes in the Denali OLED DT, and Kconfig/module
dependencies. The previous running module list can confirm device bindings but
is not a keep list. The resolved config **after the touch patch queue** is what
counts; an `olddefconfig` run on unpatched upstream loses `SPI_HID_OF`.

| Feature | Kernel choice |
| --- | --- |
| ARM64 zboot UKI, NVMe, ext4 root, VFAT ESP | Retain EFI, partitions and native storage, and a strict initrd module closure. Generic initrd suggestions are disabled for Denali, not missing-module checks. |
| Niri, early Plymouth, GPU tests | Keep MSM/DPU/Adreno, eDP, Samsung ATNA panel, DP PHY, simpledrm, console and debugfs/CRC. Remove unrelated DRM controllers and panels. |
| Denali dependencies | Keep RPMh, SCM, SMMU, GLINK, GPI, PHY, TLMM, QFPROM, SDAM, PMIC power key/RTC, thermal/ADC paths. `SC_LPASSCC_8280XP` and `SM_VIDEOCC_8550` are required by the DT despite their names. |
| Touch, keyboard, YubiKey | Keep SPI HID/QSPI, serdev, input/uinput, Surface SAM and ACPI (required by the SAM Kconfig), and USB HID. |
| Wi-Fi, Bluetooth, USB-C | Keep ath12k/WCN7850, UART/QCA Bluetooth, r8152 and common USB Ethernet, DWC3/xHCI, UCSI/GLINK, Type-C mux and DP altmode. |
| Audio and media | Keep native LPASS/SoundWire/WSA884x, USB and DP audio, Iris video engine and USB UVC; remove unrelated card, codec and capture drivers. Retaining a driver is not proof of working firmware or hardware. |
| Desktop and firewall | Keep namespaces, BPF LSM and its tracing dependencies, seccomp, cgroups, iptables/netfilter, multicast and filesystem notification. No VM or specialized networking drivers required. |
| Build speed | Remove DWARF and module/kernel BTF, plus unrelated drivers and optional tracing/test features. Keep debugfs, pstore, kallsyms and embedded config. This build lacks BTF-based debugging. |

Known regression in the pruned `next-20261120` config: both Denali WSA884x
codecs use LPASS GPIO 12 as a shared reset. Removing `GPIO_SHARED_PROXY=m`
left the GPIO proxy devices unbound, with `reset_gpio` and both codecs deferred.
The ALSA card was absent and PipeWire only exposed `Dummy Output`. This remains reproducible on the retained Gen20 closure. Restore
`GPIO_SHARED_PROXY=m` in the normal kernel config alongside `RESET_GPIO=m`;
FullIO now inherits both instead of substituting the proxy in a private config.
The config regression check requires both. This source correction does not
modify Gen20 or install a new default.

The running host still mounts ext4/VFAT only. `BTRFS_FS=m` is now built, and
the Denali initrd retains `dm_mod`, `dm_crypt` and `btrfs`, so a later formal
volume can be unlocked by this kernel. AES, xHCI and USB HID are already
built in, which covers LUKS2 and a touch-only FIDO2 token. This does not
convert `NIXOS_ROOT`, enroll a key, or make the current generation boot a
Btrfs root. Do not point `fileSystems` at LUKS/Btrfs until that volume exists.

## Historical build timing

On the 12-core Surface with prepared dependencies and no compiler cache,
`next-20261120` completed the full kernel build in **514 s** and the system
closure and boundary check in **32 s** (total **546 s**). The built Kconfig
has **1,740** module-valued symbols versus **4,860** in the previous seed.
The resulting private UKI passed offline assembly and section verification;
physical boot validation is a separate step.
