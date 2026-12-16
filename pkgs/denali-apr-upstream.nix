# Check-only. Applies the four queued APR/Q6 fixes so the real Kbuild can
# compile the affected objects on AArch64. Do not splice these into the
# daily, recovery or Live kernels until runtime qualification.
{ fetchurl }:
let
  # Order matters: the GPR port UAF first, then the client-side publication,
  # then the two APR-core callback-lifetime changes.
  patches = [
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
in
builtins.concatStringsSep "\n" (
  map (
    { rev, hash }:
    let
      patch = fetchurl {
        name = "${rev}.patch";
        # These four are queued in linux-next, not torvalds/linux.
        url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/patch/?id=${rev}";
        inherit hash;
      };
    in
    "patch --batch --forward --fuzz=0 -p1 < ${patch}"
  ) patches
)
