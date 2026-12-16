{ kernel }:
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.surface.devices.denali;
  native = cfg.touchscreen.native;
  iptsd = pkgs.callPackage ../../pkgs/denali-pen-iptsd.nix { };
  rules = pkgs.callPackage ../../pkgs/denali-pen-rules.nix { };
  penConfig = pkgs.writeText "denali-pen.conf" (builtins.readFile ./pen.conf);
  node = "/dev/surface/denali/pen/%i";
  device = "dev-surface-denali-pen-%i.device";
in
{
  options.surface.devices.denali.touchscreen.native.pen.enable = lib.mkEnableOption ''
    experimental OLED G6 pen reports alongside kernel finger input
  '';

  config = lib.mkIf native.pen.enable {
    assertions = [
      {
        assertion =
          cfg.enable
          && config.boot.kernelPackages.kernel.drvPath == kernel.drvPath
          && config.hardware.deviceTree.name == "qcom/x1e80100-microsoft-denali-oled.dtb"
          && native.enable
          && native.a1Diagnostic
          && native.panelRecovery
          && !native.retainAcrossSuspend;
        message = "Denali pen requires daily OLED native touch, A1 diagnostics and cold panel recovery.";
      }
      {
        assertion = !config.services.iptsd.enable;
        message = "Denali pen cannot share the controller with the stock iptsd service.";
      }
    ];

    # No global uinput access, stock iptsd service, numeric probe or sleep hook.
    boot.kernelModules = [ "uinput" ];
    services.udev.packages = [ rules ];
    systemd.services."denali-pen@" = {
      description = "Denali G6 stylus for %i";
      bindsTo = [ device ];
      after = [
        device
        "systemd-modules-load.service"
      ];
      startLimitIntervalSec = 60;
      startLimitBurst = 3;
      environment.IPTSD_CONFIG_FILE = penConfig;
      serviceConfig = {
        Type = "exec";
        # Old and new HID add/remove events can overlap on resume. Serialize
        # the uinput owner without waiting in the system sleep transaction.
        ExecStart = "${pkgs.util-linux}/bin/flock -F -w 3 /run/denali-pen/owner ${iptsd}/bin/iptsd ${node}";
        RuntimeDirectory = "denali-pen";
        RuntimeDirectoryMode = "0700";
        RuntimeDirectoryPreserve = "yes";
        UMask = "0077";
        Restart = "on-failure";
        RestartSec = "1s";
        TimeoutStopSec = "1s";
        DevicePolicy = "closed";
        DeviceAllow = [
          "${node} rw"
          "/dev/uinput w"
        ];
        NoNewPrivileges = true;
        CapabilityBoundingSet = "";
        PrivateNetwork = true;
        ProtectHome = true;
        ProtectSystem = "strict";
        ProtectKernelModules = true;
        ProtectKernelTunables = true;
        ProtectControlGroups = true;
        RestrictSUIDSGID = true;
        LockPersonality = true;
      };
    };
  };
}
