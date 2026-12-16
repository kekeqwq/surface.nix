{ kernel }:
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.surface.devices.denali;
  iris = cfg.iris;
  hash = if iris.firmwareSha256 == null then "" else iris.firmwareSha256;
  private = if cfg.privateFirmwareDirectory == null then "" else cfg.privateFirmwareDirectory;
  verify = root: ''
    ${pkgs.python3}/bin/python3 -I -B ${../../scripts/denali-iris-firmware.py} \
      ${lib.escapeShellArg root} ${lib.escapeShellArg hash}
  '';
  node = "/sys/firmware/devicetree/base/soc@0/video-codec@aa00000";
in
{
  options.surface.devices.denali.iris = {
    enable = lib.mkEnableOption "experimental Iris video on the Denali OLED daily DTB";
    firmwareSha256 = lib.mkOption {
      type = lib.types.nullOr (lib.types.strMatching "[0-9a-f]{64}");
      default = null;
      description = "SHA-256 from the private --with-iris staging manifest, never the firmware itself.";
    };
  };

  config = lib.mkIf iris.enable {
    assertions = [
      {
        assertion =
          cfg.enable
          && config.boot.kernelPackages.kernel.drvPath == kernel.drvPath
          && config.hardware.deviceTree.name == "qcom/x1e80100-microsoft-denali-oled.dtb"
          && cfg.power.disableUnusedQce
          && cfg.power.disableUnusedUfsIce
          && cfg.power.cpuThermalGuard
          && cfg.touchscreen.native.enable
          && cfg.touchscreen.native.panelRecovery
          && !cfg.touchscreen.native.retainAcrossSuspend;
        message = "Denali Iris requires the daily OLED kernel, cold touch with panel recovery and the QCE/ICE/thermal DTB.";
      }
      {
        assertion = private != "" && hash != "";
        message = "Denali Iris requires privateFirmwareDirectory and the staged qcvss8380.mbn SHA-256.";
      }
      {
        assertion =
          builtins.elem "qcom_iris" config.boot.blacklistedKernelModules
          && !lib.any (m: m == "qcom_iris" || m == "qcom-iris") (
            config.boot.kernelModules
            ++ config.boot.initrd.kernelModules
            ++ config.boot.initrd.availableKernelModules
          );
        message = "Denali Iris must load only after the verified root firmware is available.";
      }
    ];

    # Validate before switch-to-configuration installs the bootloader. No
    # evaluation/build-time path reads: only the digest belongs in the store.
    system.preSwitchChecks.denaliIris = ''
      test -s "$1/kernel-modules/lib/modules/${kernel.modDirVersion}/kernel/drivers/media/platform/qcom/iris/qcom-iris.ko.zst"
      ${verify private}
    '';

    # Defer modalias loading to this explicit, verified root-stage load. Do
    # not start Iris on the old DT during switch or tie ADSP to its success.
    boot.blacklistedKernelModules = [ "qcom_iris" ];
    systemd.services.denali-iris = {
      description = "Verify private Denali video firmware before loading Iris";
      wantedBy = [ "multi-user.target" ];
      after = [ "surface-private-firmware.service" ];
      requires = [ "surface-private-firmware.service" ];
      unitConfig.ConditionPathExists = "${node}/firmware-name";
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      script = ''
        set -euo pipefail
        printf 'okay\0' | ${pkgs.diffutils}/bin/cmp - ${node}/status
        printf 'qcom/x1e80100/microsoft/Denali/qcvss8380.mbn\0' | ${pkgs.diffutils}/bin/cmp - ${node}/firmware-name
        test "$(< /sys/module/firmware_class/parameters/path)" = /run/surface/firmware
        ${verify "/run/surface/firmware"}
        ${pkgs.kmod}/bin/modprobe qcom_iris
      '';
    };
  };
}
