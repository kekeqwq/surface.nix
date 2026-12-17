# Comparison only. No controller PM change is part of a bootable output.
{
  fetchurl,
  kernel,
  lib,
  python3,
  runCommand,
}:
let
  dwc = "drivers/pci/controller/dwc";
  # Independent of the WLAN experiment. This upstream fix also affects
  # the root SSD controller, and must be checked with the unmodified DPM graph.
  rev = "50844983934e98872a242b471a27e659f8bf7891";
  skipWalk = fetchurl {
    name = "${rev}.patch";
    url = "https://git.kernel.org/pub/scm/linux/kernel/git/pci/pci.git/patch/?id=${rev}";
    hash = "sha256-y6NNW5GHYGXibSGkQQjAxKo8FhGokqc7jZ/4Gn0iUFs=";
  };
  objects =
    variant: hash: patch:
    kernel.overrideAttrs (old: {
      pname = if variant == "aspm" then "denali-pcie-aspm" else "denali-pcie-async-${variant}";
      patches = old.patches ++ lib.optional (patch != null) patch;
      patchFlags = [
        "-p1"
        "--batch"
        "--forward"
        "--fuzz=0"
      ];
      postPatch = (old.postPatch or "") + ''
        sha256sum --check <<EOF
        ${hash}  ${dwc}/pcie-qcom.c
        1578359d8946f359fb80f484255e6e404d55168f1b6420f18fe2afcdbddd1297  ${dwc}/pcie-designware-host.c
        fcc83d8fa6be034ab1a6a420da209a4becdb8039d4c8005bcd4417a551e1b1ea  drivers/base/power/main.c
        479e4c440046cc6d26831e400c3d886a60a772b464a9bbc1990f8ec65f38c32e  drivers/base/core.c
        2e13d4cc434e2eed11a107343c570d1eab4b2042da0573947b745ca9e10e8bd5  drivers/base/power/power.h
        8dfc1771b63d9780e01ebb3b513921791bb96602ff9ea547af21520b6a45e007  include/linux/device.h
        5de3114682810de48ea4402ed93c08e2227618bdfa7fba515187cda599aa5504  include/linux/pci_ids.h
        EOF
      '';
      buildFlags = [
        "${dwc}/pcie-qcom.o"
        "${dwc}/pcie-designware-host.o"
      ];
      postBuild =
        lib.optionalString (variant == "wlan") ''
          ${python3}/bin/python3 -IB ${../tests/denali-pcie-async.py} . ${../tests/denali-pcie-async.c}
        ''
        + lib.optionalString (variant == "aspm") ''
          ${python3}/bin/python3 -IB ${../tests/denali-pcie-aspm.py} . \
            ${kernel.src}/${dwc}/pcie-qcom.c ${../tests/denali-pcie-aspm.c}
        '';
      installPhase = ''
        mkdir -p "$out" "$dev" "$modules"
        cp "$buildRoot/${dwc}/"pcie-{qcom,designware-host}.o "$out/"
      '';
      postInstall = "";
      dontFixup = true;
    });
  daily = objects "daily" "628ed3acbe38fba04ae12b53791c26fc9912f22fc11349e86686d4406ff891b0" null;
  wlan =
    objects "wlan" "9e9bf23e8c7435fa71a46f1a69d9223f6259a38854c3e02f3f8ce6927ab451cb"
      ./patches/denali-pcie-wlan-async-check.patch;
  aspm = objects "aspm" "85a9538ca0799d0749155c9ccb119b873551ad28c4dcbfbce09738da3b168cac" skipWalk;
  compare =
    name: candidate:
    runCommand "denali-pcie-${name}-comparison" { } ''
      for variant in ${daily} ${candidate}; do
        test -s "$variant/pcie-qcom.o"
        test -s "$variant/pcie-designware-host.o"
        (cd "$variant" && sha256sum pcie-{qcom,designware-host}.o) >> "$out"
      done
      cmp ${daily}/pcie-designware-host.o ${candidate}/pcie-designware-host.o
      diff=0
      cmp -s ${daily}/pcie-qcom.o ${candidate}/pcie-qcom.o || diff=$?
      test "$diff" -eq 1
    '';
in
{
  async = compare "async" wlan;
  aspm = compare "aspm" aspm;
}
