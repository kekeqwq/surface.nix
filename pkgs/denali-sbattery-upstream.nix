# Check-only. Applies one queued platform/surface battery fix that lands cleanly
# on v7.4-rc4 so the real Kbuild can compile the object on AArch64:
#
#   7b422125  defer the AC-triggered battery update across suspend
#
# When the AC adapter is plugged or removed, spwr_external_power_changed()
# schedules a battery state update after five seconds on system_wq, which is
# not frozen for system suspend. If the system suspends within those five
# seconds (charger unplugged then lid closed), the work runs after the
# Surface Aggregator controller has been suspended and the request trips
# WARN_ON() in ssam_request_do_sync_with_buffer(). Moving the work to
# system_freezable_wq freezes it before devices are suspended and thaws it
# after resume; surface_battery_resume() rechecks the full state anyway.
#
# This is on the exact suspend path we use, and we have not yet hit the WARN
# in any journal, so it is a latent correctness fix rather than a live
# regression on this board. Still a Windows-parity improvement: the battery
# gauge is part of daily use.
#
# Do not splice these into the daily, recovery or Live kernels until runtime
# qualification on the Denali boot.
{ fetchurl }:
let
  patches = [
    {
      # power: supply: surface_battery: Defer AC-triggered update across suspend
      rev = "7b4221256a4ed1d0b90de3d1ea00ade25c29670b";
      hash = "sha256-WiJmWCwBePeh2Dz/wmrC59a0nprpoJWXpXnCvHMHwlQ=";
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
