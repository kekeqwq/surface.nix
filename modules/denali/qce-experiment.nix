{
  kernel,
  stockQceDtbs,
  mkPanelDtbs,
  mkIrisDtbs,
  nativeQceDtbs,
  nativeQceIceDtbs,
  nativeQceIceThermalDtbs,
  additionalKernels ? [ ],
  additionalVariants ? [ ],
}:
{
  config,
  lib,
  ...
}:
let
  cfg = config.surface.devices.denali;
  baseDtbs = { inherit stockQceDtbs nativeQceDtbs nativeQceIceDtbs nativeQceIceThermalDtbs; };
  variant = lib.findFirst (v: v.kernel.drvPath == config.boot.kernelPackages.kernel.drvPath) null (
    map (k: { kernel = k; dtbs = baseDtbs; }) ([ kernel ] ++ additionalKernels) ++ additionalVariants
  );
  dtbs = if variant == null then baseDtbs else variant.dtbs;
in
{
  imports = [ (import ./iris.nix { inherit kernel; }) ];

  options.surface.devices.denali.power = {
    disableUnusedQce = lib.mkEnableOption ''
      the Denali OLED power experiment which disables the unused QCE device tree node
    '';
    disableUnusedUfsIce = lib.mkEnableOption ''
      the Denali OLED power experiment which disables the ICE used only by disabled UFS
    '';
    cpuThermalGuard = lib.mkEnableOption ''
      the Denali OLED kernel CPU thermal guard on the validated native-touch/QCE/ICE DTB
    '';
  };

  config = lib.mkIf (cfg.power.disableUnusedQce || cfg.power.disableUnusedUfsIce || cfg.power.cpuThermalGuard) {
    assertions = [
      {
        assertion =
          cfg.enable
          && variant != null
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
    ];
    # Each derivative validates its device-tree changes against its own parent.
    hardware.deviceTree.package = lib.mkOverride 40 (
      let
        base = if cfg.power.cpuThermalGuard then dtbs.nativeQceIceThermalDtbs
          else if cfg.power.disableUnusedUfsIce then dtbs.nativeQceIceDtbs
          else if cfg.touchscreen.native.enable then dtbs.nativeQceDtbs
          else dtbs.stockQceDtbs;
        parent = if cfg.touchscreen.native.enable && cfg.touchscreen.native.panelRecovery then mkPanelDtbs base else base;
      in
      if cfg.iris.enable then mkIrisDtbs parent else parent
    );
  };
}
