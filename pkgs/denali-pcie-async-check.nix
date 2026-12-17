# Comparison only. No controller PM change is part of a bootable output.
{
  kernel,
  lib,
  python3,
  runCommand,
}:
let
  dwc = "drivers/pci/controller/dwc";
  objects =
    variant: hash:
    kernel.overrideAttrs (old: {
      pname = "denali-pcie-async-${variant}";
      patches =
        old.patches ++ lib.optional (variant == "wlan") ./patches/denali-pcie-wlan-async-check.patch;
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
      postBuild = lib.optionalString (variant == "wlan") ''
        ${python3}/bin/python3 -IB ${../tests/denali-pcie-async.py} . ${../tests/denali-pcie-async.c}
      '';
      installPhase = ''
        mkdir -p "$out" "$dev" "$modules"
        cp "$buildRoot/${dwc}/"pcie-{qcom,designware-host}.o "$out/"
      '';
      postInstall = "";
      dontFixup = true;
    });
  daily = objects "daily" "628ed3acbe38fba04ae12b53791c26fc9912f22fc11349e86686d4406ff891b0";
  wlan = objects "wlan" "9e9bf23e8c7435fa71a46f1a69d9223f6259a38854c3e02f3f8ce6927ab451cb";
in
runCommand "denali-pcie-async-comparison" { } ''
  for variant in ${daily} ${wlan}; do
    test -s "$variant/pcie-qcom.o"
    test -s "$variant/pcie-designware-host.o"
    (cd "$variant" && sha256sum pcie-{qcom,designware-host}.o) >> "$out"
  done
  cmp ${daily}/pcie-designware-host.o ${wlan}/pcie-designware-host.o
  diff=0
  cmp -s ${daily}/pcie-qcom.o ${wlan}/pcie-qcom.o || diff=$?
  test "$diff" -eq 1
''
