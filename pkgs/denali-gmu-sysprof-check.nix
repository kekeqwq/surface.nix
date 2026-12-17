# Diagnostic comparison only. In particular, bc6a4bde is not the complete
# IFPC series, and the fixture deliberately reproduces its failure cases.
{
  fetchurl,
  kernel,
  lib,
  python3,
  runCommand,
}:
let
  rev = "bc6a4bde38573449680d0787ba466008fe9d13f3";
  patch = fetchurl {
    name = "${rev}.patch";
    url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/patch/?id=${rev}";
    hash = "sha256-aUcB6t0glatEl4ZWb36YiMUcYXFZvV+ef4txXMy47wU=";
  };
  msm = "drivers/gpu/drm/msm";
  objects =
    variant: drvHash: queueHash:
    kernel.overrideAttrs (old: {
      pname = "denali-gmu-sysprof-${variant}";
      patches = old.patches ++ lib.optional (variant == "upstream") patch;
      patchFlags = [
        "-p1"
        "--batch"
        "--forward"
        "--fuzz=0"
      ];
      postPatch = (old.postPatch or "") + ''
        sha256sum --check <<EOF
        ${drvHash}  ${msm}/msm_drv.c
        ${queueHash}  ${msm}/msm_submitqueue.c
        7acef5c5c3c2bb10dece1d3c0db5c976afbfe453d1b2eb2bc05060a10e8b606a  ${msm}/adreno/adreno_device.c
        075856f49716243b3bf7d256423ea6bcf1522ce66a3cb4c47334b923cd5da5a1  ${msm}/adreno/a6xx_gpu.c
        7eac02350139d5449152f2d0bf338a71eee02652a29e04ec8eb8ae75509c25e2  ${msm}/adreno/a6xx_gmu.c
        388f9385690fe4b77a33b53c306a1e06782126adbd67592e748dce2fa956a4c6  ${msm}/msm_perfcntr.c
        EOF
      '';
      buildFlags = map (file: "${msm}/${file}.o") [
        "msm_drv"
        "msm_submitqueue"
        "msm_perfcntr"
        "adreno/a6xx_gmu"
      ];
      postBuild = ''
        ${python3}/bin/python3 -IB ${../tests/denali-gmu-sysprof.py} . \
          ${../tests/denali-gmu-sysprof.c} ${variant}
      '';
      installPhase = ''
        mkdir -p "$out" "$dev" "$modules"
        cd "$buildRoot/${msm}"
        cp msm_{drv,submitqueue,perfcntr}.o adreno/a6xx_gmu.o "$out/"
      '';
      postInstall = "";
      dontFixup = true;
    });
  daily =
    objects "daily" "55abbd4541d9b922be257899ec55ea85c8b90b5492558f59e17d83754ab8a2fa"
      "9f8714245fe595057835f06dae99d7b85292b2787ef893fe00f2460360612bb5";
  upstream =
    objects "upstream" "4c3ebf10f7742d6eebf2f1ca0554628868ea43158fc1f9ac55f32bb6991961b1"
      "1cdbe4f190e1a8c6491634215a0433e5a6b2eb9f9b7179c53a6201a5fb3a041e";
in
runCommand "denali-gmu-sysprof-comparison" { } ''
  for obj in msm_drv msm_submitqueue msm_perfcntr a6xx_gmu; do
    test -s "${daily}/$obj.o"
    test -s "${upstream}/$obj.o"
    diff=0
    cmp -s "${daily}/$obj.o" "${upstream}/$obj.o" || diff=$?
    case "$obj" in
      msm_drv|msm_submitqueue) test "$diff" -eq 1 ;;
      *) test "$diff" -eq 0 ;;
    esac
  done
  for variant in ${daily} ${upstream}; do
    (cd "$variant" && LC_ALL=C sha256sum a6xx_gmu.o msm_{drv,perfcntr,submitqueue}.o) >> "$out"
  done
''
