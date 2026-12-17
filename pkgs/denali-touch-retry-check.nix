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
    name: module: variant:
    let
      claim = variant != "control";
      lid = variant == "lid";
      lidHash =
        if name == "finger" then
          "7231cb5ecab8962b617c4a78a91029f9945a52e1772dc160caf352e6b58d2a4f"
        else
          "8efe71814bd652c5038bed3a3bb6718ec4811c87c599f06e5ee952c93fc890e0";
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
          echo '117d547506e73781b1d85770b16ee9742ffad0d0c657c9f8ec3b68dd2fb8b0b8  denali-lid-retry.h' | sha256sum -c -
        '';
      postBuild = lib.optionalString (name == "finger" && claim) ''
        cc -std=c11 -Wall -Wextra -Werror -UNDEBUG -include stdbool.h \
          -include denali-panel-retry.h -o check ${../tests/denali-panel-retry.c}
        ./check
        ${python3}/bin/python3 -IB ${../tests/denali-touch-retry.py} ${kernel.src} \
          mshw0485_touch.c ${./denali-panel-retry.h} denali-panel-retry.h ${../tests/denali-touch-retry.c} \
          ${lib.optionalString lid ../tests/denali-touch-lid.c}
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
