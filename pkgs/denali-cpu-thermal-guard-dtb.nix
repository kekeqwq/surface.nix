{
  runCommand,
  dtc,
  dtbs,
}:
runCommand "denali-cpu-thermal-guard-dtb" { nativeBuildInputs = [ dtc ]; } ''
  set -euo pipefail
  name=qcom/x1e80100-microsoft-denali-oled.dtb
  src=${dtbs}/$name
  outDtb=$out/$name
  thermal=/thermal-zones
  tripName=denali-passive-trip
  mapName=denali-passive-map
  hardTripName=denali-minimum-frequency-trip
  hardMapName=denali-minimum-frequency-map
  # Millidegrees C. Throttle early, then select the lowest CPU frequency
  # allowed by the cooling driver, without requesting a shutdown.
  passive=70000
  hardPassive=80000
  hysteresis=5000
  # Do not spend the first several step_wise iterations just below max.
  # The three qualified cpufreq cooling devices have 12/13/13 states.
  firstCoolingState=6

  dtc -q -s -I dtb -O dts "$src" >original.dts
  # Allocate new local references above all existing FDT phandles.
  next=1
  while read -r phandle; do
    n=$((16#$phandle))
    if (( n >= next )); then next=$((n + 1)); fi
  done < <(grep -oE '^[[:space:]]*(linux,)?phandle = <0x[0-9a-f]+>;' original.dts | cut -d x -f2 | cut -d '>' -f1)
  test "$next" -gt 1
  test "$next" -lt 4294967265
  install -Dm0644 "$src" "$outDtb"

  for cluster in 0 1 2; do
    case $cluster in
      0) cpu=/cpus/cpu@0; maxCoolingState=12 ;;
      1) cpu=/cpus/cpu@10000; maxCoolingState=13 ;;
      2) cpu=/cpus/cpu@20000; maxCoolingState=13 ;;
    esac
    test "$(fdtget -t u "$src" "$cpu" '#cooling-cells')" = 2
    cpuPhandle=$(fdtget -t x "$src" "$cpu" phandle)
    for zone in cpu"$cluster"-{0,1,2,3}-{top,btm}-thermal cpuss"$cluster"-{top,btm}-thermal; do
      z=$thermal/$zone
      trips=$z/trips
      maps=$z/cooling-maps
      # Qualify the exact baseline: no existing passive polling or cooling maps,
      # and an unchanged critical trip. Disabled sensors remain disabled.
      critical=$(fdtget -l "$src" "$trips")
      [[ $critical =~ ^[a-z0-9-]+$ ]]
      test "$(fdtget -t s "$src" "$trips/$critical" type)" = critical
      test "$(fdtget -t u "$src" "$trips/$critical" temperature)" = 115000
      ! fdtget "$src" "$z" polling-delay-passive >/dev/null 2>&1
      ! fdtget -p "$src" "$maps" >/dev/null 2>&1

      point=$(printf '%x' "$next")
      hardPoint=$(printf '%x' "$((next + 1))")
      hardState=$(printf '%x' "$maxCoolingState")
      next=$((next + 2))
      fdtput -t u "$outDtb" "$z" polling-delay-passive 100
      fdtput -c "$outDtb" "$trips/$tripName"
      fdtput -t u "$outDtb" "$trips/$tripName" temperature "$passive"
      fdtput -t u "$outDtb" "$trips/$tripName" hysteresis "$hysteresis"
      fdtput -t s "$outDtb" "$trips/$tripName" type passive
      fdtput -t x "$outDtb" "$trips/$tripName" phandle "$point"
      fdtput -cp "$outDtb" "$maps/$mapName"
      fdtput -t x "$outDtb" "$maps/$mapName" trip "$point"
      fdtput -t x "$outDtb" "$maps/$mapName" cooling-device "$cpuPhandle" "$firstCoolingState" ffffffff
      test "$(fdtget -t s "$outDtb" "$trips/$tripName" type)" = passive
      test "$(fdtget -t u "$outDtb" "$trips/$tripName" temperature)" = "$passive"
      test "$(fdtget -t u "$outDtb" "$trips/$tripName" hysteresis)" = "$hysteresis"
      test "$(fdtget -t u "$outDtb" "$trips/$critical" temperature)" = 115000
      test "$(fdtget -t u "$outDtb" "$z" polling-delay-passive)" = 100
      test "$(fdtget -t x "$outDtb" "$maps/$mapName" trip)" = "$(fdtget -t x "$outDtb" "$trips/$tripName" phandle)"
      test "$(fdtget -t x "$outDtb" "$maps/$mapName" cooling-device)" = "$cpuPhandle $firstCoolingState ffffffff"
      fdtput -c "$outDtb" "$trips/$hardTripName"
      fdtput -t u "$outDtb" "$trips/$hardTripName" temperature "$hardPassive"
      fdtput -t u "$outDtb" "$trips/$hardTripName" hysteresis "$hysteresis"
      fdtput -t s "$outDtb" "$trips/$hardTripName" type passive
      fdtput -t x "$outDtb" "$trips/$hardTripName" phandle "$hardPoint"
      fdtput -cp "$outDtb" "$maps/$hardMapName"
      fdtput -t x "$outDtb" "$maps/$hardMapName" trip "$hardPoint"
      fdtput -t x "$outDtb" "$maps/$hardMapName" cooling-device "$cpuPhandle" "$hardState" "$hardState"
      test "$(fdtget -t s "$outDtb" "$trips/$hardTripName" type)" = passive
      test "$(fdtget -t u "$outDtb" "$trips/$hardTripName" temperature)" = "$hardPassive"
      test "$(fdtget -t u "$outDtb" "$trips/$hardTripName" hysteresis)" = "$hysteresis"
      test "$(fdtget -t x "$outDtb" "$maps/$hardMapName" trip)" = "$(fdtget -t x "$outDtb" "$trips/$hardTripName" phandle)"
      test "$(fdtget -t x "$outDtb" "$maps/$hardMapName" cooling-device)" = "$cpuPhandle $hardState $hardState"
      printf '%s\n' "$z" >>zones
    done
  done

  test "$(wc -l < zones)" = 30
  cp "$outDtb" restored.dtb
  while read -r z; do
    fdtput -d restored.dtb "$z" polling-delay-passive
    fdtput -r restored.dtb "$z/trips/$tripName" "$z/trips/$hardTripName" "$z/cooling-maps"
  done <zones
  dtc -q -s -I dtb -O dts restored.dtb >restored.dts
  cmp original.dts restored.dts
''
