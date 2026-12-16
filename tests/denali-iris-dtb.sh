# bash tests/denali-iris-dtb.sh /path/to/normal/denali-oled.dtb
# Input must be the daily pre-Iris DTB with panel recovery, not a generic DTS.
set -euo pipefail
[[ $# == 1 && -r $1 ]]
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
builder=$(dirname "${BASH_SOURCE[0]}")/../pkgs/denali-iris-dtb.sh
node=/soc@0/video-codec@aa00000
mem=/reserved-memory/video@87700000
touch=/soc@0/geniqup@ac0000/spi@a88000/touchscreen@0
cp "$1" "$work/input.dtb"
bash "$builder" "$work/input.dtb" "$work/result.dtb"
cmp "$1" "$work/input.dtb"
test "$(fdtget -t s "$work/result.dtb" "$node" status)" = okay
test "$(fdtget -t s "$work/result.dtb" "$node" firmware-name)" = qcom/x1e80100/microsoft/Denali/qcvss8380.mbn
# Both tools produce canonical, sorted trees. The builder also reverses the
# changes; independently count and inspect the exact textual diff here.
dtc -q -s -I dtb -O dts "$1" > "$work/base"
dtc -q -s -I dtb -O dts "$work/result.dtb" > "$work/result"
diff -U0 "$work/base" "$work/result" > "$work/delta" || test "$?" = 1
test "$(grep -Ec '^[+-][[:space:]]' "$work/delta")" = 3
grep -Eq '^-[[:space:]]+status = "disabled";' "$work/delta"
grep -Eq '^\+[[:space:]]+status = "okay";' "$work/delta"
grep -Eq '^\+[[:space:]]+firmware-name = "qcom/' "$work/delta"

reject() {
    cp "$1" "$work/wrong.dtb"
    chmod u+w "$work/wrong.dtb"
    shift
    if [[ $1 == delete ]]; then
        fdtput -d "$work/wrong.dtb" "$2" "$3"
    else
        fdtput -t "$1" "$work/wrong.dtb" "${@:2}"
    fi
    if bash "$builder" "$work/wrong.dtb" "$work/invalid.dtb" > "$work/log" 2>&1; then
        echo "Unexpected DTB acceptance: $*" >&2
        exit 1
    fi
    test ! -e "$work/invalid.dtb"
}
reject "$1" s / compatible microsoft,denali-lcd
reject "$1" s "$node" status okay
reject "$1" s "$node" firmware-name wrong.mbn
reject "$1" delete "$node" iommus
reject "$1" x "$node" memory-region ffffffff
reject "$1" x "$node" operating-points-v2 0
reject "$1" delete "$mem" no-map
reject "$1" x "$mem" reg 0 87700000 0 800000
reject "$1" delete "$touch" panel
reject "$1" s /soc@0/crypto@1dfa000 status okay
if bash "$builder" "$1" "$work/result.dtb" >/dev/null 2>&1; then
    echo 'Unexpected overwrite of an existing output' >&2
    exit 1
fi
printf 'Only the two Iris properties changed; 10 invalid inputs and overwrite rejected.\n'
