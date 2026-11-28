{
  kernel,
  stockQceDtbs,
  nativeQceDtbs,
  nativeQceIceDtbs,
  nativeQceIceThermalDtbs,
  nativeQceIceThermalClusterIdleDtbs,
  additionalKernels ? [ ],
}:
{
  config,
  lib,
  ...
}:
let
  cfg = config.surface.devices.denali;
in
{
  options.surface.devices.denali.power = {
    disableUnusedQce = lib.mkEnableOption ''
      the Denali OLED power experiment which disables the unused QCE device tree node
    '';
    disableUnusedUfsIce = lib.mkEnableOption ''
      the Denali OLED power experiment which disables the ICE used only by disabled UFS
    '';
    cpuThermalGuard = lib.mkEnableOption ''
      the Denali OLED 85°C passive CPU frequency guard on the validated native-touch/QCE/ICE DTB
    '';
    disableClusterIdleStates = lib.mkEnableOption ''
      the Denali deep-suspend comparator that empties all three CPU-cluster
      PSCI domain-idle-states, matching the ooaklee OE baseline while
      preserving the system-level PSCI state
    '';
  };

  config = lib.mkIf (cfg.power.disableUnusedQce || cfg.power.disableUnusedUfsIce || cfg.power.cpuThermalGuard || cfg.power.disableClusterIdleStates) {
    assertions = [
      {
        assertion =
          cfg.enable
          && lib.any (k: k.drvPath == config.boot.kernelPackages.kernel.drvPath) (
            [ kernel ] ++ additionalKernels
          )
          && config.hardware.deviceTree.name == "qcom/x1e80100-microsoft-denali-oled.dtb";
        message = "The QCE/ICE experiments require the locked Denali OLED daily kernel and DTB.";
      }
      {
        assertion =
          !cfg.power.disableUnusedUfsIce || (cfg.power.disableUnusedQce && cfg.touchscreen.native.enable);
        message = "The unused UFS ICE experiment requires the native touch and QCE experimental DTB.";
      }
      {
        assertion = !cfg.power.cpuThermalGuard || cfg.power.disableUnusedUfsIce;
        message = "The Denali thermal guard requires the validated native-touch/QCE/ICE DTB.";
      }
      {
        assertion = !cfg.power.disableClusterIdleStates || cfg.power.cpuThermalGuard;
        message = "The cluster-idle deep comparator requires the thermal-guard DTB as its base.";
      }
    ];
    # Each derivative validates its device-tree changes against its own parent.
    hardware.deviceTree.package = lib.mkOverride 40 (
      if cfg.power.disableClusterIdleStates then
        nativeQceIceThermalClusterIdleDtbs
      else if cfg.power.cpuThermalGuard then
        nativeQceIceThermalDtbs
      else if cfg.power.disableUnusedUfsIce then
        nativeQceIceDtbs
      else if cfg.touchscreen.native.enable then
        nativeQceDtbs
      else
        stockQceDtbs
    );
  };
}
