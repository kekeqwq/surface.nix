# Diagnostic only. None of these objects or patches belongs in a boot closure.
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
  nextPatch =
    rev: hash:
    fetchurl {
      name = "${rev}.patch";
      url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/patch/?id=${rev}";
      inherit hash;
    };
  controls = [
    "drivers/gpu/drm/msm/dp/dp_drm.o"
    "drivers/gpu/drm/display/drm_bridge_connector.o"
    "drivers/gpu/drm/msm/dp/dp_ctrl.o"
    "drivers/gpu/drm/msm/dp/dp_aux.o"
    "drivers/phy/phy-core.o"
    "drivers/phy/qualcomm/phy-qcom-qmp-combo.o"
    "drivers/usb/typec/mux/ps883x.o"
    "drivers/soc/qcom/pmic_glink_altmode.o"
  ];
  targets = [ "drivers/gpu/drm/msm/dp/dp_display.o" ] ++ controls;
  objects =
    variant: extra:
    kernel.overrideAttrs (old: {
      pname = "denali-dp-plug-${variant}";
      patches = old.patches ++ extra;
      patchFlags = [
        "-p1"
        "--batch"
        "--forward"
        "--fuzz=0"
      ];
      buildFlags = targets;
      postBuild = ''
        for key in PM=y PM_SLEEP=y DRM_MSM_DP=y DRM_DISPLAY_DP_HELPER=y DRM_AUX_BRIDGE=m DRM_AUX_HPD_BRIDGE=m \
          GENERIC_PHY=y PHY_QCOM_QMP_COMBO=m TYPEC_MUX_PS883X=m QCOM_PMIC_GLINK=m; do
          grep -Fxq "CONFIG_$key" "$buildRoot/.config"
        done
        ${python3}/bin/python3 -IB ${../tests/denali-dp-plug.py} . ${variant} \
          ${../tests/denali-dp-plug.c} ${../tests/denali-dp-resources.h} ${../tests/denali-dp-training.h}
      '';
      installPhase = ''
        mkdir -p "$out" "$dev" "$modules"
        cd "$buildRoot"
        cp ${lib.escapeShellArgs targets} "$out/"
      '';
      postInstall = "";
      dontFixup = true;
    });
  daily = objects "daily" [ ];
  upstream = objects "c354a5ff" [
    (nextPatch "c354a5ff0cefaee55e156bed0ddaf5599b5f0c9f" "sha256-SvaOt008MXO74SjUdxBuHUekl94nHN5+t3uhkn9UIaE=")
  ];
  shared = objects "one-ref" [ ./patches/denali-dp-plug-ref-check.patch ];
  skip = objects "190629f1" [
    (nextPatch "190629f1cdcd980652030435df917bd394109b1b" "sha256-/YIgVmesNQ4F/SEWQXTglh8dO5PP/0cyfBURe+A1CNI=")
  ];
in
runCommand "denali-dp-plug-comparison" { } ''
  dtb=${panelDtbs}/qcom/x1e80100-microsoft-denali-oled.dtb
  echo "587d1a856358e562c262141da016bcf0cf2d0bb1c01c1eee363b83065e08c379  $dtb" | sha256sum -c -
  fdt=${dtc}/bin/fdtget
  hex() { "$fdt" -t x "$dtb" "$@"; }
  edge() {
    local a=$1/ports/port@$2/endpoint b=$3/ports/port@$4/endpoint
    local left right
    left=$(hex "$a" phandle)
    right=$(hex "$b" phandle)
    test -n "$left" && test -n "$right" || return 1
    test "$(hex "$a" remote-endpoint)" = "$right"
    test "$(hex "$b" remote-endpoint)" = "$left"
  }
  chain() {
    local dp=/soc@0/display-subsystem@ae00000/displayport-controller@$1 phy=/soc@0/phy@$2 usb=/soc@0/usb@$3
    local mux=/soc@0/geniqup@bc0000/i2c@$4/typec-mux@8 connector=/pmic-glink/connector@$5
    for node in "$dp" "$phy" "$usb" "$mux" "$connector"; do
      test "$("$fdt" -d okay "$dtb" "$node" status)" = okay
    done
    test "$("$fdt" "$dtb" "$dp" compatible)" = qcom,x1e80100-dp
    test "$("$fdt" "$dtb" "$phy" compatible)" = qcom,x1e80100-qmp-usb3-dp-phy
    test "$("$fdt" "$dtb" "$mux" compatible)" = parade,ps8830
    test "$("$fdt" "$dtb" "$connector" compatible)" = usb-c-connector
    "$fdt" -p "$dtb" "$mux" | grep -Fx retimer-switch
    "$fdt" -p "$dtb" "$phy" | grep -Fx mode-switch
    for node in "$mux" "$phy"; do "$fdt" -p "$dtb" "$node" | grep -Fx orientation-switch; done
    test "$(hex "$dp" phys)" = "$(hex "$phy" phandle) 1"
    [[ "$(hex "$usb" phys)" == *" $(hex "$phy" phandle) 0" ]]
    edge "$dp" 1 "$phy" 2
    edge "$usb" 1 "$phy" 1
    edge "$phy" 0 "$mux" 1
    edge "$mux" 0 "$connector" 1
  }
  chain ae90000 fd5000 a600000 b8c000 0
  chain ae98000 fda000 a800000 b9c000 1
  # PHY handles share supplies even across controllers and protocols.
  supply() {
    local regulator=/soc@0/rsc@17500000/regulators-$3
    test "$("$fdt" "$dtb" "$regulator" regulator-name)" = "$4"
    test "$(hex "/soc@0/$1" "$2-supply")" = "$(hex "$regulator" phandle)"
  }
  supply phy@fd5000 vdda-phy 7/ldo1 vreg_l1j_0p8
  supply phy@fda000 vdda-phy 2/ldo2 vreg_l2d_0p9
  for addr in fd5000 fda000 aec5a00 1bfc000; do
    supply "phy@$addr" vdda-pll 7/ldo2 vreg_l2j_1p2
  done
  for addr in fd3000 fd9000; do supply "phy@$addr" vdda12 7/ldo2 vreg_l2j_1p2; done
  for pin in qreftx0 refgen2; do supply clock-controller@1fc0000 "vdda-$pin-1p2" 7/ldo2 vreg_l2j_1p2; done
  for variant in ${daily} ${upstream} ${shared} ${skip}; do
    (cd "$variant" && sha256sum ${lib.escapeShellArgs (map baseNameOf targets)}) >> "$out"
    test -s "$variant/dp_display.o"
    for obj in ${lib.escapeShellArgs (map baseNameOf controls)}; do
      test -s "$variant/$obj"
      cmp ${daily}/"$obj" "$variant/$obj"
    done
  done
  different() {
    local diff=0
    cmp -s "$1/dp_display.o" "$2/dp_display.o" || diff=$?
    test "$diff" -eq 1
  }
  different ${daily} ${upstream}
  different ${daily} ${shared}
  different ${upstream} ${shared}
  different ${daily} ${skip}
  different ${upstream} ${skip}
  different ${shared} ${skip}
''
