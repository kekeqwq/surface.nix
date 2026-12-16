# Only used by the object/fault-injection check. Keep these two changes out
# of the daily, recovery and Live kernels until native/PM comparison.
{ fetchurl, gnupatch, lib }:
let
  backports = [
    {
      rev = "575c09d24b6b3759c4a15e6130788ac3dd7ca509";
      hash = "sha256-E5WQjRCxXnuxYfgcAtvyciiXafcbFvFx5ITCZArN/wo=";
    }
    {
      rev = "0989920b0904cc27ee79dbcdc384aef49298bde3";
      hash = "sha256-aD2N8cwj6EaYyXIE2r3Lqls+fJmMJgvc0icVAmXJ2vo=";
    }
  ];
  apply =
    { rev, hash }:
    let
      patch = fetchurl {
        name = "${rev}.patch";
        url = "https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/patch/?id=${rev}";
        inherit hash;
      };
    in
    ''
      ${gnupatch}/bin/patch --batch --forward --fuzz=0 -p1 < ${patch}
    '';
in
lib.concatMapStrings apply backports
