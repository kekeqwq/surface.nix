# nix eval --impure --offline --json --file tests/denali-iris-eval.nix
# Exercise the real pinned AArch64 modules without a host, a private file or a build.
let
  surface = builtins.getFlake (toString ../.);
  inherit (surface.inputs.nixpkgs) lib;
  digest = builtins.hashString "sha256" "synthetic Iris test only";
  base = lib.nixosSystem {
    modules = [
      surface.nixosModules.default
      surface.nixosModules.denali-qce-experiment
      {
        nixpkgs.hostPlatform = "aarch64-linux";
        system.stateVersion = "26.05";
        boot.kernelPackages = lib.mkOverride 30 surface.denaliDailyBoot.kernelPackages;
        surface.devices.denali = {
          enable = true;
          keyboard.hhkb.enable = true;
          privateFirmwareDirectory = "/var/lib/denali-absent-evaluation-fixture";
          touchscreen.native = {
            enable = true;
            a1Diagnostic = true;
            panelRecovery = true;
          };
          power = {
            disableUnusedQce = true;
            disableUnusedUfsIce = true;
            cpuThermalGuard = true;
          };
        };
      }
    ];
  };
  normal = base.config;
  on =
    (base.extendModules {
      modules = [
        {
          surface.devices.denali.iris = {
            enable = true;
            firmwareSha256 = digest;
          };
        }
      ];
    }).config;
  # Evaluate just the hardware assertions for negative configurations. Do not
  # require a bootable fake host or force NixOS's unrelated assertion messages.
  inherit (normal.boot.kernelPackages) kernel;
  irisModule = import ../modules/denali/iris.nix { inherit kernel; };
  allowed =
    changes:
    let
      result = irisModule {
        inherit lib;
        pkgs = base.pkgs;
        config = lib.recursiveUpdate {
          surface.devices.denali = on.surface.devices.denali;
          boot = {
            inherit (on.boot) blacklistedKernelModules kernelModules;
            inherit (on.boot) initrd;
            kernelPackages.kernel.drvPath = kernel.drvPath;
          };
          hardware.deviceTree.name = normal.hardware.deviceTree.name;
        } changes;
      };
    in
    lib.all (a: a.assertion) result.config.content.assertions;
  unit = on.systemd.services.denali-iris;
  pre = on.system.preSwitchChecks.denaliIris;
  tests = {
    inertByDefault =
      !normal.surface.devices.denali.iris.enable
      && !(normal.systemd.services ? denali-iris)
      && !(normal.system.preSwitchChecks ? denaliIris)
      && !(builtins.elem "qcom_iris" normal.boot.blacklistedKernelModules);
    unchangedKernel = on.boot.kernelPackages.kernel.drvPath == kernel.drvPath;
    changesFinalTree =
      normal.hardware.deviceTree.package.name == "denali-native-touch-oled-panel-link"
      && on.hardware.deviceTree.package.name == "denali-oled-iris-dtb"
      && normal.hardware.deviceTree.package.drvPath != on.hardware.deviceTree.package.drvPath;
    noEarlyLoad =
      builtins.elem "qcom_iris" on.boot.blacklistedKernelModules
      && on.boot.initrd.kernelModules == normal.boot.initrd.kernelModules
      && on.boot.kernelModules == normal.boot.kernelModules;
    preflight =
      lib.hasInfix "qcom-iris.ko.zst" pre
      && lib.hasInfix digest pre
      && lib.hasInfix on.surface.devices.denali.privateFirmwareDirectory pre;
    rootOnly =
      unit.requires == [ "surface-private-firmware.service" ]
      && builtins.elem "surface-private-firmware.service" unit.after
      && lib.hasSuffix "video-codec@aa00000/firmware-name" unit.unitConfig.ConditionPathExists
      && lib.hasInfix "/run/surface/firmware ${digest}" unit.script
      && lib.hasInfix "modprobe qcom_iris" unit.script;
    daily = allowed { };
    tooEarly = !allowed { boot.initrd.kernelModules = [ "qcom-iris" ]; };
    forced = !allowed { boot.kernelModules = [ "qcom_iris" ]; };
    notGuarded = !allowed { boot.blacklistedKernelModules = [ ]; };
    noDigest = !allowed { surface.devices.denali.iris.firmwareSha256 = null; };
    noDirectory = !allowed { surface.devices.denali.privateFirmwareDirectory = null; };
    wrongKernel = !allowed { boot.kernelPackages.kernel.drvPath = "other"; };
    wrongBoard = !allowed { hardware.deviceTree.name = "other.dtb"; };
    missingProtection = !allowed { surface.devices.denali.power.cpuThermalGuard = false; };
    warmTouch = !allowed { surface.devices.denali.touchscreen.native.retainAcrossSuspend = true; };
    missingPanel = !allowed { surface.devices.denali.touchscreen.native.panelRecovery = false; };
  };
  failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) tests);
in
assert lib.assertMsg (failed == [ ]) "Failed Iris checks: ${lib.concatStringsSep ", " failed}";
tests
