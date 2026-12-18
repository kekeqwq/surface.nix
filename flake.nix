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
      live = nixpkgs.lib.nixosSystem {
        specialArgs = {
          kernelPkgs = dailyPkgs;
          mainlineDailyKernel = preStandbyDailyKernel;
        };
        modules = [ ./live/default.nix ];
      };
      fullioPackages =
        pkgs:
        let
          kernel = pkgs.surfacePackages.surfaceMainline;
        in
        {
          fullio-reference-topology = pkgs.callPackage ./pkgs/fullio-topology.nix { };
          fullio-reference-volume = pkgs.callPackage ./pkgs/fullio-reference-volume.nix { };
          fullio-checked-capture-kernel = kernel.override {
            kernelPatches =
              kernel.kernelPatches
              ++ pkgs.callPackage ./pkgs/mainline-soundwire-backports.nix { }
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
      packages = (fullioPackages pkgs) // {
        default = mainlineDailyKernel;
        surface-mainline = mainlineDailyKernel;
        surface-live-iso = live.config.system.build.surfaceLiveIso;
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
          ({ config, lib, ... }: {
            nixpkgs.hostPlatform = system;
            boot.kernelPackages = lib.mkOverride 30 mainlineDailyPackages;
            boot.kernelParams = lib.mkIf (config.boot.kernelPackages.kernel.drvPath == mainlineDailyKernel.drvPath) [ deepAcWakeParam ];
            system.stateVersion = "26.05";
            surface.devices.denali = {
              enable = true;
              keyboard.hhkb.enable = true;
            };
          })
        ];
      };
      dailyBoot = dailySystem.config;
      fullioHhkbKernel = import ./modules/denali/with-hhkb.nix {
        enabled = true;
        kernel = dailyPackages.fullio-checked-capture-kernel;
      };
      preStandbyDailyKernel = fullioHhkbKernel.override {
        kernelPatches = fullioHhkbKernel.kernelPatches ++ [
          {
            name = "denali-lpass-fsgen-pm-order";
            patch = ./pkgs/patches/denali-lpass-fsgen-pm-order.patch;
          }
        ];
      };
      deepAcWakeParam = "qcom_glink_smem.denali_deep_ac_wake_compare=1";
      deepAcWakeKernel = preStandbyDailyKernel.override {
        mainlineReleaseSuffix = "-ACWake";
        kernelPatches = preStandbyDailyKernel.kernelPatches ++ [
          {
            name = "denali-deep-ac-wake-comparison";
            patch = ./pkgs/patches/denali-deep-ac-wake-comparison.patch;
          }
        ];
      };
      deepAcWakePackages = dailyPkgs.linuxPackagesFor deepAcWakeKernel;
      deepAcWakeModule =
        { config, lib, ... }:
        let
          selected =
            if config.surface.devices.denali.power.gmuBindingTrial then gmuAcWakePackages else deepAcWakePackages;
        in
        {
          options.surface.devices.denali.power.gmuBindingTrial = lib.mkEnableOption "the Denali ACWake GMU binding trial";
          config.assertions = [
            {
              assertion =
                config.surface.devices.denali.enable
                && config.hardware.deviceTree.name == "qcom/x1e80100-microsoft-denali-oled.dtb"
                && config.boot.kernelPackages.kernel.drvPath == selected.kernel.drvPath
                && !(builtins.elem "module_blacklist=qcom_battmgr" config.boot.kernelParams);
              message = "The Denali AC wake comparison requires its exact OLED kernel and the stock battery client.";
            }
          ];
          # Only the explicit experiment import takes priority over the
          # installed host's priority-30 daily selection.
          config.boot.kernelPackages = lib.mkOverride 25 selected;
          config.boot.kernelParams = [ deepAcWakeParam ];
        };
      deepAcWakeBoot = (dailySystem.extendModules { modules = [ deepAcWakeModule ]; }).config;
      battmgrComparison = mainlineDailyPackages.callPackage ./pkgs/denali-battmgr-comparison.nix { };
      battmgrComparisonModule = { config, ... }: {
        assertions = [{
          assertion = config.surface.devices.denali.enable &&
            config.boot.kernelPackages.kernel.drvPath == mainlineDailyKernel.drvPath;
          message = "The Denali battery subscription comparator requires the matching daily kernel.";
        }];
        # A distinct module name keeps NixOS's per-module certificate merge
        # intact. Prevent the stock client from subscribing in early boot.
        boot.extraModulePackages = [ battmgrComparison ];
        boot.kernelParams = [ "module_blacklist=qcom_battmgr" ];
        boot.blacklistedKernelModules = [ "qcom_battmgr" ];
        boot.kernelModules = [ "denali_battmgr_compare" ];
      };
      mainlineDailyZfs = import ./pkgs/openzfs-mainline.nix {
        pkgs = dailyPkgs;
        lib = dailyPkgs.lib;
        kernelPackages = mainlineDailyPackages;
      };
      # The installed daily kernel uses the same reviewed stack as the GMU trial.
      withGmuBinding = kernel: kernel.override {
        kernelPatches = kernel.kernelPatches ++ [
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
      gmuBindingBuildOnlyKernel = withGmuBinding preStandbyDailyKernel;
      gmuAcWakeBuildOnlyKernel = (withGmuBinding deepAcWakeKernel).override {
        # Keep the staging module tree distinct from the known-good ACWake UKI.
        mainlineReleaseSuffix = "-ACWake-GMU";
      };
      gmuAcWakePackages = dailyPkgs.linuxPackagesFor gmuAcWakeBuildOnlyKernel;
      # Keep the agreed release name, but rebuild all in-tree and external
      # modules for this exact derivation; never mix with the old -Surface ABI.
      mainlineDailyKernel = gmuAcWakeBuildOnlyKernel.override { mainlineReleaseSuffix = ""; };
      mainlineDailyPackages = dailyPkgs.linuxPackagesFor mainlineDailyKernel;
      ps883xChecks = pkgs.callPackage ./pkgs/denali-ps883x-check.nix { kernel = mainlineDailyKernel; };
      pcieChecks = pkgs.callPackage ./pkgs/denali-pcie-async-check.nix { kernel = mainlineDailyKernel; };
      compileGmuObjects = kernel: name: upstream: kernel.overrideAttrs (old: {
        pname = name;
        patchFlags = [ "-p1" "--batch" "--forward" "--fuzz=0" ];
        postPatch = (old.postPatch or "") + pkgs.lib.optionalString upstream (
          pkgs.callPackage ./pkgs/denali-gmu-upstream-check.nix { }
        );
        buildFlags =
          map (object: "drivers/gpu/drm/msm/${object}.o") [
            "adreno/a5xx_gpu"
            "adreno/a5xx_preempt"
            "adreno/a6xx_gmu"
            "adreno/a6xx_hfi"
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
          ]
          ++ [ "drivers/devfreq/devfreq.o" ];
        postBuild = ''
          ${pkgs.python3}/bin/python3 ${./tests/denali-gmu-bus-halt.py} \
            drivers/gpu/drm/msm/adreno cc ${pkgs.lib.optionalString upstream "--shutdown-policy cx-gx-cpu --check-boot-bw"}
        '';
        installPhase = ''
          mkdir -p "$out" "$dev" "$modules"
          cd "$buildRoot/drivers/gpu/drm/msm"
          cp adreno/a{5,6,8}xx_{gpu,preempt}.o adreno/a6xx_{gmu,hfi}.o adreno/adreno_device.o msm_{drv,gpu,gpu_devfreq,iommu,ringbuffer}.o "$out/"
          cp "$buildRoot/drivers/devfreq/devfreq.o" "$out/"
        '';
        postInstall = "";
        # The output is relocatable objects, not a runtime or development kit.
        dontFixup = true;
      });
      # Check-only. The four queued APR/Q6 fixes must compile with the real
      # Kbuild on AArch64, and the two objects they leave alone must stay
      # byte-identical, so a stale or half-applied patch cannot pass.
      compileAprObjects = kernel: name: upstream: kernel.overrideAttrs (old: {
        pname = name;
        patchFlags = [ "-p1" "--batch" "--forward" "--fuzz=0" ];
        postPatch = (old.postPatch or "") + pkgs.lib.optionalString upstream (
          pkgs.callPackage ./pkgs/denali-apr-upstream.nix { }
        );
        buildFlags = [
          "drivers/soc/qcom/apr.o"
          "sound/soc/qcom/qdsp6/q6apm.o"
          "sound/soc/qcom/qdsp6/q6prm.o"
          "sound/soc/qcom/qdsp6/audioreach.o"
          "sound/soc/qcom/qdsp6/topology.o"
        ];
        postBuild = pkgs.lib.optionalString upstream ''
          # Only markers absent before the patch are asserted by presence;
          # flush_workqueue already appears once in the daily apr.c, so its
          # count is checked instead.
          grep -qF 'RX worker might have already' drivers/soc/qcom/apr.c
          grep -qF 'adev->svc.callback = NULL;' drivers/soc/qcom/apr.c
          test "$(grep -cF 'flush_workqueue(apr->rxwq);' drivers/soc/qcom/apr.c)" = 3
          grep -qF 'smp_store_release(&dev->driver_data, apm);' sound/soc/qcom/qdsp6/q6apm.c
          grep -qF 'smp_load_acquire(&gdev->dev.driver_data)' sound/soc/qcom/qdsp6/q6apm.c
          grep -qF 'smp_store_release(&dev->driver_data, cc);' sound/soc/qcom/qdsp6/q6prm.c
          grep -qF 'smp_load_acquire(&gdev->dev.driver_data)' sound/soc/qcom/qdsp6/q6prm.c
          # The FullIO stack must still be in the same tree.
          grep -qF 'q6apm_fullio_oob_reply' sound/soc/qcom/qdsp6/q6apm.c
        '';
        installPhase = ''
          mkdir -p "$out" "$dev" "$modules"
          cd "$buildRoot"
          cp drivers/soc/qcom/apr.o \
            sound/soc/qcom/qdsp6/q6apm.o \
            sound/soc/qcom/qdsp6/q6prm.o \
            sound/soc/qcom/qdsp6/audioreach.o \
            sound/soc/qcom/qdsp6/topology.o \
            "$out/"
        '';
        postInstall = "";
        dontFixup = true;
      });
      aprCompileFixed = compileAprObjects mainlineDailyKernel "denali-apr-compile-object" true;
      aprCompileControl = compileAprObjects mainlineDailyKernel "denali-apr-compile-object-control" false;
      # Check-only. The upstream platform-profile split moves the core out of
      # ACPI so it initializes on a device-tree boot (acpi_disabled). The
      # surface platform profile device 01:03:01:00:01 is registered but stays
      # UNBOUND because the ACPI core refuses to init; this verifies the three
      # queued linux-next commits compile the new objects on AArch64 and that
      # the control (no patch) still carries the old ACPI-gated core.
      compileProfileObjects = kernel: name: upstream: kernel.overrideAttrs (old: {
        pname = name;
        patchFlags = [ "-p1" "--batch" "--forward" "--fuzz=0" ];
        postPatch = (old.postPatch or "") + pkgs.lib.optionalString upstream (
          pkgs.callPackage ./pkgs/denali-profile-upstream.nix { }
        );
        # The patch moves the object; each variant builds its own location.
        buildFlags = if upstream then [
          "drivers/platform/profile/platform_profile.o"
        ] else [
          "drivers/acpi/platform_profile.o"
        ];
        postBuild = ''
          ${pkgs.lib.optionalString upstream ''
            # Only markers absent before the patch are asserted by presence.
            # postBuild runs in the source dir; built objects live under
            # $buildRoot because the kernel uses O=$buildRoot.
            grep -qF 'class_register(&platform_profile_class)' drivers/platform/profile/core.c
            grep -qF 'platform_profile_compat_kobj' drivers/platform/profile/core.c
            # The legacy ACPI aggregate interface is still compiled alongside
            # the same module; the class must still init without ACPI.
            test -f "$buildRoot/drivers/platform/profile/acpi.o"
            # The ACPI-gated core must be gone.
            test ! -f "$buildRoot/drivers/acpi/platform_profile.o"
          ''}
          ${pkgs.lib.optionalString (!upstream) ''
            # Negative control: the unpatched core still carries the gate that
            # breaks a device-tree boot, so the check can detect the old state.
            grep -qF 'if (acpi_disabled)' drivers/acpi/platform_profile.c
            grep -qF 'return -EOPNOTSUPP;' drivers/acpi/platform_profile.c
          ''}
        '';
        installPhase = ''
          mkdir -p "$out" "$dev" "$modules" "$out/source"
          # Built objects live in $buildRoot; the patched sources are still in
          # $PWD because the kernel builds with O=$buildRoot.
          ${pkgs.lib.optionalString upstream ''
            cp "$buildRoot"/drivers/platform/profile/platform_profile.o \
              "$buildRoot"/drivers/platform/profile/core.o "$out/"
            cp drivers/platform/profile/core.c drivers/platform/profile/acpi.c \
              drivers/platform/profile/profile.h "$out/source/"
          ''}
          ${pkgs.lib.optionalString (!upstream) ''
            cp "$buildRoot"/drivers/acpi/platform_profile.o "$out/"
            cp drivers/acpi/platform_profile.c "$out/source/"
          ''}
        '';
        postInstall = "";
        dontFixup = true;
      });
      profileCompileFixed = compileProfileObjects mainlineDailyKernel "denali-profile-compile-object" true;
      profileCompileControl = compileProfileObjects mainlineDailyKernel "denali-profile-compile-object-control" false;
      # Check-only. The three queued qcom_battmgr fixes that land on rc4 must
      # compile with the real Kbuild on AArch64, and the control must keep the
      # unsigned temperature field and the missing teardown guard, so a stale or
      # half-applied patch cannot pass.
      compileBattmgrObject = kernel: name: upstream: kernel.overrideAttrs (old: {
        pname = name;
        patchFlags = [ "-p1" "--batch" "--forward" "--fuzz=0" ];
        postPatch = (old.postPatch or "") + pkgs.lib.optionalString upstream (
          pkgs.callPackage ./pkgs/denali-battmgr-upstream.nix { }
        );
        buildFlags = [ "drivers/power/supply/qcom_battmgr.o" ];
        postBuild = ''
          ${pkgs.lib.optionalString upstream ''
            src=drivers/power/supply/qcom_battmgr.c
            # Teardown ordering: the release action exists and the client is
            # marked gone under the lock. rc4 has zero occurrences of either.
            test "$(grep -cF 'qcom_battmgr_release_client' $src)" = 2
            grep -qF 'battmgr->client_gone = true;' $src
            grep -qF 'disable_work_sync(&battmgr->enable_work);' $src
            # devm_work_autocancel must be gone: the work is initialised early
            # and disabled by the release action instead.
            test "$(grep -cF 'devm_work_autocancel' $src)" = 0
            grep -qF 'INIT_WORK(&battmgr->enable_work, qcom_battmgr_enable_worker);' $src
            # The worker now takes the lock rc4 only took in the request path.
            test "$(grep -cF 'mutex_lock(&battmgr->lock)' $src)" = 8
            # Temperature is signed and the SM8350 payload is cast before the
            # division, or sub-zero readings become huge positive values.
            test "$(grep -cE '^[[:space:]]int temperature;' $src)" = 1
            grep -qF 'DIV_ROUND_CLOSEST((s32)val, 10)' $src
            grep -qF 'static int qcom_battmgr_sc8280xp_convert_temp(int temperature)' $src
            # Charge threshold setters must report the firmware result instead
            # of an unconditional 0, so a failed Surface charge-limit write is
            # visible to userspace. rc4 and the first three patches all keep 12
            # such returns; the two setters add one each.
            test "$(grep -cE '^[[:space:]]+return ret;' $src)" = 14
          ''}
          ${pkgs.lib.optionalString (!upstream) ''
            src=drivers/power/supply/qcom_battmgr.c
            # Negative control: rc4 still has the unsigned field, the
            # unguarded request path and devm_work_autocancel.
            grep -qF 'unsigned int temperature;' $src
            test "$(grep -cF 'client_gone' $src)" = 0
            grep -qF 'devm_work_autocancel' $src
            grep -qF 'DIV_ROUND_CLOSEST(val, 10)' $src
            # ... and both charge threshold setters still swallow the result.
            test "$(grep -cE '^[[:space:]]+return ret;' $src)" = 12
          ''}
        '';
        installPhase = ''
          mkdir -p "$out" "$dev" "$modules" "$out/source"
          cp "$buildRoot"/drivers/power/supply/qcom_battmgr.o "$out/"
          cp drivers/power/supply/qcom_battmgr.c "$out/source/"
        '';
        postInstall = "";
        dontFixup = true;
      });
      battmgrCompileFixed = compileBattmgrObject mainlineDailyKernel "denali-battmgr-compile-object" true;
      battmgrCompileControl = compileBattmgrObject mainlineDailyKernel "denali-battmgr-compile-object-control" false;
      compileSsamPtlObject = kernel: name: upstream: kernel.overrideAttrs (old: {
        pname = name;
        patchFlags = [ "-p1" "--batch" "--forward" "--fuzz=0" ];
        postPatch = (old.postPatch or "") + pkgs.lib.optionalString upstream (
          pkgs.callPackage ./pkgs/denali-ssam-ptl-upstream.nix { }
        );
        buildFlags = [ "drivers/platform/surface/aggregator/ssh_packet_layer.o" ];
        postBuild = ''
          ${pkgs.lib.optionalString upstream ''
            src=drivers/platform/surface/aggregator/ssh_packet_layer.c
            # Both drain loops in ssh_ptl_shutdown() must be safe against the
            # packet being freed by ssh_packet_put() before the iterator
            # advances. rc4 uses the unsafe form in both loops.
            test "$(grep -cF 'list_for_each_entry_safe(p, n, &complete' $src)" = 2
            test "$(grep -cF 'list_for_each_entry(p, &complete' $src)" = 0
            # Pending packets must drain through pending_node on complete_p,
            # not on complete_q where their queue_node may still be in use.
            test "$(grep -cF 'list_move_tail(&p->pending_node, &complete_q)' $src)" = 0
            test "$(grep -cF 'list_move_tail(&p->pending_node, &complete_p)' $src)" = 1
          ''}
          ${pkgs.lib.optionalString (!upstream) ''
            src=drivers/platform/surface/aggregator/ssh_packet_layer.c
            # Negative control: rc4 keeps both unsafe loops and the wrong list.
            test "$(grep -cF 'list_for_each_entry_safe(p, n, &complete' $src)" = 0
            test "$(grep -cF 'list_for_each_entry(p, &complete' $src)" = 2
            test "$(grep -cF 'list_move_tail(&p->pending_node, &complete_q)' $src)" = 1
            test "$(grep -cF 'list_move_tail(&p->pending_node, &complete_p)' $src)" = 0
          ''}
        '';
        installPhase = ''
          mkdir -p "$out" "$dev" "$modules" "$out/source"
          cp "$buildRoot"/drivers/platform/surface/aggregator/ssh_packet_layer.o "$out/"
          cp drivers/platform/surface/aggregator/ssh_packet_layer.c "$out/source/"
        '';
        postInstall = "";
        dontFixup = true;
      });
      ssamPtlCompileFixed = compileSsamPtlObject mainlineDailyKernel "denali-ssam-ptl-compile-object" true;
      ssamPtlCompileControl = compileSsamPtlObject mainlineDailyKernel "denali-ssam-ptl-compile-object-control" false;
      compileSbatteryObject = kernel: name: upstream: kernel.overrideAttrs (old: {
        pname = name;
        patchFlags = [ "-p1" "--batch" "--forward" "--fuzz=0" ];
        postPatch = (old.postPatch or "") + pkgs.lib.optionalString upstream (
          pkgs.callPackage ./pkgs/denali-sbattery-upstream.nix { }
        );
        buildFlags = [ "drivers/power/supply/surface_battery.o" ];
        postBuild = ''
          ${pkgs.lib.optionalString upstream ''
            src=drivers/power/supply/surface_battery.c
            # The AC-triggered update must run on the freezable workqueue so
            # it does not execute after the aggregator controller suspends.
            grep -qF 'queue_delayed_work(system_freezable_wq, &bat->update_work' $src
            test "$(grep -cF 'schedule_delayed_work(&bat->update_work' $src)" = 0
            grep -qF 'surface_battery_resume() rechecks' $src
          ''}
          ${pkgs.lib.optionalString (!upstream) ''
            src=drivers/power/supply/surface_battery.c
            # Negative control: rc4 still schedules on the non-freezable queue.
            grep -qF 'schedule_delayed_work(&bat->update_work' $src
            test "$(grep -cF 'system_freezable_wq' $src)" = 0
          ''}
        '';
        installPhase = ''
          mkdir -p "$out" "$dev" "$modules" "$out/source"
          cp "$buildRoot"/drivers/power/supply/surface_battery.o "$out/"
          cp drivers/power/supply/surface_battery.c "$out/source/"
        '';
        postInstall = "";
        dontFixup = true;
      });
      sbatteryCompileFixed = compileSbatteryObject mainlineDailyKernel "denali-sbattery-compile-object" true;
      sbatteryCompileControl = compileSbatteryObject mainlineDailyKernel "denali-sbattery-compile-object-control" false;
      compilePmicAltmodeObject = kernel: name: upstream: kernel.overrideAttrs (old: {
        pname = name;
        patchFlags = [ "-p1" "--batch" "--forward" "--fuzz=0" ];
        postPatch = (old.postPatch or "") + pkgs.lib.optionalString upstream (
          pkgs.callPackage ./pkgs/denali-pmic-altmode-upstream.nix { }
        );
        buildFlags = [ "drivers/soc/qcom/pmic_glink_altmode.o" ];
        postBuild = ''
          ${pkgs.lib.optionalString upstream ''
            src=drivers/soc/qcom/pmic_glink_altmode.c
            # On unbind the per-port and enable works must be disabled and
            # waited for before the client and altmode context go away.
            test "$(grep -cF 'pmic_glink_altmode_disable_work' $src)" = 2
            grep -qF 'disable_work_sync(&altmode->enable_work);' $src
            test "$(grep -cF 'disable_work_sync(&alt_port->work);' $src)" = 1
            grep -qF 'devm_add_action_or_reset(dev, pmic_glink_altmode_disable_work, altmode);' $src
            grep -qF 'Registered after the client' $src
          ''}
          ${pkgs.lib.optionalString (!upstream) ''
            src=drivers/soc/qcom/pmic_glink_altmode.c
            # Negative control: rc4 has no unbind-time work disable at all.
            test "$(grep -cF 'pmic_glink_altmode_disable_work' $src)" = 0
            test "$(grep -cF 'disable_work_sync' $src)" = 0
          ''}
        '';
        installPhase = ''
          mkdir -p "$out" "$dev" "$modules" "$out/source"
          cp "$buildRoot"/drivers/soc/qcom/pmic_glink_altmode.o "$out/"
          cp drivers/soc/qcom/pmic_glink_altmode.c "$out/source/"
        '';
        postInstall = "";
        dontFixup = true;
      });
      pmicAltmodeCompileFixed = compilePmicAltmodeObject mainlineDailyKernel "denali-pmic-altmode-compile-object" true;
      pmicAltmodeCompileControl = compilePmicAltmodeObject mainlineDailyKernel "denali-pmic-altmode-compile-object-control" false;
      compileAdc5Gen3Object = kernel: name: upstream: kernel.overrideAttrs (old: {
        pname = name;
        patchFlags = [ "-p1" "--batch" "--forward" "--fuzz=0" ];
        postPatch = (old.postPatch or "") + pkgs.lib.optionalString upstream (
          pkgs.callPackage ./pkgs/denali-adc5gen3-upstream.nix { }
        );
        buildFlags = [ "drivers/iio/adc/qcom-spmi-adc5-gen3.o" ];
        postBuild = ''
          ${pkgs.lib.optionalString upstream ''
            src=drivers/iio/adc/qcom-spmi-adc5-gen3.c
            # The aux wrapper and its tm_props array must be plainly allocated
            # and freed in the release callback, not by devm on the parent.
            test "$(grep -cF 'devm_kzalloc_obj(adc->dev, *aux_device)' $src)" = 0
            test "$(grep -cF 'kzalloc_obj(*aux_device)' $src)" = 1
            grep -qF 'of_node_put(dev->of_node);' $src
            # An empty reg property must be rejected, not accepted with
            # num_sdams == 0.
            test "$(grep -c 'return -ENOENT' $src)" = 2
          ''}
          ${pkgs.lib.optionalString (!upstream) ''
            src=drivers/iio/adc/qcom-spmi-adc5-gen3.c
            # Negative control: rc4 still uses devm for the wrapper, never frees
            # the of_node, and accepts an empty reg property.
            test "$(grep -cF 'devm_kzalloc_obj(adc->dev, *aux_device)' $src)" = 1
            test "$(grep -cF 'kzalloc_obj(*aux_device)' $src)" = 0
            test "$(grep -cF 'of_node_put(dev->of_node)' $src)" = 0
            test "$(grep -c 'return -ENOENT' $src)" = 1
          ''}
        '';
        installPhase = ''
          mkdir -p "$out" "$dev" "$modules" "$out/source"
          cp "$buildRoot"/drivers/iio/adc/qcom-spmi-adc5-gen3.o "$out/"
          cp drivers/iio/adc/qcom-spmi-adc5-gen3.c "$out/source/"
        '';
        postInstall = "";
        dontFixup = true;
      });
      adc5Gen3CompileFixed = compileAdc5Gen3Object mainlineDailyKernel "denali-adc5gen3-compile-object" true;
      adc5Gen3CompileControl = compileAdc5Gen3Object mainlineDailyKernel "denali-adc5gen3-compile-object-control" false;
      mkTouchModule =
        kernelPackages: extraPatches:
        kernelPackages.callPackage ./pkgs/denali-module-candidate.nix {
          repo = "SP11X1e-touchscreen";
          rev = "1cb0ce2b3cc95821433410081b6cbba634eddc41";
          hash = "sha256-5kmgoD1n1AVCr2vt1oBsDsFkOf552lnyLU8h9/Alz5A=";
          subdir = "production-v1";
          module = "mshw0485_touch";
          patches = [
            ./pkgs/patches/denali-mshw0485-regulator.patch
            ./pkgs/patches/denali-mshw0485-transport.patch
          ] ++ extraPatches;
        };
      touchModule = mkTouchModule mainlineDailyPackages [ ];
      touchA1Diagnostic = mkTouchModule mainlineDailyPackages [
        ./pkgs/patches/denali-mshw0485-a1-diagnostic.patch
      ];
      mkTouchPanelRetry = kernelPackages: (mkTouchModule kernelPackages [
        ./pkgs/patches/denali-mshw0485-a1-diagnostic.patch
        ./pkgs/patches/denali-mshw0485-panel-retry.patch
      ]).overrideAttrs (old: {
        postPatch = (old.postPatch or "") + ''
          cp ${./pkgs/denali-panel-retry.h} denali-panel-retry.h
        '';
      });
      touchPanelRetry = mkTouchPanelRetry mainlineDailyPackages;
      touchPen = touchPanelRetry.overrideAttrs (old: {
        pname = "denali-pen-mshw0485-touch";
        patches = old.patches ++ [ ./pkgs/patches/denali-mshw0485-pen.patch ];
        patchFlags = [ "-p1" "--batch" "--forward" "--fuzz=0" ];
        postPatch = old.postPatch + ''
          cp ${./pkgs/denali-pen.h} denali-pen.h
          echo '4baa736221a953dff6dec55e19768f9e200f9e9d53470d4e1e53e295265813f3  mshw0485_touch.c' | sha256sum -c -
        '';
      });
      touchRetryChecks = pkgs.callPackage ./pkgs/denali-touch-retry-check.nix {
        kernel = mainlineDailyKernel;
        panelDtbs = mkPanelDtbs nativeQceIceThermalDtbs;
        inherit touchPanelRetry touchPen;
      };
      penIptsd = pkgs.callPackage ./pkgs/denali-pen-iptsd.nix { };
      mkPanelDtbs = dtbs: pkgs.callPackage ./pkgs/denali-touch-panel-dtb.nix { inherit dtbs; };
      touchDtbs = pkgs.callPackage ./pkgs/denali-touch-dtb-candidate.nix {
        dtbs = dailyBoot.hardware.deviceTree.package;
      };
      deepAcWakeTouchDtbs = pkgs.callPackage ./pkgs/denali-touch-dtb-candidate.nix {
        dtbs = deepAcWakeBoot.hardware.deviceTree.package;
      };
      gmuAcWakeBoot = (dailySystem.extendModules {
        modules = [
          deepAcWakeModule
          { surface.devices.denali.power.gmuBindingTrial = true; }
        ];
      }).config;
      gmuAcWakeTouchDtbs = pkgs.callPackage ./pkgs/denali-touch-dtb-candidate.nix {
        dtbs = gmuAcWakeBoot.hardware.deviceTree.package;
      };
      nativeTouch = import ./modules/denali/native-touch.nix {
        inherit touchModule touchA1Diagnostic touchPanelRetry touchPen touchDtbs mkPanelDtbs;
        kernel = mainlineDailyKernel;
        additionalVariants = [
          {
            kernel = deepAcWakeKernel;
            touchModule = mkTouchModule deepAcWakePackages [ ];
            touchA1Diagnostic = mkTouchModule deepAcWakePackages [ ./pkgs/patches/denali-mshw0485-a1-diagnostic.patch ];
            touchPanelRetry = mkTouchPanelRetry deepAcWakePackages;
            touchDtbs = deepAcWakeTouchDtbs;
          }
          {
            kernel = gmuAcWakeBuildOnlyKernel;
            touchModule = mkTouchModule gmuAcWakePackages [ ];
            touchA1Diagnostic = mkTouchModule gmuAcWakePackages [ ./pkgs/patches/denali-mshw0485-a1-diagnostic.patch ];
            touchPanelRetry = mkTouchPanelRetry gmuAcWakePackages;
            touchDtbs = gmuAcWakeTouchDtbs;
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
      deepAcWakeQceDtbs = mkQceDtbs {
        dtbs = deepAcWakeTouchDtbs;
        touchCompatible = "microsoft,mshw0485";
      };
      deepAcWakeIceDtbs = pkgs.callPackage ./pkgs/denali-ice-disabled-dtb-candidate.nix {
        dtbs = deepAcWakeQceDtbs;
      };
      gmuAcWakeQceDtbs = mkQceDtbs { dtbs = gmuAcWakeTouchDtbs; touchCompatible = "microsoft,mshw0485"; };
      gmuAcWakeIceDtbs = pkgs.callPackage ./pkgs/denali-ice-disabled-dtb-candidate.nix { dtbs = gmuAcWakeQceDtbs; };
      qceExperiment = import ./modules/denali/qce-experiment.nix {
        inherit mkPanelDtbs;
        mkIrisDtbs = dtbs: pkgs.callPackage ./pkgs/denali-iris-dtb.nix { inherit dtbs; };
        inherit
          stockQceDtbs
          nativeQceDtbs
          nativeQceIceDtbs
          nativeQceIceThermalDtbs
          ;
        kernel = mainlineDailyKernel;
        additionalVariants = [
          {
            kernel = deepAcWakeKernel;
            dtbs = {
              stockQceDtbs = mkQceDtbs { dtbs = deepAcWakeBoot.hardware.deviceTree.package; };
              nativeQceDtbs = deepAcWakeQceDtbs;
              nativeQceIceDtbs = deepAcWakeIceDtbs;
              nativeQceIceThermalDtbs = pkgs.callPackage ./pkgs/denali-cpu-thermal-guard-dtb.nix {
                dtbs = deepAcWakeIceDtbs;
              };
            };
          }
          {
            kernel = gmuAcWakeBuildOnlyKernel;
            dtbs = {
              stockQceDtbs = mkQceDtbs { dtbs = gmuAcWakeBoot.hardware.deviceTree.package; };
              nativeQceDtbs = gmuAcWakeQceDtbs;
              nativeQceIceDtbs = gmuAcWakeIceDtbs;
              nativeQceIceThermalDtbs = pkgs.callPackage ./pkgs/denali-cpu-thermal-guard-dtb.nix { dtbs = gmuAcWakeIceDtbs; };
            };
          }
        ];
      };
      candidateDaily =
        (dailySystem.extendModules {
          modules = [
            nativeTouch
            qceExperiment
            {
              surface.devices.denali = {
                touchscreen.native.enable = true;
                power = {
                  disableUnusedQce = true;
                  disableUnusedUfsIce = true;
                  cpuThermalGuard = true;
                };
              };
            }
          ];
        }).config;
      evaluateDaily =
        enable: disableUnusedQce: disableUnusedUfsIce: cpuThermalGuard:
        (dailySystem.extendModules {
          modules = [
            nativeTouch
            qceExperiment
            {
              surface.devices.denali = {
                touchscreen.native = { inherit enable; };
                power = { inherit disableUnusedQce disableUnusedUfsIce cpuThermalGuard; };
              };
            }
          ];
        }).config;
    in
    {
      # Hardware only: no historical users, authentication, mounts or desktop.
      denaliDailyBoot = {
        kernelParams = [ deepAcWakeParam ];
        kernelPackages = dailyBoot.boot.kernelPackages;
        dtbs = dailyBoot.hardware.deviceTree.package;
      };
      overlays.default = overlay;
      nixosModules.default = ./modules/denali.nix;
      nixosModules.denali-native-touch = nativeTouch;
      # Explicit import only; keep the stock driver in the daily and Live systems.
      nixosModules.denali-battmgr-comparison = battmgrComparisonModule;
      nixosModules.denali-deep-ac-wake-comparison = deepAcWakeModule;
      nixosModules.denali-qce-experiment = {
        imports = [
          nativeTouch
          qceExperiment
        ];
      };
      # The installed host imports these layers in order so the existing
      # firmware manifest and initrd remain unchanged.
      nixosModules.fullio-reference-render = import ./modules/denali/fullio-reference-render.nix packages;
      nixosModules.fullio-reference-clock-audit = import ./modules/denali/fullio-reference-clock-audit.nix packages;
      nixosConfigurations.surface-live = live;
      # Supply the exact ABI to NixOS's filesystem module when enabled;
      # otherwise provide only manual userspace and module access.
      nixosModules.denali-zfs-mainline =
        { config, lib, ... }:
        let
          selected = config.boot.kernelPackages.kernel.drvPath;
          zfs =
            if selected == deepAcWakeKernel.drvPath then
              dailyPkgs.callPackage ./pkgs/openzfs-mainline.nix { kernelPackages = deepAcWakePackages; }
            else if selected == gmuAcWakeBuildOnlyKernel.drvPath then
              dailyPkgs.callPackage ./pkgs/openzfs-mainline.nix { kernelPackages = gmuAcWakePackages; }
            else
              mainlineDailyZfs;
        in
        {
          assertions = [
            {
              assertion = builtins.elem selected [ mainlineDailyKernel.drvPath deepAcWakeKernel.drvPath gmuAcWakeBuildOnlyKernel.drvPath ];
              message = "OpenZFS PR support requires a locked Denali mainline kernel.";
            }
          ];
          boot.zfs = lib.mkIf config.boot.zfs.enabled {
            package = zfs;
            modulePackage = zfs;
          };
          boot.extraModulePackages = lib.mkIf (!config.boot.zfs.enabled) [ zfs ];
          environment.systemPackages = lib.mkIf (!config.boot.zfs.enabled) [ zfs ];
        };
      packages.${system} = packages // {
        # Neither the installed host nor the Live image selects these by default.
        denali-battmgr-comparison = battmgrComparison;
        denali-touch-candidate = touchModule;
        denali-touch-a1-diagnostic = touchA1Diagnostic;
        denali-touch-panel-retry = touchPanelRetry;
        denali-touch-pen = touchPen;
        denali-pen-iptsd = penIptsd;
        denali-touch-dtb-candidate = touchDtbs;
        denali-qce-disabled-dtb-candidate = stockQceDtbs;
        denali-native-touch-qce-disabled-dtb-candidate = nativeQceDtbs;
        denali-unused-ufs-ice-disabled-dtb-candidate = nativeQceIceDtbs;
        denali-cpu-thermal-guard-dtb = nativeQceIceThermalDtbs;
        surface-mainline-daily-candidate = mainlineDailyKernel;
        surface-mainline-zfs = mainlineDailyZfs;
        surface-mainline-daily-touch-candidate = touchModule;
        surface-mainline-daily-dtb-candidate = nativeQceIceThermalDtbs;
        surface-mainline-daily-selection =
          assert candidateDaily.boot.kernelPackages.kernel.drvPath == mainlineDailyKernel.drvPath;
          assert candidateDaily.hardware.deviceTree.package.drvPath == nativeQceIceThermalDtbs.drvPath;
          assert dailyPkgs.lib.any (
            p: p.drvPath == touchModule.drvPath
          ) candidateDaily.boot.extraModulePackages;
          pkgs.writeText "surface-mainline-daily-selection" mainlineDailyKernel.modDirVersion;
        denali-adreno-gmu-binding-build-only = gmuBindingBuildOnlyKernel;
        denali-adreno-gmu-acwake-build-only = gmuAcWakeBuildOnlyKernel;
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
        # Check the actual source and patch inputs, including the nixpkgs
        # randstruct patch, without depending on a compiled kernel.
        denali-mainline-patch-stack = dailyPkgs.runCommand "denali-mainline-patch-stack" {
          nativeBuildInputs = with dailyPkgs; [ gitMinimal gnupatch python3 ];
        } ''
          python3 -IB ${./tests/denali-mainline-patch-stack.py} ${mainlineDailyKernel.src} \
            ${dailyPkgs.lib.escapeShellArgs mainlineDailyKernel.patches} > postimages.sha256
          sha256sum postimages.sha256
          echo 'be1b830bcd0d861dabc7ec456300b9086ab7169fc8cb83fe340f44f1444db8ca  postimages.sha256' | sha256sum -c -
          cp postimages.sha256 "$out"
        '';
        # Use the pinned, patched source and its normal manual-config phase.
        # listnewconfig must inspect the seed, not the already resolved .config.
        denali-mainline-kconfig = mainlineDailyKernel.overrideAttrs (_: {
          pname = "denali-mainline-kconfig";
          buildPhase = ''
            seed=${./pkgs/config-denali-mainline.aarch64}
            checkNew() {
              make -s "''${makeFlags[@]}" KCONFIG_CONFIG="$1" listnewconfig
            }
            checkNew "$seed" > "$buildRoot/new-options"
            if grep '^CONFIG_' "$buildRoot/new-options"; then
              echo 'Denali kernel config has unanswered options' >&2
              exit 1
            fi
            # Negative control: the test must notice even a default-y prompt.
            grep -v '^CONFIG_AF_UNIX_OOB=' "$seed" > "$buildRoot/missing-option"
            checkNew "$buildRoot/missing-option" > "$buildRoot/negative-control"
            grep -Fx 'CONFIG_AF_UNIX_OOB=y' "$buildRoot/negative-control"
            echo "2e448679a533e5f20486baccb37a91aa6ec41b67c4a2e5b9742a247350d2e8b5  $buildRoot/.config" | sha256sum -c -
          '';
          installPhase = ''
            mkdir -p "$dev" "$modules"
            cp "$buildRoot/.config" "$out"
          '';
          postInstall = "";
          dontFixup = true;
        });
        denali-deep-ac-wake-compile =
          mainlineDailyPackages.callPackage ./pkgs/denali-deep-ac-wake-compile.nix { };
        denali-deep-ac-wake-selection =
          let
            variants = [
              deepAcWakeModule
              nativeTouch
              qceExperiment
              {
                surface.devices.denali = {
                  touchscreen.native = {
                    enable = true;
                    a1Diagnostic = true;
                    retainAcrossSuspend = true;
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
            c = (dailySystem.extendModules { modules = variants; }).config;
            gmu = (dailySystem.extendModules {
              modules = variants ++ [ { surface.devices.denali.power.gmuBindingTrial = true; } ];
            }).config;
            param = deepAcWakeParam;
            patchNames = k: map (p: p.name) k.kernelPatches;
          in
          assert builtins.elem param candidateDaily.boot.kernelParams;
          assert candidateDaily.boot.kernelPackages.kernel.drvPath == mainlineDailyKernel.drvPath;
          assert mainlineDailyKernel.modDirVersion == "7.4.0-rc4-Surface";
          assert mainlineDailyKernel.kernelPatches == gmuAcWakeBuildOnlyKernel.kernelPatches;
          assert c.boot.kernelPackages.kernel.drvPath == deepAcWakeKernel.drvPath;
          assert c.boot.kernelPackages.kernel.modDirVersion == "${mainlineDailyKernel.modDirVersion}-ACWake";
          assert patchNames deepAcWakeKernel == patchNames preStandbyDailyKernel ++ [ "denali-deep-ac-wake-comparison" ];
          assert builtins.elem param c.boot.kernelParams;
          assert builtins.any (p: p.drvPath == (mkTouchPanelRetry deepAcWakePackages).drvPath) c.boot.extraModulePackages;
          assert c.hardware.deviceTree.package.drvPath != candidateDaily.hardware.deviceTree.package.drvPath;
          assert gmu.boot.kernelPackages.kernel.drvPath == gmuAcWakeBuildOnlyKernel.drvPath;
          assert gmu.boot.kernelPackages.kernel.modDirVersion == "${deepAcWakeKernel.modDirVersion}-GMU";
          assert gmu.boot.kernelParams == c.boot.kernelParams;
          assert gmu.boot.initrd.availableKernelModules == c.boot.initrd.availableKernelModules;
          assert builtins.any (p: p.drvPath == (mkTouchPanelRetry gmuAcWakePackages).drvPath) gmu.boot.extraModulePackages;
          assert gmu.hardware.deviceTree.name == c.hardware.deviceTree.name;
          dailyPkgs.writeText "denali-deep-ac-wake-selection" "${c.boot.kernelPackages.kernel.modDirVersion}\n";
        denali-battmgr-comparison = let
          candidate = (dailySystem.extendModules { modules = [ battmgrComparisonModule ]; }).config;
          release = mainlineDailyKernel.modDirVersion;
        in assert builtins.elem "module_blacklist=qcom_battmgr" candidate.boot.kernelParams;
        assert builtins.elem "denali_battmgr_compare" candidate.boot.kernelModules;
        assert !(builtins.elem "module_blacklist=qcom_battmgr" dailyBoot.boot.kernelParams);
        dailyPkgs.runCommand "denali-battmgr-comparison-selection" { nativeBuildInputs = [ dailyPkgs.kmod ]; } ''
          set -eu
          stock=$(modinfo -b ${dailyBoot.system.modulesTree} -k ${release} -n qcom_battmgr)
          ! modinfo -b ${dailyBoot.system.modulesTree} -k ${release} denali_battmgr_compare >/dev/null 2>&1 || exit 1
          experiment=$(modinfo -b ${candidate.system.modulesTree} -k ${release} -n denali_battmgr_compare)
          case "$stock" in */kernel/drivers/power/supply/qcom_battmgr.ko*) ;; *) exit 1;; esac
          case "$(readlink -f "$experiment")" in ${battmgrComparison}/lib/modules/${release}/updates/denali_battmgr_compare.ko*) ;; *) exit 1;; esac
          # Kbuild's ephemeral signing cert need not have a printable CN.
          test "$(modinfo -F sig_id "$experiment")" = 'PKCS#7'
          ${dailyPkgs.python3}/bin/python3 -c 'from pathlib import Path; import sys; cert, ring = map(Path, sys.argv[1:]); assert cert.stat().st_size and cert.read_bytes() in ring.read_bytes()' \
            ${battmgrComparison}/lib/modules/${release}/updates/denali_battmgr_compare.ko.cer \
            ${candidate.system.modulesTree}/lib/modules/${release}/modules.cer
          printf '%s\n' "$stock" "$experiment" > "$out"
        '';
        denali-apr-composition =
          pkgs.callPackage ./pkgs/denali-apr-check.nix { kernel = mainlineDailyKernel; };
        denali-apr-compile-object = aprCompileFixed;
        denali-apr-compile-object-control = aprCompileControl;
        # The patch moves the core, so the fixed object lives in
        # drivers/platform/profile/ and the control object in drivers/acpi/.
        # The fixed object must carry the compat-kobject indirection that lets
        # the class register on an acpi_disabled device-tree boot; the control
        # object still carries the acpi_disabled gate that breaks it.
        denali-profile-compile-object = profileCompileFixed;
        denali-profile-compile-object-control = profileCompileControl;
        denali-battmgr-compile-object = battmgrCompileFixed;
        denali-battmgr-compile-object-control = battmgrCompileControl;
        # Both fixes are in ssh_ptl_shutdown(): controller removal or probe
        # unwind, not the normal SSAM suspend or shutdown callback.
        denali-ssam-ptl-compile-object = ssamPtlCompileFixed;
        denali-ssam-ptl-compile-object-control = ssamPtlCompileControl;
        denali-ssam-ptl-compile-object-diff =
          pkgs.runCommand "denali-ssam-ptl-compile-object-diff" { }
            ''
              test -s "${ssamPtlCompileFixed}/ssh_packet_layer.o"
              test -s "${ssamPtlCompileControl}/ssh_packet_layer.o"
              if cmp -s "${ssamPtlCompileFixed}/ssh_packet_layer.o" "${ssamPtlCompileControl}/ssh_packet_layer.o"; then
                echo 'the patched object is byte-identical to the control' >&2
                exit 1
              fi
              # The decisive source difference is the safe iteration, which
              # is what makes the free in the loop body safe.
              test "$(grep -cF 'list_for_each_entry_safe(p, n, &complete' "${ssamPtlCompileFixed}/source/ssh_packet_layer.c")" = 2
              test "$(grep -cF 'list_for_each_entry(p, &complete' "${ssamPtlCompileControl}/source/ssh_packet_layer.c")" = 2
              echo "fixed uses safe iteration, control does not; objects differ" > "$out"
            '';
        # The AC-triggered battery update is queued on system_wq in rc4, which
        # is not frozen for suspend. A delayed update overlapping controller
        # suspend can trip WARN_ON. The fixed object uses the freezable queue.
        denali-sbattery-compile-object = sbatteryCompileFixed;
        denali-sbattery-compile-object-control = sbatteryCompileControl;
        denali-sbattery-compile-object-diff =
          pkgs.runCommand "denali-sbattery-compile-object-diff" { }
            ''
              test -s "${sbatteryCompileFixed}/surface_battery.o"
              test -s "${sbatteryCompileControl}/surface_battery.o"
              if cmp -s "${sbatteryCompileFixed}/surface_battery.o" "${sbatteryCompileControl}/surface_battery.o"; then
                echo 'the patched object is byte-identical to the control' >&2
                exit 1
              fi
              test "$(grep -cF 'system_freezable_wq' "${sbatteryCompileFixed}/source/surface_battery.c")" = 1
              test "$(grep -cF 'system_freezable_wq' "${sbatteryCompileControl}/source/surface_battery.c")" = 0
              echo "fixed uses the freezable queue, control does not; objects differ" > "$out"
            '';
        # rc4 never disables the altmode works on unbind, so a still-running
        # worker can touch freed altmode state. The fixed object carries the
        # disable action; the control carries none.
        denali-pmic-altmode-compile-object = pmicAltmodeCompileFixed;
        denali-pmic-altmode-compile-object-control = pmicAltmodeCompileControl;
        denali-pmic-altmode-compile-object-diff =
          pkgs.runCommand "denali-pmic-altmode-compile-object-diff" { }
            ''
              test -s "${pmicAltmodeCompileFixed}/pmic_glink_altmode.o"
              test -s "${pmicAltmodeCompileControl}/pmic_glink_altmode.o"
              if cmp -s "${pmicAltmodeCompileFixed}/pmic_glink_altmode.o" "${pmicAltmodeCompileControl}/pmic_glink_altmode.o"; then
                echo 'the patched object is byte-identical to the control' >&2
                exit 1
              fi
              test "$(grep -cF 'pmic_glink_altmode_disable_work' "${pmicAltmodeCompileFixed}/source/pmic_glink_altmode.c")" = 2
              test "$(grep -cF 'pmic_glink_altmode_disable_work' "${pmicAltmodeCompileControl}/source/pmic_glink_altmode.c")" = 0
              echo "fixed disables the works on unbind, control does not; objects differ" > "$out"
            '';
        # Defensive fixes in the Gen 55 driver, not prerequisites for Denali:
        # its ADC has two reg cells and no qcom,adc-tm channel.
        denali-adc5gen3-compile-object = adc5Gen3CompileFixed;
        denali-adc5gen3-compile-object-control = adc5Gen3CompileControl;
        denali-adc5gen3-compile-object-diff =
          pkgs.runCommand "denali-adc5gen3-compile-object-diff" { }
            ''
              test -s "${adc5Gen3CompileFixed}/qcom-spmi-adc5-gen3.o"
              test -s "${adc5Gen3CompileControl}/qcom-spmi-adc5-gen3.o"
              if cmp -s "${adc5Gen3CompileFixed}/qcom-spmi-adc5-gen3.o" "${adc5Gen3CompileControl}/qcom-spmi-adc5-gen3.o"; then
                echo 'the patched object is byte-identical to the control' >&2
                exit 1
              fi
              test "$(grep -cF 'devm_kzalloc_obj(adc->dev, *aux_device)' "${adc5Gen3CompileFixed}/source/qcom-spmi-adc5-gen3.c")" = 0
              test "$(grep -cF 'devm_kzalloc_obj(adc->dev, *aux_device)' "${adc5Gen3CompileControl}/source/qcom-spmi-adc5-gen3.c")" = 1
              echo "fixed frees the aux wrapper in the release callback, control uses devm; objects differ" > "$out"
            '';
        # The fixed object must carry the teardown guard and the signed
        # temperature; the control must keep rc4's unsigned field and the
        # unguarded request path. Both are compiled from stock rc4 (no daily
        # patch touches qcom_battmgr.c).
        denali-battmgr-compile-object-diff =
          pkgs.runCommand "denali-battmgr-compile-object-diff" { }
            ''
              test -s "${battmgrCompileFixed}/qcom_battmgr.o"
              test -s "${battmgrCompileControl}/qcom_battmgr.o"
              if cmp -s "${battmgrCompileFixed}/qcom_battmgr.o" "${battmgrCompileControl}/qcom_battmgr.o"; then
                echo 'the patched object is byte-identical to the control' >&2
                exit 1
              fi
              # The signed-temperature change is observable in the object: the
              # fixed build must not carry the unsigned-field conversion.
              grep -qF 'int temperature;' "${battmgrCompileFixed}/source/qcom_battmgr.c"
              grep -qF 'unsigned int temperature;' "${battmgrCompileControl}/source/qcom_battmgr.c"
              echo "fixed and control objects differ; temperature field is signed only in the fixed source" > "$out"
            '';
        # The patch moves the core, so the fixed object lives in
        # drivers/platform/profile/ and the control object in drivers/acpi/.
        # The decisive binary difference is the undefined acpi_disabled
        # reference: the fixed core.o is ACPI-free, the control object still
        # references acpi_disabled for its gate. This proves the patch reached
        # the compiled code without touching the unrelated tree.
        denali-profile-compile-object-diff =
          pkgs.runCommand "denali-profile-compile-object-diff" { nativeBuildInputs = [ pkgs.binutils ]; }
            ''
              test -s "${profileCompileFixed}/platform_profile.o"
              test -s "${profileCompileFixed}/core.o"
              test -s "${profileCompileControl}/platform_profile.o"
              if nm -u "${profileCompileFixed}/core.o" | grep -q 'acpi_disabled'; then
                echo 'fixed core.o still references acpi_disabled' >&2
                exit 1
              fi
              nm -u "${profileCompileControl}/platform_profile.o" | grep -q 'acpi_disabled'
              # The fixed tree must carry the compat indirection and the legacy
              # ACPI shim; the control tree must not have the profile/ dir.
              test -s "${profileCompileFixed}/source/core.c"
              test -s "${profileCompileFixed}/source/acpi.c"
              test -s "${profileCompileFixed}/source/profile.h"
              test ! -e "${profileCompileControl}/source/profile"
              echo "fixed: core.o ACPI-free, compat shim present; control: acpi_disabled gate kept" > "$out"
            '';
        # The patch removes ACPI_PLATFORM_PROFILE and turns PLATFORM_PROFILE
        # into a real prompt (it was a dead symbol in the rc4 ACPI Kconfig).
        # listnewconfig must prove the seed answers the new prompt and that
        # nothing else goes unanswered on the patched tree; the resolved .config
        # is captured so a future promotion can be checked against it.
        denali-profile-kconfig = mainlineDailyKernel.overrideAttrs (old: {
          pname = "denali-profile-kconfig";
          patchFlags = [ "-p1" "--batch" "--forward" "--fuzz=0" ];
          postPatch = (old.postPatch or "") +
            pkgs.callPackage ./pkgs/denali-profile-upstream.nix { };
          buildPhase = ''
            seed=${./pkgs/config-denali-mainline.aarch64}
            make -s "''${makeFlags[@]}" KCONFIG_CONFIG="$seed" listnewconfig > "$buildRoot/new-options"
            if grep '^CONFIG_' "$buildRoot/new-options"; then
              echo 'Denali kernel config has unanswered options (patched profile)' >&2
              exit 1
            fi
            # The new prompt must be answered m, not silently defaulted.
            grep -qF 'CONFIG_PLATFORM_PROFILE=m' "$seed"
            # The dropped symbol must not be requested.
            ! grep -q 'ACPI_PLATFORM_PROFILE' "$seed"
            # Capture and pin the resolved config for a later promotion
            # comparison.
            echo "b08af3d0c08634daca12b0fe35f86351ef891c77644ac6dd178296768d313354  $buildRoot/.config" | sha256sum -c -
            cp "$buildRoot/.config" "$out"
          '';
          installPhase = ''
            mkdir -p "$dev" "$modules"
          '';
          postInstall = "";
          dontFixup = true;
        });
        # apr.c, q6apm.c and q6prm.c are the three files the four patches
        # rewrite, so their objects must differ from the control. audioreach.c
        # and topology.c are untouched and must stay byte-identical.
        denali-apr-compile-object-diff =
          pkgs.runCommand "denali-apr-compile-object-diff" { }
            ''
              for o in apr.o q6apm.o q6prm.o; do
                if cmp -s ${aprCompileFixed}/"$o" ${aprCompileControl}/"$o"; then
                  echo "$o identical: the patch did not reach the compiled code" >&2
                  exit 1
                fi
              done
              for o in audioreach.o topology.o; do
                cmp ${aprCompileFixed}/"$o" ${aprCompileControl}/"$o"
              done
              echo "three objects differ, two byte-identical" > "$out"
            '';
        denali-dp-plug = pkgs.callPackage ./pkgs/denali-dp-plug-check.nix {
          kernel = mainlineDailyKernel;
          panelDtbs = mkPanelDtbs nativeQceIceThermalDtbs;
        };
        denali-eusb2 = pkgs.callPackage ./pkgs/denali-eusb2-check.nix {
          kernel = mainlineDailyKernel;
          panelDtbs = mkPanelDtbs nativeQceIceThermalDtbs;
        };
        denali-ps883x = ps883xChecks.replay;
        denali-ps883x-control-compile-object = ps883xChecks.control;
        denali-ps883x-idle-xo-compile-object = ps883xChecks.idleXo;
        # Cheap guard for the PMIC ADC config: the DTB declares
        # qcom,spmi-adc5-gen3, so the gen3 object must exist or the PMIC ADC
        # and all eight temp-alarms stay unbound.
        denali-pmic-adc-compile-object = mainlineDailyKernel.overrideAttrs (old: {
          pname = "denali-pmic-adc-compile-object";
          buildFlags = [ "drivers/iio/adc/qcom-spmi-adc5-gen3.o" ];
          installPhase = ''
            mkdir -p "$out" "$dev" "$modules"
            cp "$buildRoot/drivers/iio/adc/qcom-spmi-adc5-gen3.o" "$out/"
          '';
          postInstall = "";
          dontFixup = true;
        });
        denali-pm-callbacks =
          pkgs.runCommand "denali-pm-callbacks-tests" { nativeBuildInputs = [ pkgs.python3 ]; } ''
            mkdir scripts tests
            cp ${./scripts/denali-pm-callbacks.py} scripts/denali-pm-callbacks.py
            cp ${./tests/denali-pm-callbacks.py} tests/denali-pm-callbacks.py
            python3 -IB tests/denali-pm-callbacks.py
            touch "$out"
          '';
        denali-pcie-timers =
          pkgs.runCommandCC "denali-pcie-timer-model" { nativeBuildInputs = [ pkgs.python3 ]; } ''
            python3 -IB ${./tests/denali-pcie-timers.py} ${mainlineDailyKernel.src} \
              ${./pkgs/config-denali-mainline.aarch64} ${./tests/denali-pcie-timers.c} > "$out"
          '';
        denali-pcie-wlan-async = pcieChecks.async;
        denali-pcie-aspm-restore = pcieChecks.aspm;
        denali-wcn7850-board =
          let
            fw = "lib/firmware/ath12k/WCN7850/hw2.0";
          in
          pkgs.runCommandCC "denali-wcn7850-board-lookup" { nativeBuildInputs = [ pkgs.python3 ]; } ''
            python3 -IB ${./tests/denali-wcn7850-board.py} \
              ${mainlineDailyKernel.src}/drivers/net/wireless/ath/ath12k \
              ${pkgs.linux-firmware}/${fw}/board-2.bin \
              ${pkgs.surfacePackages.wifiBoard}/${fw}/board.bin > "$out"
          '';
        denali-wcn7850-qmi =
          pkgs.runCommandCC "denali-wcn7850-qmi-replay" { nativeBuildInputs = [ pkgs.python3 ]; }
            ''
              cp ${./tests/denali-wcn7850-qmi.py} denali-wcn7850-qmi.py
              cp ${./tests/denali-wcn7850-qmi.c} denali-wcn7850-qmi.c
              python3 -IB denali-wcn7850-qmi.py ${mainlineDailyKernel.src} ${./pkgs/config-denali-mainline.aarch64} > "$out"
            '';
        denali-wifi-recovery =
          pkgs.runCommand "denali-wifi-recovery-tests" { nativeBuildInputs = [ pkgs.python3 ]; }
            ''
              mkdir scripts tests
              cp ${./scripts/denali-suspend-readout.py} scripts/denali-suspend-readout.py
              cp ${./scripts/denali-battery-cycle.py} scripts/denali-battery-cycle.py
              cp ${./scripts/denali-wifi-recovery.py} scripts/denali-wifi-recovery.py
              cp ${./scripts/denali-journal-window.py} scripts/denali-journal-window.py
              cp ${./scripts/denali-wifi-journal.py} scripts/denali-wifi-journal.py
              cp ${./tests/denali-battery-cycle.py} tests/denali-battery-cycle.py
              cp ${./tests/denali-wifi-recovery.py} tests/denali-wifi-recovery.py
              cp ${./tests/denali-wifi-journal.py} tests/denali-wifi-journal.py
              python3 -IB tests/denali-wifi-recovery.py
              python3 -IB tests/denali-wifi-journal.py
              touch "$out"
            '';
        denali-niri-lock-scene = pkgs.callPackage ./pkgs/denali-niri-lock-check.nix { };
        denali-gen55-check =
          pkgs.runCommand "denali-gen55-check-tests" { nativeBuildInputs = [ pkgs.python3 ]; }
            ''
              mkdir scripts tests
              cp ${./scripts/denali-gen55-check.py} scripts/denali-gen55-check.py
              cp ${./scripts/denali-gen55-night.py} scripts/denali-gen55-night.py
              cp ${./scripts/denali-suspend-readout.py} scripts/denali-suspend-readout.py
              cp ${./scripts/denali-battery-cycle.py} scripts/denali-battery-cycle.py
              cp ${./tests/denali-gen55-check.py} tests/denali-gen55-check.py
              cp ${./tests/denali-gen55-night.py} tests/denali-gen55-night.py
              cp ${./tests/denali-battery-cycle.py} tests/denali-battery-cycle.py
              python3 -IB tests/denali-gen55-check.py
              python3 -IB tests/denali-gen55-night.py
              touch "$out"
            '';
        # Real journalctl readiness and delivery, against a synthetic .journal only.
        denali-battery-journal =
          pkgs.runCommand "denali-battery-journal-tests" { nativeBuildInputs = [ pkgs.python3 pkgs.systemd ]; }
            ''
              mkdir scripts tests
              cp ${./scripts/denali-suspend-readout.py} scripts/denali-suspend-readout.py
              cp ${./scripts/denali-battery-cycle.py} scripts/denali-battery-cycle.py
              cp ${./tests/denali-battery-journal.py} tests/denali-battery-journal.py
              python3 -IB tests/denali-battery-journal.py
              touch "$out"
            '';
        denali-battery-cycle =
          pkgs.runCommand "denali-battery-cycle-tests" { nativeBuildInputs = [ pkgs.python3 ]; }
            ''
              mkdir scripts tests
              cp ${./scripts/denali-suspend-readout.py} scripts/denali-suspend-readout.py
              cp ${./scripts/denali-battery-cycle.py} scripts/denali-battery-cycle.py
              cp ${./scripts/denali-apss-window.py} scripts/denali-apss-window.py
              cp ${./scripts/denali-battery-edges.py} scripts/denali-battery-edges.py
              cp ${./scripts/denali-standby-scaling.py} scripts/denali-standby-scaling.py
              cp ${./scripts/denali-journal-window.py} scripts/denali-journal-window.py
              cp ${./scripts/denali-display-journal.py} scripts/denali-display-journal.py
              cp ${./scripts/denali-resume-journal.py} scripts/denali-resume-journal.py
              cp ${./tests/denali-suspend-readout.py} tests/denali-suspend-readout.py
              cp ${./tests/denali-battery-cycle.py} tests/denali-battery-cycle.py
              cp ${./tests/denali-apss-window.py} tests/denali-apss-window.py
              cp ${./tests/denali-battery-edges.py} tests/denali-battery-edges.py
              cp ${./tests/denali-standby-scaling.py} tests/denali-standby-scaling.py
              cp ${./tests/denali-display-journal.py} tests/denali-display-journal.py
              cp ${./tests/denali-resume-journal.py} tests/denali-resume-journal.py
              python3 -IB tests/denali-suspend-readout.py
              python3 -IB tests/denali-battery-cycle.py
              python3 -IB tests/denali-apss-window.py
              python3 -IB tests/denali-battery-edges.py
              python3 -IB tests/denali-standby-scaling.py
              python3 -IB tests/denali-display-journal.py
              python3 -IB tests/denali-resume-journal.py
              touch "$out"
            '';
        denali-fullio-suspend =
          let
            lib = dailyPkgs.lib;
            candidate =
              (dailySystem.extendModules {
                modules = [
                  {
                    users.users.fullio-test.isNormalUser = true;
                    surface.devices.denali.power.fullioDeepSuspendUser = "fullio-test";
                  }
                ];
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
        denali-adreno-gmu-compile-object = compileGmuObjects gmuBindingBuildOnlyKernel "denali-adreno-gmu-compile-object" false;
        denali-adreno-gmu-acwake-compile-object = compileGmuObjects gmuAcWakeBuildOnlyKernel "denali-adreno-gmu-acwake-compile-object" false;
        denali-adreno-gmu-rc7-fixes-compile-object = compileGmuObjects mainlineDailyKernel "denali-adreno-gmu-rc7-fixes-compile-object" true;
        denali-adreno-gmu-sysprof =
          pkgs.callPackage ./pkgs/denali-gmu-sysprof-check.nix { kernel = mainlineDailyKernel; };
        denali-adreno-gmu-acwake-build-payload =
          let
            dtb = "qcom/x1e80100-microsoft-denali-oled.dtb";
            kernel = gmuAcWakeBuildOnlyKernel;
            msmPath = "lib/modules/${kernel.modDirVersion}/kernel/drivers/gpu/drm/msm";
          in
          pkgs.runCommand "denali-adreno-gmu-acwake-build-payload" { nativeBuildInputs = [ pkgs.kmod ]; } ''
            test '${kernel.modDirVersion}' != '${deepAcWakeKernel.modDirVersion}'
            cmp ${deepAcWakeKernel}/dtbs/${dtb} ${kernel}/dtbs/${dtb}
            set -- ${kernel.modules}/${msmPath}/msm.ko*
            test "$#" = 1 && test -s "$1"
            modinfo -F alias "$1" > aliases
            grep -Fx 'of:N*T*Cqcom,adreno-gmu' aliases
            touch "$out"
          '';
        denali-adreno-gmu-build-payload =
          let
            dtb = "qcom/x1e80100-microsoft-denali-oled.dtb";
            msmPath = "lib/modules/${gmuBindingBuildOnlyKernel.modDirVersion}/kernel/drivers/gpu/drm/msm";
          in
          pkgs.runCommand "denali-adreno-gmu-build-payload" { nativeBuildInputs = [ pkgs.kmod ]; } ''
            cmp ${preStandbyDailyKernel}/dtbs/${dtb} ${gmuBindingBuildOnlyKernel}/dtbs/${dtb}
            set -- ${gmuBindingBuildOnlyKernel.modules}/${msmPath}/msm.ko*
            test "$#" = 1 && test -s "$1"
            modinfo -F alias "$1" > aliases
            grep -Fx 'of:N*T*Cqcom,adreno-gmu' aliases
            touch "$out"
          '';
        denali-touch-retry-claim = touchRetryChecks.claim;
        denali-touch-lid = touchRetryChecks.lid;
        denali-panel-retry = dailyPkgs.runCommandCC "denali-panel-retry-state" { } ''
          $CC -std=c11 -Wall -Wextra -Werror -include stdbool.h \
            -include ${./pkgs/denali-panel-retry.h} -o check ${./tests/denali-panel-retry.c}
          ./check
          touch "$out"
        '';
        denali-pen-rules = pkgs.callPackage ./pkgs/denali-pen-rules.nix { };
        denali-pen-bridge = dailyPkgs.runCommandCC "denali-pen-bridge" { } ''
          cp ${./pkgs/denali-pen.h} denali-pen.h
          $CC -std=gnu11 -Wall -Wextra -Werror -Wno-unused-parameter -UNDEBUG \
            -I. -o check ${./tests/denali-pen-bridge.c}
          ./check
          touch "$out"
        '';
        denali-native-touch-config =
          let
            stock = evaluateDaily false false false false;
            native = evaluateDaily true false false false;
            retained =
              (dailySystem.extendModules {
                modules = [
                  nativeTouch
                  {
                    surface.devices.denali.touchscreen.native = {
                      enable = true;
                      retainAcrossSuspend = true;
                    };
                  }
                ];
              }).config;
            stockQce = evaluateDaily false true false false;
            nativeQce = evaluateDaily true true false false;
            iceDisabled = evaluateDaily true true true false;
            guarded = evaluateDaily true true true true;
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
          assert !pkgs.lib.hasInfix "pm_sleep_mode=sleep" native.boot.extraModprobeConfig;
          assert pkgs.lib.hasInfix "options mshw0485_touch pm_sleep_mode=sleep" retained.boot.extraModprobeConfig;
          assert retained.boot.extraModulePackages == native.boot.extraModulePackages;
          assert retained.hardware.deviceTree.package.drvPath == native.hardware.deviceTree.package.drvPath;
          assert stockQce.hardware.deviceTree.package.drvPath == stockQceDtbs.drvPath;
          assert nativeQce.hardware.deviceTree.package.drvPath == nativeQceDtbs.drvPath;
          assert stockQce.services.iptsd.enable && !moduleInstalled stockQce;
          assert !nativeQce.services.iptsd.enable && moduleInstalled nativeQce;
          assert nativeQce.boot.kernelPackages.kernel.drvPath == native.boot.kernelPackages.kernel.drvPath;
          assert iceDisabled.hardware.deviceTree.package.drvPath == nativeQceIceDtbs.drvPath;
          assert guarded.hardware.deviceTree.package.drvPath == nativeQceIceThermalDtbs.drvPath;
          assert guarded.boot.kernelPackages.kernel.drvPath == mainlineDailyKernel.drvPath;
          assert guarded.boot.extraModulePackages == native.boot.extraModulePackages;
          pkgs.runCommand "denali-native-touch-config" { } ''
            tree=${native.system.modulesTree}/lib/modules/${native.boot.kernelPackages.kernel.modDirVersion}
            test -s "$tree/modules.cer"
            test -s "$tree/updates/mshw0485_touch.ko.cer"
            grep -q 'microsoft,mshw0485.*mshw0485_touch$' "$tree/modules.alias"
            touch "$out"
          '';
        surface-live-zfs-recovery =
          let
            c = live.config;
            release = c.boot.kernelPackages.kernel.modDirVersion;
          in
          assert release == "${preStandbyDailyKernel.modDirVersion}-Live";
          assert c.boot.kernelPackages.kernel.src.outPath == preStandbyDailyKernel.src.outPath;
          assert c.boot.kernelPackages.kernel.kernelPatches == preStandbyDailyKernel.kernelPatches;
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
          denali-iris = tools.mkShellNoCC {
            packages = with tools; [
              python3
              dtc
              ffmpeg
              gst_all_1.gstreamer
            ];
            DENALI_GST_PLUGINS = tools.lib.makeSearchPath "lib/gstreamer-1.0" (
              with tools.gst_all_1;
              [
                gstreamer.out
                gst-plugins-base
                gst-plugins-good
              ]
            );
          };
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
      );
    };
}
