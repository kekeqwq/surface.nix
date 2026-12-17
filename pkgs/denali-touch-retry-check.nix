# Offline comparison only. Exercise the existing panel follower and worker;
# keep intermediate .ko files out of the result and all boot selections.
{
  dtc,
  kernel,
  lib,
  panelDtbs,
  python3,
  runCommand,
  touchPanelRetry,
  touchPen,
}:
let
  object =
    name: module: variant:
    let
      claim = variant != "control";
      lid = variant == "lid";
      lidHash =
        if name == "finger" then
          "8cdce6b89e79d658873c47238d92038acf35073bd529188155f1c26e75ffad7a"
        else
          "33e86eef540f763dca70777dd2a9049f1a1c4dc8cfeff01f264d73a1afb46174";
    in
    module.overrideAttrs (old: {
      pname = "denali-retry-${name}-${variant}";
      patchFlags = [
        "-p1"
        "--batch"
        "--forward"
        "--fuzz=0"
      ];
      postPatch =
        old.postPatch
        + ''
          echo 'fba8216d738dee4cf137d81bb17f71bf1f215dced90397ddc48087b432b2f267  denali-panel-retry.h' | sha256sum -c -
        ''
        + lib.optionalString claim ''
          patch -p1 --batch --forward --fuzz=0 < ${./patches/denali-mshw0485-retry-claim.patch}
          echo '88255ed3a66ed098778e6e93dd832cccb5a005f20b7cbf8e130d636275ffa688  denali-panel-retry.h' | sha256sum -c -
        ''
        + lib.optionalString lid ''
          patch -p1 --batch --forward --fuzz=0 < ${./patches/denali-mshw0485-lid-retry.patch}
          cp ${./denali-lid-retry.h} denali-lid-retry.h
          echo '${lidHash}  mshw0485_touch.c' | sha256sum -c -
          echo 'ee94165ac4925e6c89fcd8f389fd34cdb11a22f6541a9843db3d02d25b652ade  denali-lid-retry.h' | sha256sum -c -
          dtb=${panelDtbs}/qcom/x1e80100-microsoft-denali-oled.dtb
          echo "587d1a856358e562c262141da016bcf0cf2d0bb1c01c1eee363b83065e08c379  $dtb" | sha256sum -c -
          fdt=${dtc}/bin/fdtget
          test "$("$fdt" "$dtb" / compatible)" = "microsoft,denali-oled microsoft,denali qcom,x1e80100"
          "$fdt" -l "$dtb" / | grep -Fx gpio-keys
          test "$("$fdt" "$dtb" /gpio-keys compatible)" = gpio-keys
          test "$("$fdt" -t u "$dtb" /gpio-keys/switch-lid linux,input-type)" = 5
          test "$("$fdt" -t u "$dtb" /gpio-keys/switch-lid linux,code)" = 0
        '';
      postBuild = lib.optionalString (name == "finger" && claim) ''
        cc -std=c11 -Wall -Wextra -Werror -UNDEBUG -include stdbool.h \
          -include denali-panel-retry.h -o check ${../tests/denali-panel-retry.c}
        ./check
        ${python3}/bin/python3 -IB ${../tests/denali-touch-retry.py} ${kernel.src} \
          mshw0485_touch.c ${./denali-panel-retry.h} denali-panel-retry.h ${../tests/denali-touch-retry.c} \
          ${lib.optionalString lid "${../tests/denali-touch-lid.c} ${../tests/denali-touch-input.h}"}
      '';
      installPhase = ''
        test -s mshw0485_touch.ko
        test -s mshw0485_touch.o
        mkdir -p "$out"
        cp mshw0485_touch.o "$out/"
      '';
      dontFixup = true;
    });
  pair = control: candidate: name: module: ''
    a=${object name module control}
    b=${object name module candidate}
    status=0
    cmp -s "$a/mshw0485_touch.o" "$b/mshw0485_touch.o" || status=$?
    test "$status" = 1
    for variant in "$a" "$b"; do
      (cd "$variant" && sha256sum mshw0485_touch.o) >> "$out"
    done
  '';
  compare =
    name: control: candidate:
    let
      test = pair control candidate;
    in
    runCommand "denali-touch-${name}-comparison" { } (
      test "finger" touchPanelRetry + test "pen" touchPen
    );
in
{
  claim = compare "retry" "control" "claim";
  lid = compare "lid" "claim" "lid";
}
