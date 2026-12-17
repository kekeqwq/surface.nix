# Offline comparison only. Exercise the existing panel follower and worker;
# keep intermediate .ko files out of the result and all boot selections.
{
  kernel,
  lib,
  python3,
  runCommand,
  touchPanelRetry,
  touchPen,
}:
let
  object =
    name: module: claim:
    module.overrideAttrs (old: {
      pname = "denali-retry-${name}";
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
        '';
      postBuild = lib.optionalString (name == "finger-claim") ''
        cc -std=c11 -Wall -Wextra -Werror -UNDEBUG -include stdbool.h \
          -include denali-panel-retry.h -o check ${../tests/denali-panel-retry.c}
        ./check
        ${python3}/bin/python3 -IB ${../tests/denali-touch-retry.py} ${kernel.src} \
          mshw0485_touch.c ${./denali-panel-retry.h} denali-panel-retry.h ${../tests/denali-touch-retry.c}
      '';
      installPhase = ''
        test -s mshw0485_touch.ko
        test -s mshw0485_touch.o
        mkdir -p "$out"
        cp mshw0485_touch.o "$out/"
      '';
      dontFixup = true;
    });
  pair = name: module: ''
    a=${object "${name}-control" module false}
    b=${object "${name}-claim" module true}
    status=0
    cmp -s "$a/mshw0485_touch.o" "$b/mshw0485_touch.o" || status=$?
    test "$status" = 1
    for variant in "$a" "$b"; do
      (cd "$variant" && sha256sum mshw0485_touch.o) >> "$out"
    done
  '';
in
runCommand "denali-touch-retry-comparison" { } (pair "finger" touchPanelRetry + pair "pen" touchPen)
