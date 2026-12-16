# Check-only. Applies two queued platform/surface aggregator fixes that land
# cleanly on v7.4-rc4 so the real Kbuild can compile the object on AArch64.
# Both are in ssh_ptl_shutdown(), the SSAM transport shutdown path that runs
# on suspend/reboot, and both are latent-crash or silent-corruption fixes:
#
#   5a73b420  use-after-free: the drain loops call ssh_packet_put() on the
#             loop variable, dropping the last reference and freeing the
#             packet before the iterator advances. list_for_each_entry_safe()
#             caches the next pointer first.
#   44bf8111  wrong completion list: pending packets moved via pending_node
#             were linked into complete_q, but their queue_node may still be
#             in use by the queue for retransmission, so the wrong node was
#             traversed and the packet could be completed twice or freed
#             while still queued.
#
# The third queued fix in this file set, 56dd7ee4 (propagate -EPROBE_DEFER
# from ssam_irq_setup), is checked separately: it only matters when the
# device describes an "ssam_wakeup-int" GPIO, which the Denali DT does not,
# so it is not hit on this board and is not included here.
#
# Do not splice these into the daily, recovery or Live kernels until runtime
# qualification on the Denali boot.
{ fetchurl }:
let
  patches = [
    {
      # platform/surface: aggregator: Fix use-after-free in ssh_ptl_shutdown()
      rev = "5a73b420516fa0ec74e6011ea4f4f3edd5eeb35d";
      hash = "sha256-cttZ7NMifPGre6jv5mLatnjAE7uaDnmYGxpoZy+0alA=";
    }
    {
      # platform/surface: aggregator: Fix wrong completion list for pending packets
      rev = "44bf81112e56758fd338a7a20aaace2927a614f0";
      hash = "sha256-x/CnGEw98Q9MDUHezSArrt1f5kC9aJZgipDt/EfenEY=";
    }
  ];
in
builtins.concatStringsSep "\n" (
  map (
    { rev, hash }:
    let
      patch = fetchurl {
        name = "${rev}.patch";
        url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/patch?id=${rev}";
        hash = hash;
      };
    in
    "patch --batch --forward --fuzz=0 -p1 < ${patch}"
  ) patches
)
