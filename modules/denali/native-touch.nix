{
  kernel,
  touchModule,
  touchA1Diagnostic ? null,
  touchPanelRetry,
  mkPanelDtbs,
  touchDtbs,
  additionalVariants ? [ ],
}:
{
  config,
  lib,
  ...
}:
let
  cfg = config.surface.devices.denali;
  dtb = "qcom/x1e80100-microsoft-denali-oled.dtb";
  variant = lib.findFirst (v: v.kernel.drvPath == config.boot.kernelPackages.kernel.drvPath) null (
    [ { inherit kernel touchModule; } ] ++ additionalVariants
  );
in
{
  options.surface.devices.denali.touchscreen.native = {
    enable = lib.mkEnableOption ''
      the experimental Denali OLED kernel finger-touch driver (no iptsd; no pen support)
    '';
    a1Diagnostic = lib.mkEnableOption "failure-only touch Display-On A1 diagnostics on the mainline kernel";
    panelRecovery = lib.mkEnableOption ''
      defer an existing post-resume A1 retry until the internal OLED is enabled
    '';
    retainAcrossSuspend = lib.mkEnableOption ''
      the experimental native-touch HID-SPI SLEEP/ON path instead of powering off
      the controller for every system suspend
    '';
  };

  config = lib.mkIf cfg.touchscreen.native.enable {
    assertions = [
      {
        assertion = cfg.enable;
        message = "Denali native touch requires Denali hardware support.";
      }
      {
        assertion = variant != null;
        message = "Denali native touch requires a locked denaliDailyBoot kernel variant.";
      }
      {
        assertion = config.hardware.deviceTree.name == dtb;
        message = "Denali native touch requires the non-5G OLED device tree.";
      }
      {
        assertion =
          !cfg.touchscreen.native.a1Diagnostic
          || (touchA1Diagnostic != null && kernel.drvPath == config.boot.kernelPackages.kernel.drvPath);
        message = "Denali touch A1 diagnostics require the exact mainline kernel variant.";
      }
      {
        assertion = !cfg.touchscreen.native.panelRecovery || cfg.touchscreen.native.a1Diagnostic;
        message = "Denali OLED-gated recovery requires the mainline A1 diagnostic variant.";
      }
    ];
    hardware.deviceTree.package = lib.mkForce (
      let base = if variant == null then touchDtbs else variant.touchDtbs or touchDtbs;
      in if cfg.touchscreen.native.panelRecovery then mkPanelDtbs base else base
    );
    boot.extraModulePackages = lib.optional (variant != null) (
      if cfg.touchscreen.native.panelRecovery then touchPanelRetry
      else if cfg.touchscreen.native.a1Diagnostic && touchA1Diagnostic != null then touchA1Diagnostic
      else variant.touchModule
    );
    # Keep the default cold path unchanged. In this test the driver requests
    # SLEEP only for a live controller and falls back to its existing cold
    # initialization if the SLEEP or ON transaction fails.
    boot.extraModprobeConfig = lib.mkIf cfg.touchscreen.native.retainAcrossSuspend ''
      options mshw0485_touch pm_sleep_mode=sleep
    '';
    # Module selection happens via the new DT's OF modalias after reboot;
    # don't request a modules-load restart or bind/unbind the active controller.
    services.iptsd.enable = lib.mkForce false;
  };
}
