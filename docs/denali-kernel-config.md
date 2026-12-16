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
