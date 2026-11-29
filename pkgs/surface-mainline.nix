{
  linuxManualConfig,
  fetchzip,
  kernelPatches ? [ ],
  features ? {
    efiBootStub = true;
  },
  randstructSeed ? "",
  configfile ? ./config-denali-mainline.aarch64,
  mainlineReleaseSuffix ? "",
}:
let
  version = "7.4.0-rc4";
  commit = "b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f";
  release = "${version}-Surface${mainlineReleaseSuffix}";
in
linuxManualConfig {
  pname = "surface-mainline";
  inherit
    version
    configfile
    kernelPatches
    features
    randstructSeed
    ;
  modDirVersion = release;
  extraMakeFlags = [ "KERNELRELEASE=${release}" ];
  src = fetchzip {
    name = "linux-v7.4-rc4-source";
    url = "https://codeload.github.com/torvalds/linux/tar.gz/${commit}";
    extension = "tar.gz";
    hash = "sha256-dFsArfJiDGxNSPKTTXqhz9epG5ohw2+E2sufdCY2xz8=";
  };
  allowImportFromDerivation = true;
}
