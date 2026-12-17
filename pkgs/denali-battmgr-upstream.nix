# Check-only. Applies the four queued qcom_battmgr fixes that land cleanly on
# v7.4-rc4 so the real Kbuild can compile the object on AArch64. All four are
# stable-tagged correctness fixes:
#
#   4f9bf356  pmic_glink client use-after-free on unbind (teardown ordering)
#   82d5c85e  hold battmgr->lock in qcom_battmgr_enable_worker()
#   1deea85d  negative battery temperature is mangled to a huge positive value
#   ffce9bb7  charge threshold writes report success when the firmware failed
#
# Propagating transport errors does not provide firmware readback or a
# disable operation. Do not use threshold writes as a live acceptance test.
#
# A fifth queued fix, cfbb37e6 ("complete ack on callback payload errors"),
# does not apply to rc4: hunks 2-5 conflict in both callbacks, so it needs the
# later refactor and is left out rather than fuzzed in.
#
# Do not splice these into the daily, recovery or Live kernels until runtime
# qualification on the Denali boot.
{ fetchurl }:
let
  patches = [
    {
      # power: supply: qcom_battmgr: Fix pmic_glink client use-after-free on unbind
      rev = "4f9bf356cbfb8aa6e73b1d05e182445723a4bb49";
      hash = "sha256-0aIL8rz5FBDC2euaPl8JMoEKhIjrIVXhQ1+/IEN+R2o=";
    }
    {
      # power: supply: qcom_battmgr: Hold battmgr->lock in qcom_battmgr_enable_worker()
      rev = "82d5c85ec288d23ea382644348e9d263b93cdc5a";
      hash = "sha256-8wVrcQznYSi7Wx2i6aYJ0M/KRbn++yaOsXZbodhzdTs=";
    }
    {
      # power: supply: qcom_battmgr: fix negative temperature values
      rev = "1deea85dbbee9604bb17297178832399c43530b8";
      hash = "sha256-Cycyf2fDPTE1MCoDpcDyzYLcUcFdlXY+ZxPpXu1r/8s=";
    }
    {
      # power: supply: qcom_battmgr: return charge threshold write errors
      rev = "ffce9bb777f28733e981928fb19f2d13be40b6b9";
      hash = "sha256-f6pLSGEHGobH34eufo+rLpgw8idtBjvueEcGhe1SZm0=";
    }
  ];
in
builtins.concatStringsSep "\n" (
  map (
    { rev, hash }:
    let
      patch = fetchurl {
        name = "${rev}.patch";
        # Queued in linux-next, not torvalds/linux.
        url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/patch/?id=${rev}";
        inherit hash;
      };
    in
    "patch --batch --forward --fuzz=0 -p1 < ${patch}"
  ) patches
)
