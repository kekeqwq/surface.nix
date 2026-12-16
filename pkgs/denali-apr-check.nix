# Check-only. The four upstream APR/Q6 fixes are replayed on the real pinned
# FullIO daily stack and must produce the reviewed candidate digests.  They
# are NOT spliced into the daily, recovery or Live kernels until runtime
# qualification, and this object never reaches a boot image.
{
  fetchurl,
  gnupatch,
  gitMinimal,
  kernel,
  lib,
  python3,
  runCommandCC,
  stdenv,
}:
let
  # Upstream fixes, ordered as the queue published them.
  aprPatches = [
    {
      # soc: qcom: apr: Fix theoretical use-after-free of GPR port on removal
      rev = "a5d51dee5f570362f262301dcdab66ebb6aaf634";
      hash = "sha256-DXjcY2Hc8O6bPwC+1JVNDjqDGl6P8lLDuRkiE36AX2o=";
    }
    {
      # ASoC: qcom: q6apm/q6prm: publish driver data with release semantics
      rev = "822f34b6506fa91bf943721487d75dc55693cfb7";
      hash = "sha256-nmPPr3sfvnif20wrbSLPbiy7tJytYztyvT9HfoRcIBg=";
    }
    {
      # soc: qcom: apr: Install GPR callback before client probe
      rev = "c12be8fcd6ca53fa923d514a3c88aa69e66be540";
      hash = "sha256-DThocCaKzeA8XW2IyxHolZv3jVHtahgvVwA4k1O6960=";
    }
    {
      # soc: qcom: apr: Flush RX workqueue on device removal
      rev = "d585740aaf1049fdd2ff033a5f259e41abb2947b";
      hash = "sha256-xFByY+OduAz4j1Pc/daDJ5s9BoRia3e1wSm/yclsISY=";
    }
  ];
  fetch =
    { rev, hash }:
    fetchurl {
      name = "${rev}.patch";
      url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/patch/?id=${rev}";
      inherit hash;
    };
in
runCommandCC "denali-apr-check"
  {
    nativeBuildInputs = [
      gnupatch
      gitMinimal
      python3
    ];
  }
  ''
    mkdir -p tests
    cp ${../tests/denali-apr-replay.py} tests/denali-apr-replay.py
    cp ${../tests/denali-apr.py} tests/denali-apr.py
    cp ${../tests/denali-apr.c} tests/denali-apr.c
    python3 -IB tests/denali-apr-replay.py \
      ${kernel.src} \
      ${lib.escapeShellArgs kernel.patches} \
      ${lib.concatMapStringsSep " " (p: "--apr-patch ${fetch p}") aprPatches} \
      --patch-bin ${gnupatch}/bin/patch \
      --cc ${stdenv.cc}/bin/cc \
      --c-fixture tests/denali-apr.c \
      --apr-py tests/denali-apr.py
    touch "$out"
  ''
