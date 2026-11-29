# Pinned SoundWire subsystem commits needed by the protected FullIO
# transport on v7.4-rc4. The hashes are identical to the verified series.
{ fetchurl }:
map
  ({ rev, hash }: {
    name = "soundwire-mainline-${builtins.substring 0 12 rev}";
    patch = fetchurl {
      name = "${rev}.patch";
      url = "https://git.kernel.org/pub/scm/linux/kernel/git/vkoul/soundwire.git/patch/?id=${rev}";
      inherit hash;
    };
  })
  [
    {
      rev = "6c067677192f054bbfa815caf04f536bb8dcdee2";
      hash = "sha256-+fPEH5yYOCQqD4xPXbl+Gg7jTvSXYCUWIpOiYzeJaUw=";
    }
    {
      rev = "afd88e7ad78170040612f608203734156b8a9eb1";
      hash = "sha256-N2DGKFDcNOv/0TMVQIK/E9awLILAOLC7D4lTf1LRhN8=";
    }
    {
      rev = "ae0f780d10e3b8782e5559c22e0360c76c7bece8";
      hash = "sha256-s2wXMTJqICWbXYgPircVhFl0CDCoCl+nzwuB+oyKEO0=";
    }
    {
      rev = "7cbbfda56518bfa9360e2f303654db9f01372dc1";
      hash = "sha256-O/BQ2x+05muIDAWpSd/y4YukZFay3vu9z5SA0ymWAjg=";
    }
    {
      rev = "55207a5b69592e6ec1468baa2524b5a33845ff06";
      hash = "sha256-C1p393CZlQ3Rx8dYlbBWbRX9Tjfx7xz+7HfRgPMjG5w=";
    }
    {
      rev = "b6d625cb2a4b02ed8e9ce9251826d8534fb54296";
      hash = "sha256-XhAmmSRBtI5YpRtxKu3V1f15RkSnjzLJJxi6mSh2A0M=";
    }
    {
      rev = "d9ea256ee889f3db9f0bd07ce5d114ce92e31b4f";
      hash = "sha256-u7lZUylCTzagBboXRWdvs8bxtg9Syty5R9WjO3MjWks=";
    }
    {
      rev = "9706b821199eed1189d7ec9b17625ca07abe5248";
      hash = "sha256-4NY0rNkCuvazMbcG0LkHG7X91duUwNJZl16XH+N3RPQ=";
    }
    {
      rev = "8a681d3e04d6ddaee1412c53b6a5a9b4e01de69b";
      hash = "sha256-Ba4gUBW2dGQ692nipT4QCoVM1hRp9ipOEQuPXnh0hXE=";
    }
  ]
