{ runCommand, dtc, dtbs }:
runCommand "denali-native-touch-oled-panel-link" { nativeBuildInputs = [ dtc ]; } ''
  set -eu
  name=qcom/x1e80100-microsoft-denali-oled.dtb
  touch=/soc@0/geniqup@ac0000/spi@a88000/touchscreen@0
  panel=/soc@0/display-subsystem@ae00000/displayport-controller@aea0000/aux-bus/panel
  src=${dtbs}/$name
  test "$(fdtget "$src" "$touch" compatible)" = microsoft,mshw0485
  test "$(fdtget "$src" "$panel" compatible)" = 'samsung,atna30dw01 samsung,atna33xc20'
  ! fdtget "$src" "$touch" panel >/dev/null 2>&1 || exit 1
  h=$(fdtget -t x "$src" "$panel" phandle)
  [[ $h =~ ^[0-9a-f]+$ && $h != 0 && $h != ffffffff ]]
  install -Dm0644 "$src" "$out/$name"
  fdtput -t x "$out/$name" "$touch" panel "$h"
  test "$(fdtget -t x "$out/$name" "$touch" panel)" = "$h"
  cp "$out/$name" check.dtb
  fdtput -d check.dtb "$touch" panel
  dtc -q -s -I dtb -O dts "$src" > base.dts
  dtc -q -s -I dtb -O dts check.dtb > check.dts
  diff base.dts check.dts
''
