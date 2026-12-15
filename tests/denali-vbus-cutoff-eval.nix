# Eval-only gate for modules/denali/vbus-cutoff.nix (no builds).
let
  flake = builtins.getFlake "nixpkgs";
  basePkgs = import flake {
    system = "aarch64-linux";
    overlays = [ (import ../overlay.nix) ];
  };
  lib = basePkgs.lib;
  modPath = ../modules/denali/vbus-cutoff.nix;
  stub = { options, lib, ... }: {
    options.surface.devices.denali.enable = lib.mkEnableOption "stub denali enable";
    options.boot.kernelModules = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ ];
    };
    options.boot.kernelPackages = lib.mkOption { }; # unspecified; never forced
    options.boot.extraModprobeConfig = lib.mkOption {
      type = lib.types.lines;
      default = "";
    };
    options.assertions = lib.mkOption {
      type = lib.types.listOf lib.types.anything;
      default = [ ];
    };
  };
  mkEval = extra:
    lib.evalModules {
      modules = [ stub (import modPath) ] ++ extra;
      specialArgs = { pkgs = basePkgs; };
    };
  base = {
    surface.devices.denali.enable = true;
    surface.devices.denali.vbusCutoff.enable = true;
  };
  falseCount = cfg:
    builtins.length (builtins.filter (a: !a.assertion) cfg.config.assertions);
in
{
  # enabled with one evidence GPIO and valid level: both assertions true
  t1_ok =
    let cfg = mkEval [ base { surface.devices.denali.vbusCutoff.port0Gpio = 99; } ];
    in falseCount cfg == 0 && builtins.length cfg.config.assertions == 2;

  # enabled without any GPIO: must fail assertion
  t2_no_gpio_fails =
    let cfg = mkEval [ base ];
    in falseCount cfg == 1;

  # invalid off level: must fail assertion
  t3_bad_level_fails =
    let cfg = mkEval [ base {
      surface.devices.denali.vbusCutoff.port1Gpio = 98;
      surface.devices.denali.vbusCutoff.offLevel = 2;
    } ];
    in falseCount cfg == 1;

  # disabled: module not loaded at all
  t4_disabled_empty =
    let cfg = mkEval [ { surface.devices.denali.enable = true; } ];
    in cfg.config.boot.kernelModules == [ ];

  # disabled via denali.enable=false even if cutoff enable=true
  t5_denali_off_empty =
    let cfg = mkEval [ { surface.devices.denali.vbusCutoff.enable = true; } ];
    in cfg.config.boot.kernelModules == [ ];
}