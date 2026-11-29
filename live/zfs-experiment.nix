# Explicit private-media experiment only. Do not auto-import host pools.
{ config, pkgs, ... }:
let
  zfs = pkgs.callPackage (pkgs.path + "/pkgs/os-specific/linux/zfs/generic.nix") {
    configFile = "all";
    kernel = config.boot.kernelPackages.kernel;
  } {
    version = "2.4.99";
    rev = "0d51cb602628f56d28c2bf4518cfdd1b5799fa37";
    hash = "sha256-UgqErYPHpf0MA7tTNXWwDZNSS5kkEdyLXGRHRIG0bSE=";
    # OpenZFS #19507, not an upstream-supported 7.4 release.
    kernelMinSupportedMajorMinor = "4.18";
    kernelMaxSupportedMajorMinor = "7.3";
    enableUnsupportedExperimentalKernel = true;
    kernelModuleAttribute = "zfs_unstable";
    tests = { };
  };
in
{
  boot.extraModulePackages = [ zfs ];
  environment.systemPackages = [ zfs ];
  # Explicitly leave boot.supportedFilesystems as in the base Live image:
  # no ZFS initrd import, no zpool-cache service and no secret auto-loading.
}
