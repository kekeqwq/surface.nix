{
  stdenv,
  lib,
  kernel,
  kernelModuleMakeFlags,
  python3,
  binutils,
}:
let
  kdir = "${kernel.dev}/lib/modules/${kernel.modDirVersion}/build";
in
stdenv.mkDerivation {
  pname = "denali-deep-ac-wake-compile-only";
  version = kernel.modDirVersion;
  dontUnpack = true;
  dontConfigure = true;
  dontFixup = true;
  nativeBuildInputs = kernel.moduleBuildDependencies ++ [
    python3
    binutils
  ];
  patchPhase = ''
    runHook prePatch
    for f in drivers/rpmsg/{qcom_glink_smem.c,qcom_glink_native.h} \
      drivers/soc/qcom/pmic_glink.c drivers/usb/typec/ucsi/{ucsi_glink.c,ucsi.h}; do
      install -Dm644 "${kernel.src}/$f" "$f"
    done
    patch --fuzz=0 -p1 < ${./patches/denali-deep-ac-wake-comparison.patch}
    python3 ${../tests/denali-deep-ac-wake-comparison.py} "$PWD"
    printf '%s\n' 'obj-m := drivers/rpmsg/qcom_glink_smem.o drivers/soc/qcom/pmic_glink.o drivers/usb/typec/ucsi/ucsi_glink.o' > Makefile
    runHook postPatch
  '';
  buildPhase = ''
    runHook preBuild
    make -C ${kdir} M="$PWD" ${lib.escapeShellArgs kernelModuleMakeFlags} W=1 -j"$NIX_BUILD_CORES" modules
    runHook postBuild
  '';
  # Intentionally do not export any loadable modules or a boot module.
  installPhase = ''
    runHook preInstall
    mkdir -p "$out"
    for f in drivers/rpmsg/qcom_glink_smem drivers/soc/qcom/pmic_glink drivers/usb/typec/ucsi/ucsi_glink; do
      test -s "$f.ko"
      ${binutils}/bin/readelf -h "$f.o" | grep -E 'Machine:[[:space:]]+AArch64'
      ${binutils}/bin/readelf -h "$f.o" >> "$out/elf-headers.txt"
    done
    runHook postInstall
  '';
  meta.platforms = [ "aarch64-linux" ];
}
