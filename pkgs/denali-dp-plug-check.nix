# Diagnostic only. None of these objects or patches belongs in a boot closure.
{
  dtc,
  fetchurl,
  kernel,
  panelDtbs,
  python3,
  runCommand,
}:
let
  rev = "c354a5ff0cefaee55e156bed0ddaf5599b5f0c9f";
  guard = fetchurl {
    name = "${rev}.patch";
    url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/patch/?id=${rev}";
    hash = "sha256-SvaOt008MXO74SjUdxBuHUekl94nHN5+t3uhkn9UIaE=";
  };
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
      buildFlags = [
        "drivers/gpu/drm/msm/dp/dp_display.o"
        "drivers/gpu/drm/msm/dp/dp_drm.o"
        "drivers/gpu/drm/display/drm_bridge_connector.o"
      ];
      postBuild = ''
        for key in PM=y PM_SLEEP=y DRM_MSM_DP=y DRM_DISPLAY_DP_HELPER=y DRM_AUX_BRIDGE=m DRM_AUX_HPD_BRIDGE=m; do
          grep -Fxq "CONFIG_$key" "$buildRoot/.config"
        done
        ${python3}/bin/python3 -IB ${../tests/denali-dp-plug.py} . ${variant} ${../tests/denali-dp-plug.c}
      '';
      installPhase = ''
        mkdir -p "$out" "$dev" "$modules"
        cd "$buildRoot/drivers/gpu/drm"
        cp msm/dp/dp_{display,drm}.o display/drm_bridge_connector.o "$out/"
      '';
      postInstall = "";
      dontFixup = true;
    });
  daily = objects "daily" [ ];
  upstream = objects "c354a5ff" [ guard ];
  shared = objects "one-ref" [ ./patches/denali-dp-plug-ref-check.patch ];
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
    test "$(hex "$dp" phys)" = "$(hex "$phy" phandle) 1"
    [[ "$(hex "$usb" phys)" == *" $(hex "$phy" phandle) 0" ]]
    edge "$dp" 1 "$phy" 2
    edge "$usb" 1 "$phy" 1
    edge "$phy" 0 "$mux" 1
    edge "$mux" 0 "$connector" 1
  }
  chain ae90000 fd5000 a600000 b8c000 0
  chain ae98000 fda000 a800000 b9c000 1
  for variant in ${daily} ${upstream} ${shared}; do
    (cd "$variant" && sha256sum dp_display.o dp_drm.o drm_bridge_connector.o) >> "$out"
    for obj in dp_display dp_drm drm_bridge_connector; do test -s "$variant/$obj.o"; done
    cmp ${daily}/dp_drm.o "$variant/dp_drm.o"
    cmp ${daily}/drm_bridge_connector.o "$variant/drm_bridge_connector.o"
  done
  different() {
    local diff=0
    cmp -s "$1/dp_display.o" "$2/dp_display.o" || diff=$?
    test "$diff" -eq 1
  }
  different ${daily} ${upstream}
  different ${daily} ${shared}
  different ${upstream} ${shared}
''
