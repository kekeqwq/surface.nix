# Denali USB-C VBUS suspend cutoff experiment (branch A only).
#
# Gated: nothing changes until vbusCutoff.enable is set explicitly, and the
# GPIO numbers/off level must come from board-level continuity evidence
# (docs/denali-vbus-board-probe-plan.md, docs/denali-vbus-cutoff-
# implementation.md). The kernel variant adds drivers/misc/denali-vbus-cutoff.c
# and CONFIG_DENALI_VBUS_CUTOFF=m; the module is only loaded when enabled.
{ config, lib, pkgs, ... }:
let
  cfg = config.surface.devices.denali.vbusCutoff;
  baseKernel = pkgs.surfacePackages.surfaceMainline;
  cutoffKernel = pkgs.callPackage ../pkgs/surface-mainline.nix {
    kernelPatches = baseKernel.kernelPatches ++ [
      {
        patch = ../pkgs/patches/denali-vbus-cutoff.patch;
        name = "denali-vbus-cutoff";
      }
    ];
    # NOTE: kernel build.nix does builtins.readFile configfile at EVAL time,
    # so this must be a real repo file, not a writeText derivation (a
    # writeText output does not exist until build time and fails eval with
    # "path ... .drv is not valid").
    configfile = ../pkgs/config-denali-vbus-cutoff.aarch64;
  };
in
{
  options.surface.devices.denali.vbusCutoff = {
    enable = lib.mkEnableOption ''
      the Denali USB-C VBUS suspend cutoff experiment. Requires evidence-based
      GPIO numbers; never enable on guessed GPIOs'';
    port0Gpio = lib.mkOption {
      type = lib.types.int;
      default = -1;
      description = "TLMM GPIO driving the port0 VBUS switch EN, or -1";
    };
    port1Gpio = lib.mkOption {
      type = lib.types.int;
      default = -1;
      description = "TLMM GPIO driving the port1 VBUS switch EN, or -1";
    };
    offLevel = lib.mkOption {
      type = lib.types.int;
      default = 0;
      description = "GPIO level that turns the VBUS switch off (0 or 1)";
    };
    maskUsbWake = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        mask a600000.usb/a800000.usb wake while cutoff is active (the known
        phone-insertion wake path); gpio-keys wake is never touched'';
    };
  };

  config = lib.mkIf (config.surface.devices.denali.enable && cfg.enable) {
    boot.kernelPackages = pkgs.linuxPackagesFor cutoffKernel;
    boot.kernelModules = [ "denali-vbus-cutoff" ];
    boot.extraModprobeConfig = ''
      options denali-vbus-cutoff port0_gpio=${toString cfg.port0Gpio} port1_gpio=${toString cfg.port1Gpio} off_level=${toString cfg.offLevel} mask_usb_wake=${
        if cfg.maskUsbWake then "1" else "0"
      }
    '';
    assertions = [
      {
        assertion = cfg.port0Gpio >= 0 || cfg.port1Gpio >= 0;
        message = "surface.devices.denali.vbusCutoff.enable requires at least one evidence-based GPIO";
      }
      {
        assertion = cfg.offLevel == 0 || cfg.offLevel == 1;
        message = "surface.devices.denali.vbusCutoff.offLevel must be 0 or 1";
      }
    ];
  };
}