# surface.nix

Opt-in NixOS hardware support for the **Surface Pro 11 Denali non-5G OLED** (Snapdragon X1E80100 / Adreno X1-85). The regular system and desktop live in the consuming flake, not here. This replaces the standalone bring-up flake.

```nix
{
  imports = [ inputs.surface.nixosModules.default ];
  surface.devices.denali = {
    enable = true;
    privateFirmwareDirectory = "/var/lib/surface-firmware";
  };
  boot.loader.systemd-boot.enable = true;
}
```

## Denali `deep`: measured CXSD/AOSD residency

The installed Gen 52 daily kernel (`7.4.0-rc4-Surface`) includes the GMU
binding and ACWake patches. The consuming host waits for natural WSA idle
and selects power-key wake. On December 15–16 it stayed in `deep` for
9 h 54 min until the power key, but BAT1 fell from 80% to 39% with DP-2
and a USB drive attached. The two gauges disagreed at entry. In a separate
39 min 32 s run on the same boot without peripherals, BAT1 fell 0.310 Wh.
The 0.457 W meter-window average includes 70 s awake. This neither qualifies
overnight standby nor isolates the dock's contribution. The owner saw no
red flash with only the internal panel; external-output recovery remains
unverified. See the
[overnight results and hardware roadmap](docs/denali-platform-qualification.md)
for the power budget, test conditions and outstanding work.

The earlier diagnostic below used the opt-in ACWake/GMU kernel and
`surface.devices.denali.power.fullioDeepWaitForWsaIdle = true`.

1. The GMU driver binds to the actual GPU management device. GCC and GPUCC
   complete `sync_state`; seven unused GCC domains turn off naturally, and
   Linux sends `cx.lvl = 0` before PSCI handoff. This alone still gave zero
   CXSD/AOSD.
2. With the same kernel, the FullIO guard closes the idle playback holder
   and waits for natural WSA/VA runtime suspend. The same-cycle trace shows
   CX release and both LPASS MCLK and both core release requests succeeding.
   Both firmware counters then moved, but USB PHY interrupts woke the system
   in under 53 ms. In a USB-only wake-policy test, the lid GPIO woke it instead.
3. For the successful **one-cycle diagnostic**, we temporarily disabled wake
   permission on `a600000.usb`, `a800000.usb`, and `gpio-keys` via their
   platform `power/wakeup` attributes. The lid stayed open and the separate
   PMIC power button remained a wake source. The collector restored all
   three permissions after resume. This was not a regulator shutdown or a
   persistent wake-policy change.

On magnetic AC, the test lasted **372.982 s** and ended on the intended PMIC
power-button wake. Firmware `qcom_stats` advanced **CXSD by 285.095 s (76.44%)**
and **AOSD by 279.550 s (74.95%)**. ARC/LPASS trace, boot identity, and resume
checks were captured in the same cycle; FullIO and Sunshine recovered.
This is one sustained diagnostic sample, **not** repeatability, battery
standby, or daily-use acceptance. See the
[experiment record](docs/denali-battery-standby-next-round.md) for scope and
negative controls.

## Host integration

Set `nixpkgs.hostPlatform` to `aarch64-linux`. Follow the consuming flake's `nixpkgs` input. The default kernel uses Linux mainline `v7.4-rc4` with the audited Denali Kconfig and isolated SPI-HID/QSPI touch queue. The module supplies the OLED DTB, native device firmware, touch, and ARM64 zboot UKIs. The host owns its partitions, accounts, and desktop. `surface.devices.denali.niriOutputs` is an optional value to pass into an existing Niri configuration, not a compositor installation.

## Installer image

Build locally with native AArch64 Linux and an owner-downloaded Surface driver
MSI (see below):

```sh
nix develop .#surface-live -c \
  python3 build.py --msi '/path/to/SurfacePro11_ARM.msi' --out "$HOME/surface-private.iso"
```

`build.py` builds the text-only `surface-live-iso` base, then adds the three
private files and installation instructions under `/surface-install` outside
Nix. With `--base-iso /path/to/nixos-surface-live-aarch64.iso`, a locally built
AArch64 base can be reused without another Nix build. The remaster verifies
that the EFI payload and Live squashfs are unchanged and reads back the
embedded firmware hashes. It does not write a USB device.

The sole Live environment includes NetworkManager, Git, tmux, `fdisk`,
`kekedepoly`, `cryptsetup`, `libfido2`, and the matching signed OpenZFS modules
and tools, but no desktop. Pools and dataset keys are never loaded automatically. Root
SSH accepts an empty password from any reachable host; boot only on an
isolated trusted network. Do not publish the private ISO. Installing to a new
disk is a separate step; see [`live/install.txt`](live/install.txt).

## Private firmware

Before building a boot entry, provision the owner-held firmware on the **root filesystem** in a root-managed directory, not in the flake, Nix store, or a public cache. Populate the applicable paths under the configured directory:

```text
qcom/x1e80100/microsoft/qcdxkmsuc8380.mbn
qcom/x1e80100/microsoft/Denali/adsp_dtb.mbn
qcom/x1e80100/microsoft/Denali/qcadsp8380.mbn
```

The Microsoft GPU zap file is required with this option; the two matching ADSP files enable native audio. Download the [official Surface Pro 11 Snapdragon driver MSI](https://www.microsoft.com/en-us/download/details.aspx?id=106119) yourself, then stage the three files offline without Windows:

```sh
nix shell nixpkgs#msitools nixpkgs#python3 -c \
  python3 scripts/surface-install-usb.py --msi /path/to/SurfacePro11_ARM.msi
```

The script leaves the MSI untouched and writes a private firmware tree and hash manifest beside it (or to `--out`). The known `26.094.41119.0` package passed [Denali OLED hardware regression](docs/gpu-rendering-investigation.md#msi-hardware-regression-2026-11-25). Other MSI hashes warn but aren't blocked solely by the hash; the required files still have to be present. This command does not build an ISO or write a USB device.

On boot the activation script makes the private/public firmware union available **before root coldplug**. The boot installer adds the private zap to the embedded initrd on the local ESP, outside Nix. Treat installed private UKIs as owner-only files; do not redistribute them. Use `nixos-rebuild switch --flake <system-flake>#<host>` and retain an independently verified recovery UKI. Recovery entries must not be named `nixos-*.conf` or store their payload under `/EFI/nixos/`, where the ordinary NixOS boot installer performs cleanup.

## Iris video (experimental, off by default)

The [Denali Iris procedure](docs/denali-iris.md) adds only the video firmware
name and enable flag to the final guarded OLED DTB. It requires a separate
opt-in, a matching owner-staged MBN and a normal reboot. Default MSI staging
and Live still use three files. The VP9 software control and DTB checks pass;
hardware decoding, application use and idle power are not yet qualified.

## Pen (experimental, off by default)

The [Denali pen experiment](docs/denali-pen.md) keeps native G6 finger
input and OLED-gated cold recovery. A separate HIDRAW child and a pen-only
iptsd handle the stylus. Synthetic DFT replay passes; the module, udev
lifecycle, physical pen and sleep behavior still need native testing.

## Wi-Fi recovery

The [WCN7850 recovery notes](docs/denali-wifi-recovery.md) cover the
non-5G OLED's board lookup, PCIe and DMA warnings, and a read-only check
for NetworkManager's last scan, association and IPv4 address creation
after a completed battery cycle. An optional journal reader reports only
event labels and timing. Neither tool tests application connectivity.

## Bluetooth

Some Denali WCN7850 controllers report a placeholder address, so the kernel
does not expose a configured controller to BlueZ. Set
`surface.devices.denali.bluetoothAddress` to this device's factory Bluetooth
address where available. A test host can instead choose a stable, distinct
locally administered address. On UART controller add, the module waits for
firmware setup and supplies the address only if the controller needs one.
BlueZ still owns power policy and pairing. This does not modify Wi-Fi or
unrelated Bluetooth adapters.

## Protected internal speakers (opt-in)

`nixosModules.fullio-reference-render` is the only FullIO profile. It extends
`nixosModules.default` on ARM64 Denali with the pinned v19c topology and
Golden v33 protected stereo route, and keeps MicArray available to the
desktop. The DSP endpoint is set to **0 dB** per graph; the desktop volume
slider remains available. The profile does not start a capture service.

`denaliDailyBoot` exports the verified internal-boot kernel and OLED DTB
from this repository using a separately locked kernel toolchain. The
installed host consumes those artifacts directly; no historical host/system
flake is needed. Its `uname -r` and module directory use `7.4.0-rc4-Surface`.
The one Live image uses the same mainline pin, toolchain and base Kconfig,
with media filesystem options and its own `-Live` ABI.
Use the normal `nixos-rebuild switch --flake .#surface`
workflow and retain a recovery generation. The Live ISO remains a separate
installer, not a second installed baseline. Prior test instruments and
manual UKI staging are available only in Git history.

## Validation and development

The native installation passed 2880×1920 at 120 Hz, finger touch, and Adreno UBWC scanning with no tiling/compression workaround. The early firmware fix and direct scanout evidence are recorded in the [validation notes](docs/gpu-rendering-investigation.md). Pen, suspend, Bluetooth persistence, and full audio acceptance are separate work. No repartitioning, firmware flashing, or speaker gain changes are performed here.

On native AArch64, build the pinned daily kernel with `nix build .#surface-mainline`.
See the [kernel configuration audit](docs/denali-kernel-config.md). Historical
investigation notes are evidence, not current build or deployment instructions;
the retired configuration and workbench are available only in Git history.
