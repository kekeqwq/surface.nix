# Offline only. The leakage report was for SMB2370, not Denali's SMB2360.
# Do not put either the patch or these objects into any boot selection.
{
  dtc,
  fetchurl,
  kernel,
  lib,
  panelDtbs,
  python3,
  runCommand,
}:
let
  rev = "a6d71ecf65b357ae036012bc84b313b2e4fff679";
  disable = fetchurl {
    name = "${rev}.patch";
    url = "https://git.kernel.org/pub/scm/linux/kernel/git/phy/linux-phy.git/patch/?id=${rev}";
    hash = "sha256-aSBded2OVtB5s+vxoWxttXonycLvJYMmr4Dul3syIMw=";
  };
  objects =
    variant:
    kernel.overrideAttrs (old: {
      pname = "denali-eusb2-${variant}";
      patches = old.patches ++ lib.optional (variant != "daily") disable;
      patchFlags = [
        "-p1"
        "--batch"
        "--forward"
        "--fuzz=0"
      ];
      buildFlags = [
        "drivers/phy/phy-snps-eusb2.o"
        "drivers/phy/qualcomm/phy-qcom-eusb2-repeater.o"
      ];
      postBuild = ''
        for setting in GENERIC_PHY=y USB_DWC3_QCOM=y USB_XHCI_PLATFORM=y PHY_SNPS_EUSB2=m PHY_QCOM_EUSB2_REPEATER=m; do
          grep -Fxq "CONFIG_$setting" "$buildRoot/.config"
        done
        ${python3}/bin/python3 -IB ${../tests/denali-eusb2.py} . ${variant} ${../tests/denali-eusb2.c}
      '';
      installPhase = ''
        mkdir -p "$out" "$dev" "$modules"
        cd "$buildRoot/drivers/phy"
        cp phy-snps-eusb2.o qualcomm/phy-qcom-eusb2-repeater.o "$out/"
      '';
      postInstall = "";
      dontFixup = true;
    });
  daily = objects "daily";
  candidate = objects "a6d71ecf";
in
runCommand "denali-eusb2-comparison" { } ''
  dtb=${panelDtbs}/qcom/x1e80100-microsoft-denali-oled.dtb
  echo "587d1a856358e562c262141da016bcf0cf2d0bb1c01c1eee363b83065e08c379  $dtb" | sha256sum -c -
  fdt=${dtc}/bin/fdtget
  check_port() {
    host=/soc@0/usb@$1 hs=/soc@0/phy@$2 ss=/soc@0/phy@$3
    pmic=/soc@0/arbiter@c400000/spmi@c432000/pmic@$4
    for node in "$host" "$hs" "$ss" "$pmic"; do
      test "$("$fdt" "$dtb" "$node" status)" = okay
    done
    test "$("$fdt" "$dtb" "$host" dr_mode)" = host
    test "$("$fdt" "$dtb" "$host" phy-names)" = 'usb2-phy usb3-phy'
    for prop in wakeup-source snps,dis_u2_susphy_quirk snps,dis_enblslpm_quirk; do
      "$fdt" -p "$dtb" "$host" | grep -Fx "$prop"
    done
    test "$("$fdt" -t x "$dtb" "$host" phys)" = "$("$fdt" -t x "$dtb" "$hs" phandle) $("$fdt" -t x "$dtb" "$ss" phandle) 0"
    test "$("$fdt" "$dtb" "$hs" compatible)" = 'qcom,x1e80100-snps-eusb2-phy qcom,sm8550-snps-eusb2-phy'
    test "$("$fdt" -t x "$dtb" "$hs" phys)" = "$("$fdt" -t x "$dtb" "$pmic/phy@fd00" phandle)"
    test "$("$fdt" "$dtb" "$pmic/phy@fd00" compatible)" = qcom,smb2360-eusb2-repeater
  }
  check_port a600000 fd3000 fd5000 7
  check_port a800000 fd9000 fda000 a
  for variant in ${daily} ${candidate}; do
    test -s "$variant/phy-snps-eusb2.o"
    test -s "$variant/phy-qcom-eusb2-repeater.o"
    (cd "$variant" && sha256sum phy-snps-eusb2.o phy-qcom-eusb2-repeater.o) >> "$out"
  done
  cmp ${daily}/phy-snps-eusb2.o ${candidate}/phy-snps-eusb2.o
  diff=0
  cmp -s ${daily}/phy-qcom-eusb2-repeater.o ${candidate}/phy-qcom-eusb2-repeater.o || diff=$?
  test "$diff" -eq 1
''
