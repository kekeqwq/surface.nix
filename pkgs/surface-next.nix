{
  linuxManualConfig,
  fetchgit,
  fetchzip,
  mainline ? false,
  mainlineReleaseSuffix ? "",
  kernelPatches ? [ ],
  # CONFIG_EFI_STUB=y. NixOS systemd-boot checks this attribute, not the Kconfig.
  features ? {
    efiBootStub = true;
  },
  randstructSeed ? "",
  configfile ? ./config-denali-next.aarch64,
  localVersion ? "-surface-touch",
  shortRelease ? false,
}:
let
  tag = "next-20261124";
  tagObject = "ecfab21e114b19a8425356b5b7547c471bd6ebb2";
  commit = "3dd8c790a7b7027abdd568e36db5e82ffaea7c77";
  upstreamVersion = "7.4.0-rc4";
  mainlineCommit = "b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f";
  version = if mainline then upstreamVersion else "${upstreamVersion}-${tag}";
  # NixOS passes this release explicitly to depmod, which requires a numeric
  # major.minor prefix. Keep the RC version as well, without the FullIO suffix.
  release = if mainline then "${upstreamVersion}-Surface${mainlineReleaseSuffix}" else "${upstreamVersion}-surface-${tag}";
in
linuxManualConfig {
  pname = if mainline then "surface-mainline" else "surface-next";
  inherit version;
  # Keep the numeric upstream version for Nixpkgs' feature checks. Kbuild
  # uses KERNELRELEASE for uname and module vermagic/paths; rebuildImage
  # inherits these same make flags for the zboot image.
  modDirVersion = if mainline || shortRelease then release else "${version}${localVersion}";
  extraMakeFlags =
    if mainline || shortRelease then
      [ "KERNELRELEASE=${release}" ]
    else if localVersion == "" then
      [ ]
    else
      [ "LOCALVERSION=${localVersion}" ];
  src = if mainline then fetchzip {
    name = "linux-v7.4-rc4-source";
    url = "https://codeload.github.com/torvalds/linux/tar.gz/${mainlineCommit}";
    extension = "tar.gz";
    hash = "sha256-dFsArfJiDGxNSPKTTXqhz9epG5ohw2+E2sufdCY2xz8=";
  } else fetchgit {
    name = "linux-${tag}-source";
    url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git";
    inherit tag;
    fetchSubmodules = false;
    # Verify both identities before fetchgit strips the Git metadata.
    postCheckout = ''
      test "$(git -C "$out" rev-parse refs/tags/${tag})" = ${tagObject}
      test "$(git -C "$out" rev-parse HEAD)" = ${commit}
    '';
    hash = "sha256-1NXXoLsXnVT2yu9PvWe9zec5hZeJUo/rtrB9UQW63Qs=";
  };
  # Both bases share the Denali configuration; their patch queues are explicit.
  inherit
    configfile
    kernelPatches
    features
    randstructSeed
    ;
  allowImportFromDerivation = true;
}
