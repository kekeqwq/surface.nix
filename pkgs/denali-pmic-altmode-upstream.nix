# Check-only. Applies one queued soc/qcom fix that lands cleanly on v7.4-rc4
# so the real Kbuild can compile the object on AArch64:
#
#   dc95951a  fix use-after-free of work items on unbind
#
# pmic_glink_altmode has per-port works (alt_port->work) and a single
# enable_work. On unbind, rc4 lets the client, the typec handles and the
# altmode context go away without disabling or waiting for those works, so a
# still-running worker can touch freed state. The fix adds a
# pmic_glink_altmode_disable_work() action that disables enable_work and every
# per-port work, registered after the client so on unbind the workers are
# waited for before the client is released. It uses disable (not cancel) so
# in-flight client callbacks that would requeue the work are still blocked
# until the client goes away.
#
# This is the Type-C altmode path the two PS883x retimers on this board use.
# It is a teardown race rather than a suspend race, so it is only hit if the
# driver unbinds while work is in flight; it is not on the suspend path.
#
# Do not splice this into the daily, recovery or Live kernels until runtime
# qualification on the Denali boot.
{ fetchurl }:
let
  patches = [
    {
      # soc: qcom: pmic_glink_altmode: Fix use-after-free of work items on unbind
      rev = "dc95951a6ceb6982eb357bac6a503aacf1e7d105";
      hash = "sha256-CW+57rDV7aHm5nLahtFFaLPApu7eIdps0DDACmTw5sc=";
    }
  ];
in
builtins.concatStringsSep "\n" (
  map (
    { rev, hash }:
    let
      patch = fetchurl {
        name = "${rev}.patch";
        url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/patch/?id=${rev}";
        inherit hash;
      };
    in
    "patch --batch --forward --fuzz=0 -p1 < ${patch}"
  ) patches
)
