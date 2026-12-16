# nix eval --offline --impure --json --file tests/denali-pen-eval.nix
let
  surface = builtins.getFlake (toString ../.);
  inherit (surface.inputs.nixpkgs) lib;
  packages = surface.packages.aarch64-linux;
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
      modules = [ { surface.devices.denali.touchscreen.native.pen.enable = true; } ];
    }).config;
  inherit (normal.boot.kernelPackages) kernel;
  penModule = import ../modules/denali/pen.nix { inherit kernel; };
  allowed =
    changes:
    let
      result = penModule {
        inherit lib;
        pkgs = base.pkgs;
        config = lib.recursiveUpdate {
          surface.devices.denali = on.surface.devices.denali;
          boot.kernelPackages.kernel.drvPath = kernel.drvPath;
          hardware.deviceTree.name = on.hardware.deviceTree.name;
          services.iptsd.enable = on.services.iptsd.enable;
        } changes;
      };
    in
    lib.all (a: a.assertion) result.config.content.assertions;
  native = packages.denali-touch-panel-retry;
  pen = packages.denali-touch-pen;
  modules = c: map (p: p.drvPath) c.boot.extraModulePackages;
  rules = c: lib.filter (p: (p.name or "") == "denali-pen-rules") c.services.udev.packages;
  unit = on.systemd.services."denali-pen@";
  service = unit.serviceConfig;
  device = "dev-surface-denali-pen-%i.device";
  tests = {
    defaultOff =
      !normal.surface.devices.denali.touchscreen.native.pen.enable
      && !(normal.systemd.services ? "denali-pen@")
      && rules normal == [ ]
      && builtins.elem native.drvPath (modules normal)
      && !(builtins.elem pen.drvPath (modules normal));
    replacesOnlyTouch =
      (modules on) == map (p: if p == native.drvPath then pen.drvPath else p) (modules normal)
      && lib.count (p: p == pen.drvPath) (modules on) == 1;
    coldBaseline =
      on.hardware.deviceTree.package.drvPath == normal.hardware.deviceTree.package.drvPath
      && on.boot.kernelPackages.kernel.drvPath == kernel.drvPath
      && on.boot.kernelParams == normal.boot.kernelParams
      && on.boot.extraModprobeConfig == normal.boot.extraModprobeConfig
      && on.boot.initrd.kernelModules == normal.boot.initrd.kernelModules;
    isolatedModule =
      pen.src.outPath == native.src.outPath
      && lib.init pen.patches == native.patches
      && lib.hasSuffix "denali-mshw0485-pen.patch" (toString (lib.last pen.patches))
      && builtins.elem "--fuzz=0" pen.patchFlags;
    noStock =
      !on.services.iptsd.enable
      && !(on.systemd.services ? denali-iptsd)
      && !(on.systemd.services ? "iptsd@")
      && !(builtins.elem "mshw0485_touch" on.boot.kernelModules);
    deviceOnly =
      map (r: r.drvPath) (rules on) == [ surface.checks.aarch64-linux.denali-pen-rules.drvPath ]
      && builtins.elem "uinput" on.boot.kernelModules
      && unit.wantedBy == [ ]
      && unit.bindsTo == [ device ]
      && builtins.elem device unit.after
      && service.DevicePolicy == "closed"
      &&
        service.DeviceAllow == [
          "/dev/surface/denali/pen/%i rw"
          "/dev/uinput w"
        ];
    penOnly =
      lib.hasSuffix "${packages.denali-pen-iptsd}/bin/iptsd /dev/surface/denali/pen/%i" service.ExecStart
      && lib.hasInfix "flock -F -w 3" service.ExecStart
      && lib.hasSuffix "denali-pen.conf" (toString unit.environment.IPTSD_CONFIG_FILE)
      && unit.startLimitBurst == 3
      && service.TimeoutStopSec == "1s";
    realUnit = lib.hasInfix "BindsTo=${device}" on.systemd.units."denali-pen@.service".text;
    daily = allowed { };
    disabledBoard = !allowed { surface.devices.denali.enable = false; };
    wrongBoard = !allowed { hardware.deviceTree.name = "other.dtb"; };
    otherKernel = !allowed { boot.kernelPackages.kernel.drvPath = "other"; };
    noNative = !allowed { surface.devices.denali.touchscreen.native.enable = false; };
    noDiagnostic = !allowed { surface.devices.denali.touchscreen.native.a1Diagnostic = false; };
    noPanel = !allowed { surface.devices.denali.touchscreen.native.panelRecovery = false; };
    warm = !allowed { surface.devices.denali.touchscreen.native.retainAcrossSuspend = true; };
    competingDaemon = !allowed { services.iptsd.enable = true; };
  };
  failed = lib.attrNames (lib.filterAttrs (_: ok: !ok) tests);
in
assert lib.assertMsg (failed == [ ]) "Failed pen checks: ${lib.concatStringsSep ", " failed}";
tests
