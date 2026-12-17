# Check-only. Applies one queued platform/surface battery fix that lands cleanly
# on v7.4-rc4 so the real Kbuild can compile the object on AArch64:
#
#   7b422125  defer the AC-triggered battery update across suspend
#
# When the AC adapter is plugged or removed, spwr_external_power_changed()
# schedules a battery update after five seconds via schedule_delayed_work()
# (system_percpu_wq on rc4). If it runs after the controller suspends, the
# state check in ssam_request_sync_submit() can warn and return -ENODEV.
# system_freezable_wq freezes before device suspend and thaws after resume;
# surface_battery_resume() also rechecks the full state. No such WARN found
# in the retained logs. Lid closure does not request suspend on this host.
#
# Do not splice this into the daily, recovery or Live kernels until runtime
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
