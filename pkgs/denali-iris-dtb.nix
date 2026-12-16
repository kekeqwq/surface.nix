{
  runCommand,
  dtc,
  dtbs,
}:
runCommand "denali-oled-iris-dtb" { nativeBuildInputs = [ dtc ]; } ''
  name=qcom/x1e80100-microsoft-denali-oled.dtb
  mkdir -p "$out/qcom"
  bash ${./denali-iris-dtb.sh} "${dtbs}/$name" "$out/$name"
''
