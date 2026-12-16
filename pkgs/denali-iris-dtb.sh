# Run with bash, dtc and coreutils. Never modify the parent or an installed DTB.
set -euo pipefail
[[ $# == 2 && -f $1 && ! -e $2 && ! -L $2 ]] || {
    echo 'Expected a Denali parent DTB and a new output filename' >&2
    exit 2
}
src=$1
dest=$2
node=/soc@0/video-codec@aa00000
memory=/reserved-memory/video@87700000
panel=/soc@0/display-subsystem@ae00000/displayport-controller@aea0000/aux-bus/panel
touch=/soc@0/geniqup@ac0000/spi@a88000/touchscreen@0
fw=qcom/x1e80100/microsoft/Denali/qcvss8380.mbn

expect() {
    local value
    value=$(fdtget -t "$1" "$src" "$2" "$3")
    [[ "$value" == "$4" ]] || {
        echo "Unexpected $2 $3: $value" >&2
        exit 1
    }
}
link_check() {
    local phandle
    phandle=$(fdtget -t x "$src" "$3" phandle)
    [[ $phandle =~ ^[0-9a-f]+$ && $phandle != 0 && $phandle != ffffffff ]]
    expect x "$1" "$2" "$phandle"
}

expect s / compatible 'microsoft,denali-oled microsoft,denali qcom,x1e80100'
expect s "$touch" compatible microsoft,mshw0485
link_check "$touch" panel "$panel"
expect s /soc@0/crypto@1dfa000 status disabled
expect s /soc@0/ufshc@1d84000 status disabled
expect s "$node" compatible 'qcom,x1e80100-iris qcom,sm8550-iris'
expect s "$node" status disabled
expect x "$node" reg '0 aa00000 0 f0000'
expect s "$node" power-domain-names 'venus vcodec0 mxc mmcx'
expect s "$node" clock-names 'iface core vcodec0_core'
expect s "$node" interconnect-names 'cpu-cfg video-mem'
expect x "$memory" reg '0 87700000 0 700000'
expect x "$memory" no-map ''
link_check "$node" memory-region "$memory"
link_check "$node" operating-points-v2 "$node/opp-table"
for prop in clocks resets iommus power-domains interconnects interrupts; do
    [[ -n $(fdtget -t x "$src" "$node" "$prop") ]] || exit 1
done
props=$(fdtget -p "$src" "$node")
if grep -Fxq firmware-name <<<"$props"; then
    echo 'Refusing to replace an existing Iris firmware selection' >&2
    exit 1
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
dst=$work/iris.dtb
cp "$src" "$dst"
chmod u+w "$dst"
fdtput -t s "$dst" "$node" firmware-name "$fw"
fdtput -t s "$dst" "$node" status okay
test "$(fdtget -t s "$dst" "$node" firmware-name)" = "$fw"
test "$(fdtget -t s "$dst" "$node" status)" = okay

# Undo just these two properties, then compare the entire canonical tree.
cp "$dst" "$work/restored.dtb"
fdtput -d "$work/restored.dtb" "$node" firmware-name
fdtput -t s "$work/restored.dtb" "$node" status disabled
dtc -q -s -I dtb -O dts "$src" > "$work/parent.dts"
dtc -q -s -I dtb -O dts "$work/restored.dtb" > "$work/restored.dts"
cmp "$work/parent.dts" "$work/restored.dts"
install -m 0644 "$dst" "$dest"
