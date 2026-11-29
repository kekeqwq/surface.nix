{
  description = "Opt-in NixOS hardware support for Surface Pro 11 Denali OLED";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable-small";
  # Keep the validated kernel compiler, module tools and DTB filter independent
  # of the host userspace. Replace only with a verified native boot baseline.
  inputs.daily-kernel-nixpkgs.url = "github:NixOS/nixpkgs/52a93865f031ba894c0d19121dda6b75c0f2b2b8";

  outputs =
    { nixpkgs, daily-kernel-nixpkgs, ... }:
    let
      system = "aarch64-linux";
      overlay = import ./overlay.nix;
      pkgs = import nixpkgs {
        inherit system;
        overlays = [ overlay ];
      };
      kernel = pkgs.surfacePackages.surfaceNext;
      mkLive = zfsRecovery: nixpkgs.lib.nixosSystem {
        specialArgs = { inherit zfsRecovery; recoveryKernelPkgs = dailyPkgs; };
        modules = [ ./live/default.nix ];
      };
      live = mkLive false;
      liveZfsRecovery = mkLive true;
      fullioPackages = pkgs: rec {
        kernel = pkgs.surfacePackages.surfaceNext;
        fullio-reference-topology = pkgs.callPackage ./pkgs/fullio-topology.nix { };
        fullio-reference-volume = pkgs.callPackage ./pkgs/fullio-reference-volume.nix { };
        fullio-checked-capture-kernel = kernel.override {
          shortRelease = true;
          kernelPatches =
            kernel.kernelPatches
            ++
              map
                (patch: {
                  name = builtins.baseNameOf patch;
                  inherit patch;
                })
                [
                  ./pkgs/patches/fullio/denali-device-tree.patch
                  ./pkgs/patches/fullio/soundwire-transport.patch
                  ./pkgs/patches/fullio/lpass-micarray.patch
                  ./pkgs/patches/fullio/wsa-speaker-protection.patch
                  ./pkgs/patches/denali-fullio-pa-cache.patch
                  ./pkgs/patches/fullio/audioreach-fullio.patch
                  ./pkgs/patches/fullio/asoc-denali-routing.patch
                  # Checked capture depends on the FullIO changes above.
                  ./pkgs/patches/sp11-fullio-capture-read-order.patch
                  ./pkgs/patches/sp11-fullio-capture-read-prefix.patch
                  ./pkgs/patches/sp11-fullio-checked-capture.patch
                  ./pkgs/patches/sp11-fullio-capture-early-drain.patch
                ];
        };
      };
      packages = (removeAttrs (fullioPackages pkgs) [ "kernel" ]) // {
        default = kernel;
        surface-next = kernel;
        surface-mainline = pkgs.surfacePackages.surfaceMainline;
        surface-live-iso = live.config.system.build.surfaceLiveIso;
        surface-live-zfs-recovery-iso = liveZfsRecovery.config.system.build.surfaceLiveIso;
      };
      dailyPkgs = import daily-kernel-nixpkgs {
        inherit system;
        overlays = [ overlay ];
      };
      dailyPackages = fullioPackages dailyPkgs;
      dailySystem = daily-kernel-nixpkgs.lib.nixosSystem {
        modules = [
          ./modules/denali.nix
          (import ./modules/denali/fullio-reference-render.nix dailyPackages)
          (import ./modules/denali/fullio-reference-clock-audit.nix dailyPackages)
          {
            nixpkgs.hostPlatform = system;
            system.stateVersion = "26.05";
            surface.devices.denali = {
              enable = true;
              keyboard.hhkb.enable = true;
            };
          }
        ];
      };
      dailyBoot = dailySystem.config;
      dailyKernel = dailyBoot.boot.kernelPackages.kernel;
      fsgenOrderKernel = dailyKernel.override {
        kernelPatches = dailyKernel.kernelPatches ++ [
          {
            name = "denali-lpass-fsgen-pm-order";
            patch = ./pkgs/patches/denali-lpass-fsgen-pm-order.patch;
          }
        ];
      };
      fsgenOrderPackages = dailyPkgs.linuxPackagesFor fsgenOrderKernel;
      mainlineDailyKernel = fsgenOrderKernel.override {
        mainline = true;
        kernelPatches =
          dailyPkgs.surfacePackages.surfaceMainline.kernelPatches
          ++ dailyPkgs.callPackage ./pkgs/mainline-soundwire-backports.nix { }
          ++ dailyPkgs.lib.drop (builtins.length dailyPkgs.surfacePackages.surfaceNext.kernelPatches)
            fsgenOrderKernel.kernelPatches;
      };
      mainlineDailyPackages = dailyPkgs.linuxPackagesFor mainlineDailyKernel;
      mainlineDailyZfs = import ./pkgs/openzfs-mainline.nix {
        pkgs = dailyPkgs;
        lib = dailyPkgs.lib;
        kernelPackages = mainlineDailyPackages;
      };
      # Unqualified upstream review snapshot. Intentionally no NixOS module or host selector.
      gmuBindingBuildOnlyKernel = fsgenOrderKernel.override {
        kernelPatches = fsgenOrderKernel.kernelPatches ++ [
          {
            name = "denali-adreno-gmu-driver-v2-build-only";
            patch = ./pkgs/patches/denali-adreno-gmu-driver-v2-build-only.patch;
          }
          {
            name = "denali-adreno-gmu-balance-failed-bind-rpm";
            patch = ./pkgs/patches/denali-adreno-gmu-balance-failed-bind-rpm.patch;
          }
          {
            name = "denali-adreno-gmu-release-irqs-before-mmio";
            patch = ./pkgs/patches/denali-adreno-gmu-release-irqs-before-mmio.patch;
          }
          {
            name = "denali-adreno-gmu-unwind-partial-irq-bind";
            patch = ./pkgs/patches/denali-adreno-gmu-unwind-partial-irq-bind.patch;
          }
          {
            name = "denali-adreno-gmu-stop-hangcheck-before-ring-free";
            patch = ./pkgs/patches/denali-adreno-gmu-stop-hangcheck-before-ring-free.patch;
          }
          {
            name = "denali-adreno-gmu-close-iommu-fault-dumps";
            patch = ./pkgs/patches/denali-adreno-gmu-close-iommu-fault-dumps.patch;
          }
          {
            name = "denali-adreno-gmu-close-recovery-work";
            patch = ./pkgs/patches/denali-adreno-gmu-close-recovery-work.patch;
          }
          {
            name = "denali-adreno-gmu-drain-retire-work";
            patch = ./pkgs/patches/denali-adreno-gmu-drain-retire-work.patch;
          }
          {
            name = "denali-adreno-gmu-release-gpu-irq";
            patch = ./pkgs/patches/denali-adreno-gmu-release-gpu-irq.patch;
          }
          {
            name = "denali-adreno-gmu-report-bus-halt-timeout";
            patch = ./pkgs/patches/denali-adreno-gmu-report-bus-halt-timeout.patch;
          }
          {
            name = "denali-adreno-gmu-drain-devfreq-qos";
            patch = ./pkgs/patches/denali-adreno-gmu-drain-devfreq-qos.patch;
          }
          {
            name = "denali-adreno-gmu-stop-preempt-watchdog";
            patch = ./pkgs/patches/denali-adreno-gmu-stop-preempt-watchdog.patch;
          }
          {
            name = "denali-adreno-gmu-close-render-admission";
            patch = ./pkgs/patches/denali-adreno-gmu-close-render-admission.patch;
          }
          {
            name = "denali-adreno-gmu-park-terminal-scheduler";
            patch = ./pkgs/patches/denali-adreno-gmu-park-terminal-scheduler.patch;
          }
          {
            name = "denali-adreno-gmu-drain-before-closing-recovery";
            patch = ./pkgs/patches/denali-adreno-gmu-drain-before-closing-recovery.patch;
          }
          {
            name = "denali-adreno-gmu-check-recovery-runtime-resume";
            patch = ./pkgs/patches/denali-adreno-gmu-check-recovery-runtime-resume.patch;
          }
          {
            name = "denali-adreno-gmu-fail-submit-before-hw-fence";
            patch = ./pkgs/patches/denali-adreno-gmu-fail-submit-before-hw-fence.patch;
          }
          {
            name = "denali-adreno-gmu-return-bus-halt-status";
            patch = ./pkgs/patches/denali-adreno-gmu-return-bus-halt-status.patch;
          }
          {
            name = "denali-adreno-gmu-report-stop-status";
            patch = ./pkgs/patches/denali-adreno-gmu-report-stop-status.patch;
          }
          {
            name = "denali-adreno-gmu-distinguish-unobserved-rscc-stop";
            patch = ./pkgs/patches/denali-adreno-gmu-distinguish-unobserved-rscc-stop.patch;
          }
        ];
      };
      fsgenOrderExperiment = import ./modules/denali/fsgen-order-experiment.nix {
        kernelPackages = fsgenOrderPackages;
        mainlineKernelPackages = mainlineDailyPackages;
      };
      mkTouchModule =
        kernelPackages:
        kernelPackages.callPackage ./pkgs/denali-module-candidate.nix {
          repo = "SP11X1e-touchscreen";
          rev = "1cb0ce2b3cc95821433410081b6cbba634eddc41";
          hash = "sha256-5kmgoD1n1AVCr2vt1oBsDsFkOf552lnyLU8h9/Alz5A=";
          subdir = "production-v1";
          module = "mshw0485_touch";
          patches = [
            ./pkgs/patches/denali-mshw0485-regulator.patch
            ./pkgs/patches/denali-mshw0485-next24-transport.patch
          ];
        };
      touchModule = mkTouchModule dailyBoot.boot.kernelPackages;
      orderedTouchModule = mkTouchModule fsgenOrderPackages;
      mainlineTouchModule = mkTouchModule mainlineDailyPackages;
      mainlineBaseDtbs = (dailySystem.extendModules {
        modules = [
          fsgenOrderExperiment
          { surface.devices.denali.power = { orderFsgenResume = true; useMainlineDaily = true; }; }
        ];
      }).config.hardware.deviceTree.package;
      mainlineTouchDtbs = pkgs.callPackage ./pkgs/denali-touch-dtb-candidate.nix {
        dtbs = mainlineBaseDtbs;
      };
      touchDtbs = pkgs.callPackage ./pkgs/denali-touch-dtb-candidate.nix {
        dtbs = dailyBoot.hardware.deviceTree.package;
      };
      nativeTouch = import ./modules/denali/native-touch.nix {
        inherit touchModule touchDtbs;
        kernel = dailyKernel;
        additionalVariants = [
          {
            kernel = fsgenOrderKernel;
            touchModule = orderedTouchModule;
          }
          {
            kernel = mainlineDailyKernel;
            touchModule = mainlineTouchModule;
            touchDtbs = mainlineTouchDtbs;
          }
        ];
      };
      mkQceDtbs = pkgs.callPackage ./pkgs/denali-qce-disabled-dtb-candidate.nix;
      stockQceDtbs = mkQceDtbs { dtbs = dailyBoot.hardware.deviceTree.package; };
      nativeQceDtbs = mkQceDtbs {
        dtbs = touchDtbs;
        touchCompatible = "microsoft,mshw0485";
      };
      nativeQceIceDtbs = pkgs.callPackage ./pkgs/denali-ice-disabled-dtb-candidate.nix {
        dtbs = nativeQceDtbs;
      };
      nativeQceIceThermalDtbs = pkgs.callPackage ./pkgs/denali-cpu-thermal-guard-dtb.nix {
        dtbs = nativeQceIceDtbs;
      };
      mainlinePowerDtbs = rec {
        stockQceDtbs = mkQceDtbs { dtbs = mainlineBaseDtbs; };
        nativeQceDtbs = mkQceDtbs {
          dtbs = mainlineTouchDtbs;
          touchCompatible = "microsoft,mshw0485";
        };
        nativeQceIceDtbs = pkgs.callPackage ./pkgs/denali-ice-disabled-dtb-candidate.nix {
          dtbs = nativeQceDtbs;
        };
        nativeQceIceThermalDtbs = pkgs.callPackage ./pkgs/denali-cpu-thermal-guard-dtb.nix {
          dtbs = nativeQceIceDtbs;
        };
      };
      qceExperiment = import ./modules/denali/qce-experiment.nix {
        inherit stockQceDtbs nativeQceDtbs nativeQceIceDtbs nativeQceIceThermalDtbs;
        kernel = dailyKernel;
        additionalKernels = [ fsgenOrderKernel ];
        additionalVariants = [ { kernel = mainlineDailyKernel; dtbs = mainlinePowerDtbs; } ];
      };
      candidateDaily = (dailySystem.extendModules {
        modules = [
          nativeTouch
          qceExperiment
          fsgenOrderExperiment
          {
            surface.devices.denali = {
              touchscreen.native.enable = true;
              power = {
                orderFsgenResume = true;
                useMainlineDaily = true;
                disableUnusedQce = true;
                disableUnusedUfsIce = true;
                cpuThermalGuard = true;
              };
            };
          }
        ];
      }).config;
      evaluateDaily =
        enable: disableUnusedQce: orderFsgenResume: disableUnusedUfsIce: cpuThermalGuard:
        (dailySystem.extendModules {
          modules = [
            nativeTouch
            qceExperiment
            fsgenOrderExperiment
            {
              surface.devices.denali = {
                touchscreen.native = { inherit enable; };
                power = { inherit disableUnusedQce orderFsgenResume disableUnusedUfsIce cpuThermalGuard; };
              };
            }
          ];
        }).config;
    in
    {
      # Hardware only: no historical users, authentication, mounts or desktop.
      denaliDailyBoot = {
        kernelPackages = dailyBoot.boot.kernelPackages;
        dtbs = dailyBoot.hardware.deviceTree.package;
      };
      overlays.default = overlay;
      nixosModules.default = ./modules/denali.nix;
      nixosModules.denali-native-touch = nativeTouch;
      nixosModules.denali-qce-experiment = {
        imports = [
          nativeTouch
          qceExperiment
        ];
      };
      nixosModules.denali-fsgen-order-experiment = fsgenOrderExperiment;
      # The installed host imports these layers in order so the existing
      # firmware manifest and initrd remain unchanged.
      nixosModules.fullio-reference-render = import ./modules/denali/fullio-reference-render.nix packages;
      nixosModules.fullio-reference-clock-audit = import ./modules/denali/fullio-reference-clock-audit.nix packages;
      nixosConfigurations.surface-live = live;
      nixosConfigurations.surface-live-zfs-recovery = liveZfsRecovery;
      # Supply the exact ABI to NixOS's filesystem module when enabled;
      # otherwise provide only manual userspace and module access.
      nixosModules.denali-zfs-mainline = { config, lib, ... }: {
        assertions = [ {
          assertion = config.boot.kernelPackages.kernel.drvPath == mainlineDailyKernel.drvPath;
          message = "OpenZFS PR support requires the exact Denali daily mainline kernel.";
        } ];
        boot.zfs = lib.mkIf config.boot.zfs.enabled {
          package = mainlineDailyZfs;
          modulePackage = mainlineDailyZfs;
        };
        boot.extraModulePackages = lib.mkIf (!config.boot.zfs.enabled) [ mainlineDailyZfs ];
        environment.systemPackages = lib.mkIf (!config.boot.zfs.enabled) [ mainlineDailyZfs ];
      };
      packages.${system} = packages // {
        # Neither the installed host nor the Live image selects these by default.
        denali-touch-candidate = touchModule;
        denali-touch-dtb-candidate = touchDtbs;
        denali-qce-disabled-dtb-candidate = stockQceDtbs;
        denali-native-touch-qce-disabled-dtb-candidate = nativeQceDtbs;
        denali-unused-ufs-ice-disabled-dtb-candidate = nativeQceIceDtbs;
        denali-cpu-thermal-guard-dtb = nativeQceIceThermalDtbs;
        denali-lpass-fsgen-order-kernel-candidate = fsgenOrderKernel;
        surface-mainline-daily-candidate = mainlineDailyKernel;
        surface-mainline-zfs = mainlineDailyZfs;
        surface-mainline-daily-touch-candidate = mainlineTouchModule;
        surface-mainline-daily-dtb-candidate = mainlinePowerDtbs.nativeQceIceThermalDtbs;
        surface-mainline-daily-selection =
          assert candidateDaily.boot.kernelPackages.kernel.drvPath == mainlineDailyKernel.drvPath;
          assert candidateDaily.hardware.deviceTree.package.drvPath == mainlinePowerDtbs.nativeQceIceThermalDtbs.drvPath;
          assert dailyPkgs.lib.any (p: p.drvPath == mainlineTouchModule.drvPath) candidateDaily.boot.extraModulePackages;
          pkgs.writeText "surface-mainline-daily-selection" mainlineDailyKernel.modDirVersion;
        denali-adreno-gmu-binding-build-only = gmuBindingBuildOnlyKernel;
        denali-adsp-pld-candidate =
          dailyBoot.boot.kernelPackages.callPackage ./pkgs/denali-module-candidate.nix
            {
              repo = "sp11-suspend-resume-public";
              rev = "0376e252eef2480dff550e1421e40e3e46ff9e02";
              hash = "sha256-aFPZfs6yu1SjEeZjQ83Cebz8FAkW9uy0DCHksOFjNYQ=";
              subdir = "drivers/denali-adsp-pld-standby";
              module = "denali_adsp_pld_standby";
            };
      };
      checks.${system} = {
        denali-fullio-suspend =
          let
            lib = dailyPkgs.lib;
            candidate = (dailySystem.extendModules {
              modules = [ {
                users.users.fullio-test.isNormalUser = true;
                surface.devices.denali.power.fullioDeepSuspendUser = "fullio-test";
              } ];
            }).config;
            name = "systemd-suspend.service";
            ordinary = dailyBoot.systemd.units.${name}.text or "";
            unit = candidate.systemd.units.${name};
          in
          assert !(lib.hasInfix "denali-fullio-suspend" ordinary);
          assert unit.overrideStrategy == "asDropin";
          assert lib.hasInfix "RuntimeDirectoryMode=0700" unit.text;
          assert lib.hasInfix " prepare fullio-test " unit.text;
          assert lib.hasInfix " restore fullio-test " unit.text;
          assert !(lib.hasInfix "ExecStart=" unit.text);
          pkgs.runCommand "denali-fullio-suspend-tests" { nativeBuildInputs = [ pkgs.python3 ]; } ''
            mkdir scripts tests
            cp ${./scripts/denali-fullio-suspend.py} scripts/denali-fullio-suspend.py
            cp ${./tests/denali-fullio-suspend.py} tests/denali-fullio-suspend.py
            python3 tests/denali-fullio-suspend.py
            mkdir "$out"
            cp ${unit.unit}/${name} "$out/overrides.conf"
          '';
        # Compile the touched translation units without building a bootable kernel.
        denali-adreno-gmu-compile-object = gmuBindingBuildOnlyKernel.overrideAttrs (_: {
          pname = "denali-adreno-gmu-compile-object";
          buildFlags = map (object: "drivers/gpu/drm/msm/${object}.o") [
            "adreno/a5xx_gpu"
            "adreno/a5xx_preempt"
            "adreno/a6xx_gmu"
            "adreno/a6xx_gpu"
            "adreno/a6xx_preempt"
            "adreno/a8xx_gpu"
            "adreno/a8xx_preempt"
            "adreno/adreno_device"
            "msm_drv"
            "msm_gpu"
            "msm_gpu_devfreq"
            "msm_iommu"
            "msm_ringbuffer"
          ] ++ [ "drivers/devfreq/devfreq.o" ];
          postBuild = ''
            ${pkgs.python3}/bin/python3 ${./tests/denali-gmu-bus-halt.py} \
              drivers/gpu/drm/msm/adreno cc
          '';
          installPhase = ''
            mkdir -p "$out" "$dev" "$modules"
            cd "$buildRoot/drivers/gpu/drm/msm"
            cp adreno/a{5,6,8}xx_{gpu,preempt}.o adreno/a6xx_gmu.o adreno/adreno_device.o msm_{drv,gpu,gpu_devfreq,iommu,ringbuffer}.o "$out/"
            cp "$buildRoot/drivers/devfreq/devfreq.o" "$out/"
          '';
          postInstall = "";
          # The output is relocatable objects, not a runtime or development kit.
          dontFixup = true;
        });
        denali-adreno-gmu-build-payload =
          let
            dtb = "qcom/x1e80100-microsoft-denali-oled.dtb";
            msmPath = "lib/modules/${gmuBindingBuildOnlyKernel.modDirVersion}/kernel/drivers/gpu/drm/msm";
          in
          pkgs.runCommand "denali-adreno-gmu-build-payload" { nativeBuildInputs = [ pkgs.kmod ]; } ''
            cmp ${fsgenOrderKernel}/dtbs/${dtb} ${gmuBindingBuildOnlyKernel}/dtbs/${dtb}
            set -- ${gmuBindingBuildOnlyKernel.modules}/${msmPath}/msm.ko*
            test "$#" = 1 && test -s "$1"
            modinfo -F alias "$1" > aliases
            grep -Fx 'of:N*T*Cqcom,adreno-gmu' aliases
            touch "$out"
          '';
        denali-native-touch-config =
          let
            stock = evaluateDaily false false false false false;
            native = evaluateDaily true false false false false;
            stockQce = evaluateDaily false true false false false;
            nativeQce = evaluateDaily true true false false false;
            ordered = evaluateDaily true true true false false;
            orderedIce = evaluateDaily true true true true false;
            guarded = evaluateDaily true true true true true;
            moduleInstalled =
              cfg: builtins.any (p: p.drvPath == touchModule.drvPath) cfg.boot.extraModulePackages;
          in
          assert stock.services.iptsd.enable && stock.systemd.services ? denali-iptsd;
          assert stock.hardware.deviceTree.package.drvPath == dailyBoot.hardware.deviceTree.package.drvPath;
          assert !moduleInstalled stock;
          assert !native.services.iptsd.enable && !(native.systemd.services ? denali-iptsd);
          assert native.hardware.deviceTree.package.drvPath == touchDtbs.drvPath;
          assert moduleInstalled native;
          assert native.boot.kernelPackages.kernel.drvPath == stock.boot.kernelPackages.kernel.drvPath;
          assert !(builtins.elem "mshw0485_touch" native.boot.kernelModules);
          assert stockQce.hardware.deviceTree.package.drvPath == stockQceDtbs.drvPath;
          assert nativeQce.hardware.deviceTree.package.drvPath == nativeQceDtbs.drvPath;
          assert stockQce.services.iptsd.enable && !moduleInstalled stockQce;
          assert !nativeQce.services.iptsd.enable && moduleInstalled nativeQce;
          assert nativeQce.boot.kernelPackages.kernel.drvPath == native.boot.kernelPackages.kernel.drvPath;
          assert ordered.boot.kernelPackages.kernel.drvPath == fsgenOrderKernel.drvPath;
          assert ordered.hardware.deviceTree.package.drvPath == nativeQceDtbs.drvPath;
          assert orderedIce.hardware.deviceTree.package.drvPath == nativeQceIceDtbs.drvPath;
          assert orderedIce.boot.kernelPackages.kernel.drvPath == ordered.boot.kernelPackages.kernel.drvPath;
          assert orderedIce.boot.extraModulePackages == ordered.boot.extraModulePackages;
          assert guarded.hardware.deviceTree.package.drvPath == nativeQceIceThermalDtbs.drvPath;
          assert guarded.boot.kernelPackages.kernel.drvPath == orderedIce.boot.kernelPackages.kernel.drvPath;
          assert guarded.boot.extraModulePackages == orderedIce.boot.extraModulePackages;
          assert !ordered.services.iptsd.enable && !moduleInstalled ordered;
          assert builtins.any (p: p.drvPath == orderedTouchModule.drvPath) ordered.boot.extraModulePackages;
          pkgs.runCommand "denali-native-touch-config" { } ''
            tree=${native.system.modulesTree}/lib/modules/${native.boot.kernelPackages.kernel.modDirVersion}
            test -s "$tree/modules.cer"
            test -s "$tree/updates/mshw0485_touch.ko.cer"
            grep -q 'microsoft,mshw0485.*mshw0485_touch$' "$tree/modules.alias"
            touch "$out"
          '';
        denali-fsgen-order-payload =
          let
            dtb = "qcom/x1e80100-microsoft-denali-oled.dtb";
            ordered = evaluateDaily true true true false false;
          in
          pkgs.runCommand "denali-fsgen-order-payload" { } ''
            cmp ${dailyKernel}/dtbs/${dtb} ${fsgenOrderKernel}/dtbs/${dtb}
            tree=${ordered.system.modulesTree}/lib/modules/${fsgenOrderKernel.modDirVersion}
            test -s "$tree/updates/mshw0485_touch.ko.cer"
            grep -q 'microsoft,mshw0485.*mshw0485_touch$' "$tree/modules.alias"
            touch "$out"
          '';
        surface-live-zfs-recovery =
          let
            c = liveZfsRecovery.config;
            release = c.boot.kernelPackages.kernel.modDirVersion;
          in
          assert release == "7.4.0-rc4-Surface-Live";
          assert !(c.boot.supportedFilesystems.zfs or false);
          assert !(c.boot.initrd.supportedFilesystems.zfs or false);
          assert !(c.systemd.services ? zfs-import-surfacepool);
          assert c.boot.zfs.extraPools == [ ];
          assert builtins.elem "kekedepoly" (map (p: p.pname or p.name) c.environment.systemPackages);
          assert builtins.elem "tmux" (map (p: p.pname or p.name) c.environment.systemPackages);
          assert builtins.elem "zfs" (map (p: p.pname or p.name) c.environment.systemPackages);
          pkgs.runCommand "surface-live-zfs-recovery" { } ''
            tree=${c.system.modulesTree}/lib/modules/${release}
            for module in zfs spl; do
              test -s "$tree/extra/$module.ko.zst"
              test -s "$tree/extra/$module.ko.cer"
            done
            grep -E '^extra/zfs\.ko\.zst:.*extra/spl\.ko\.zst' "$tree/modules.dep"
            touch "$out"
          '';
        surface-live-config =
          pkgs.runCommand "surface-live-config"
            {
              contract = builtins.toJSON {
                networkmanager = live.config.networking.networkmanager.enable;
                wifiBackend = live.config.networking.networkmanager.wifi.backend;
                wifiEnabled = live.config.networking.wireless.enable;
                wifiDbus = live.config.networking.wireless.dbusControlled;
                wifiUnit = live.config.systemd.services.wpa_supplicant.enable;
                ssh = live.config.services.openssh.enable;
                root = live.config.services.openssh.settings.PermitRootLogin;
                empty = live.config.services.openssh.settings.PermitEmptyPasswords;
                cmdline = live.config.boot.kernelParams;
                hhkb = live.config.surface.devices.denali.keyboard.hhkb.enable;
                brightness = live.config.surface.devices.denali.boot.earlyBrightnessPercent;
                ttyFont = live.config.console.font;
                kernelPatches = map (patch: patch.name) live.config.boot.kernelPackages.kernel.kernelPatches;
                media = live.config.fileSystems."/iso".device;
                squashfsOptions = live.config.fileSystems."/nix/.ro-store".options;
                tools = map (pkg: pkg.pname or pkg.name) live.config.environment.systemPackages;
              };
            }
            ''
              printf '%s\n' "$contract" > "$out"
              grep -q '"networkmanager":true' "$out"
              grep -Fq '"wifiBackend":"wpa_supplicant"' "$out"
              grep -Fq '"wifiEnabled":true' "$out"
              grep -Fq '"wifiDbus":true' "$out"
              grep -Fq '"wifiUnit":true' "$out"
              grep -q '"ssh":true' "$out"
              grep -q '"root":"yes"' "$out"
              grep -q '"empty":true' "$out"
              grep -Fq 'fbcon=font:TER16x32,nodefer' "$out"
              grep -Fq 'rd.systemd.show_status=yes' "$out"
              grep -Fq '"hhkb":true' "$out"
              grep -Fq '"denali-hhkb"' "$out"
              grep -Fq '"surface_hid_core.denali_hhkb=1"' "$out"
              grep -Fq '"media":"/dev/disk/by-label/SURFACE_LIVE"' "$out"
              grep -Fq '"squashfsOptions":["x-initrd.mount","loop"]' "$out"
              grep -Fq '"brightness":100' "$out"
              grep -Fq 'denali-live-terminus-24x48.psf' "$out"
              for tool in git tmux util-linux gptfdisk dosfstools btrfs-progs cryptsetup lvm2 kekedepoly libfido2 python3 iw usbutils; do
                grep -q "\"$tool\"" "$out"
              done
            '';
      };
      devShells = nixpkgs.lib.genAttrs [ system "aarch64-darwin" "x86_64-linux" ] (
        toolSystem:
        let
          tools = nixpkgs.legacyPackages.${toolSystem};
        in
        {
          surface-live = tools.mkShellNoCC {
            packages = with tools; [
              python3
              msitools
              xorriso
              mtools
              libarchive
              zstd
            ];
          };
        }
        // nixpkgs.lib.optionalAttrs (toolSystem == system) {
          surface-next = pkgs.mkShell {
            inputsFrom = [ kernel ];
            nativeBuildInputs = [ pkgs.util-linux ];
            SURFACE_NEXT_SOURCE = kernel.src;
            SURFACE_NEXT_CONFIG = kernel.configfile;
            SURFACE_NEXT_RELEASE = kernel.modDirVersion;
            SURFACE_NEXT_LOCALVERSION = "-surface-touch";
            SURFACE_NEXT_PATCHES = nixpkgs.lib.concatMapStringsSep " " (
              p: toString p.patch
            ) kernel.kernelPatches;
            inherit (kernel.env) RUST_LIB_SRC;
          };
        }
      );
    };
}
