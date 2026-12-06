{ stdenv, lib, kernel, kernelModuleMakeFlags, kmod }:
let
  kdir = "${kernel.dev}/lib/modules/${kernel.modDirVersion}/build";
in
stdenv.mkDerivation {
  pname = "denali-battmgr-no-subscription";
  version = kernel.modDirVersion;
  dontUnpack = true;
  postPatch = ''
    mkdir -p drivers/power/supply
    cp ${kernel.src}/drivers/power/supply/qcom_battmgr.c drivers/power/supply/
    patch --fuzz=0 -p1 < ${./patches/denali-battmgr-no-subscription.patch}
    cd drivers/power/supply
    mv qcom_battmgr.c denali_battmgr_compare.c
    printf 'obj-m := denali_battmgr_compare.o\n' > Makefile
  '';
  nativeBuildInputs = kernel.moduleBuildDependencies ++ [ kmod ];
  dontConfigure = true;
  dontStrip = true;
  dontPatchELF = true;
  buildPhase = ''
    make -C ${kdir} M="$PWD" ${lib.escapeShellArgs kernelModuleMakeFlags} W=1 -j"$NIX_BUILD_CORES" modules
    test "$(modinfo -F name denali_battmgr_compare.ko)" = denali_battmgr_compare
    modinfo -F alias denali_battmgr_compare.ko | grep -Fx 'auxiliary:pmic_glink.power-supply'
  '';
  installPhase = ''
    make -C ${kdir} M="$PWD" ${lib.escapeShellArgs kernelModuleMakeFlags} INSTALL_MOD_DIR=updates \
      INSTALL_MOD_PATH="$out" DEPMOD=true modules_install
    dir="$out/lib/modules/${kernel.modDirVersion}"
    rm -f "$dir/build" "$dir/source"
    test -s "$dir/updates/denali_battmgr_compare.ko.cer"
  '';
  meta.platforms = [ "aarch64-linux" ];
}
