{ runCommand, dtc, dtbs }:
runCommand "denali-cluster-idle-deep-comparator" { nativeBuildInputs = [ dtc ]; } ''
  set -euo pipefail
  name=qcom/x1e80100-microsoft-denali-oled.dtb
  src=${dtbs}/$name
  dst=$out/$name
  cluster=/psci/power-domain-cpu-cluster
  system=/psci/power-domain-system
  install -Dm0644 "$src" "$dst"
  original_system=$(fdtget -t x "$src" "$system" domain-idle-states)
  test -n "$original_system"
  for i in 0 1 2; do
    read -r -a ids <<<"$(fdtget -t x "$src" "$cluster$i" domain-idle-states)"
    test "''${#ids[@]}" -eq 2
    fdtput -t x "$dst" "$cluster$i" domain-idle-states
    fdtget -p "$dst" "$cluster$i" | grep -qx domain-idle-states
    test -z "$(fdtget -t x "$dst" "$cluster$i" domain-idle-states)"
  done
  test "$(fdtget -t x "$dst" "$system" domain-idle-states)" = "$original_system"
  cp "$dst" restored.dtb
  for i in 0 1 2; do
    read -r -a ids <<<"$(fdtget -t x "$src" "$cluster$i" domain-idle-states)"
    fdtput -t x restored.dtb "$cluster$i" domain-idle-states "''${ids[@]}"
  done
  dtc -q -s -I dtb -O dts "$src" > original.dts
  dtc -q -s -I dtb -O dts restored.dtb > restored.dts
  cmp original.dts restored.dts
''
