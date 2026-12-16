# Check-only. Applies the upstream platform-profile split so the real Kbuild
# can compile the new ACPI-independent core on AArch64. The surface platform
# profile driver (01:03:01:00:01) is already built but stays UNBOUND because
# the ACPI core refuses to initialize when acpi_disabled (device-tree boot).
# Do not splice these into the daily, recovery or Live kernels until runtime
# qualification on the Denali boot.
{ fetchurl }:
let
  # Order matters: extract the core from ACPI first, then the class
  # notification/cleanup completion. The third queued commit (optional
  # legacy ACPI interface) only refactors how the legacy ABI is gated; with
  # CONFIG_ACPI=y and the legacy interface enabled its behaviour is identical,
  # and its Documentation/MAINTAINERS hunks do not apply to v7.4-rc4, so it is
  # left out of this check-only compile. The seed already carries
  # CONFIG_PLATFORM_PROFILE=m and CONFIG_PLATFORM_PROFILE_LEGACY=y.
  patches = [
    {
      # platform profile: Extract the core from ACPI
      rev = "699041135f75b13af046e6d847d98f28a3311aae";
      hash = "sha256-Aq/OtUTHApCYu6gTuL1eYRor0K4oBri5TKj4PaMbGiQ=";
    }
    {
      # platform profile: Complete class notifications and registration cleanup
      rev = "7cda56ade327586956bf1efe5dbb6c884bf63512";
      hash = "sha256-itFgxmTpNYKCIHEchcph1h8BGKjj/ZfnJfmUvsVbFw0=";
    }
  ];
in
builtins.concatStringsSep "\n" (
  map (
    { rev, hash }:
    let
      patch = fetchurl {
        name = "${rev}.patch";
        # These are queued in linux-next, not torvalds/linux.
        url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/patch/?id=${rev}";
        inherit hash;
      };
    in
    "patch --batch --forward --fuzz=0 -p1 < ${patch}"
  ) patches
)
