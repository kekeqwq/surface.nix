{ runCommand, systemd }:
runCommand "denali-pen-rules" { nativeBuildInputs = [ systemd ]; } ''
  file="$out/lib/udev/rules.d/72-denali-pen.rules"
  install -Dm644 ${../modules/denali/72-denali-pen.rules} "$file"
  udevadm verify "$file"
  for id in 001C:045E:0C83.000f 001C:045E:0C83.0100; do
    test "$(systemd-escape --path "/dev/surface/denali/pen/$id")" = "dev-surface-denali-pen-$id"
    test "$(systemd-escape --template=denali-pen@.service "$id")" = "denali-pen@$id.service"
  done
''
