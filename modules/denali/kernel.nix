{
  config,
  lib,
  pkgs,
  ...
}:
let
  hhkb = config.surface.devices.denali.keyboard.hhkb.enable;
  withHhkb = import ./with-hhkb.nix;
in
{
  imports = [ ./touchscreen.nix ];

  config = lib.mkIf config.surface.devices.denali.enable {
    # The opted-in Denali device needs its kernel instead of a desktop default.
    boot.kernelPackages =
      if hhkb then
        pkgs.linuxPackagesFor (withHhkb {
          enabled = true;
          kernel = pkgs.surfacePackages.surfaceMainline;
        })
      else
        pkgs.surfacePackages.kernelPackages;

    # Explicit Denali initrd drivers for boot, display, input and rescue media.
    # NVMe, ext4, xHCI, usbhid and hid-generic are built into this kernel.
    # dm-crypt is modular for the installed LUKS2 root and manual rescue.
    boot.initrd.includeDefaultModules = false;
    boot.initrd.availableKernelModules = {
      # PCIe/NVMe and USB PHYs + TCSR clock used by both USB-C ports.
      tcsrcc-x1e80100 = true;
      phy-qcom-qmp-pcie = true;
      phy-snps-eusb2 = true;
      phy-qcom-eusb2-repeater = true;
      phy-qcom-qmp-combo = true;
      phy-qcom-edp = true;
      # Early display for Plymouth.
      msm = true;
      panel-samsung-atna33xc20 = true;
      # The magnetic keyboard is a child of the platform registry and KIP
      # subsystem hub. Neither enumerator is a dependency of surface_hid;
      # without both, the LUKS prompt has no Type Cover until switch-root.
      surface_aggregator_registry = true;
      surface_aggregator_hub = true;
      surface_hid = true;
      # USB storage for rescue.
      usb_storage = true;
      uas = true;
      sr_mod = true;
      vfat = true;
      dm_mod = true;
      dm_crypt = true;
    };

    boot.kernelParams = [
      "clk_ignore_unused"
      "pd_ignore_unused"
    ]
    ++ lib.optional hhkb "surface_hid_core.denali_hhkb=1";
    hardware.deviceTree = {
      enable = true;
      name = "qcom/x1e80100-microsoft-denali-oled.dtb";
      filter = "x1e80100-microsoft-denali-oled.dtb";
    };
  };
}
