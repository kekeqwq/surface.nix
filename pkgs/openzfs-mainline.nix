# Build userspace and modules from one pin against the exact daily kernel.
{ lib, pkgs, kernelPackages }:
let
  inherit (kernelPackages) kernel kernelModuleMakeFlags;
  upstream = pkgs.callPackage (pkgs.path + "/pkgs/os-specific/linux/zfs/generic.nix") {
    configFile = "all";
    inherit kernel;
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
    # Use the same kmodigest-based Kbuild installation as native touch.
    # OpenZFS' default recursive make tolerates sign-file failure, but the
    # Surface module tree requires a real appended signature and sidecars.
    installFlags = (old.installFlags or [ ]) ++ [ "cmd_sign=true" ];
    postInstall = (old.postInstall or "") + ''
      moddir="$out/lib/modules/${kernel.modDirVersion}/extra"
      rm -f "$moddir"/{spl,zfs}.ko{,.zst,.xz,.gz,.cer}
      make -C ${kernel.dev}/lib/modules/${kernel.modDirVersion}/build \
        M="$PWD/module" INSTALL_MOD_PATH="$out" INSTALL_MOD_DIR=extra \
        ${lib.escapeShellArgs kernelModuleMakeFlags} modules_install
      for module in spl zfs; do
        test -s "$moddir/$module.ko.cer"
      done
    '';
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
zfs
