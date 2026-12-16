# Check-only. Applies the upstream platform-profile split so the real Kbuild
# can compile the new ACPI-independent core on AArch64. The surface platform
# profile driver (01:03:01:00:01) is already built but stays UNBOUND because
# the ACPI core refuses to initialize when acpi_disabled (device-tree boot).
# Do not splice these into the daily, recovery or Live kernels until runtime
# qualification on the Denali boot.
{ fetchurl }:
let
  # Order matters: extract the core from ACPI first, then the class
  # notification/cleanup completion, then the optional legacy ACPI interface.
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
    {
      # platform profile: Make legacy ACPI aggregate interface optional
      rev = "c9f47f3d6cfcb2213b7b49fd5c72b1bec5207ac1";
      hash = "sha256-VmwRL611vfsCb381cPYTLXIf2TAlDNfgs/vsQv/PEIo=";
    }
  ];
in
builtins.concatStringsSep "\n" (
  map (
    { rev, hash }:
    let
      patch = fetchurl {
        name = "${rev}.patch";
        # These three are queued in linux-next, not torvalds/linux.
        url = "https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/patch/?id=${rev}";
        inherit hash;
      };
    in
    "patch --batch --forward --fuzz=0 -p1 < ${patch}"
  ) patches
)
