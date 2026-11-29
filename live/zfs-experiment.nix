# Explicit private-media experiment only. Do not auto-import host pools.
{ config, lib, pkgs, ... }:
let
  upstream = pkgs.callPackage (pkgs.path + "/pkgs/os-specific/linux/zfs/generic.nix") {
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
  zfs = upstream.overrideAttrs (old: {
    # This revision no longer calls mount/umount from zfs_ctldir.c.
    # Remove just the obsolete stable-package substitution, retaining the
    # other nixpkgs packaging fixes. The remaining NFS helper uses /bin/sh.
    postPatch =
      let
        before = lib.splitString ''substituteInPlace ./module/os/linux/zfs/zfs_ctldir.c'' old.postPatch;
        after = lib.splitString "\n" (builtins.elemAt before 1);
      in
      assert builtins.length before == 2 && lib.hasInfix "umount" (builtins.elemAt after 1)
        && lib.hasInfix "mount" (builtins.elemAt after 2);
      lib.replaceStrings
        [ "./lib/libshare/os/linux/nfs.c" "./lib/libshare/smb.h" ]
        [ "./lib/libzfs/os/linux/libzfs_share_nfs.c" "./lib/libzfs/libzfs_share.h" ]
        (builtins.head before + "\n" + lib.concatStringsSep "\n" (lib.drop 3 after) + ''
          substituteInPlace ./module/os/linux/zfs/zfs_ctldir.c \
            --replace-fail '"/bin/sh", "-c"' '"${pkgs.runtimeShell}", "-c"'
        '');
  });
in
{
  boot.extraModulePackages = [ zfs ];
  environment.systemPackages = [ zfs ];
  # Explicitly leave boot.supportedFilesystems as in the base Live image:
  # no ZFS initrd import, no zpool-cache service and no secret auto-loading.
}
