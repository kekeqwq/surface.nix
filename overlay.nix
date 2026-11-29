final: prev: {
  surfacePackages = final.lib.makeScope final.newScope (self: {
    surfaceMainline = self.callPackage ./pkgs/surface-mainline.nix {
      kernelPatches = [
        {
          name = "spi-geni-mainline-dma-callback";
          patch = ./pkgs/patches/spi-geni-mainline-dma-callback.patch;
        }
      ]
      ++ self.callPackage ./pkgs/touch-patches.nix { }
      ++ [
        {
          name = "edp-stream-depth-after-training";
          patch = ./pkgs/patches/edp-stream-depth-after-training.patch;
        }
      ];
    };
    kernelPackages = final.linuxPackagesFor self.surfaceMainline;
    wifiBoard = self.callPackage ./pkgs/wifi-board.nix { };
    audioTopology = self.callPackage ./pkgs/audio-topology.nix { };
    alsaUcm = prev.alsa-ucm-conf.overrideAttrs (old: {
      patches = (old.patches or [ ]) ++ [
        (final.fetchurl {
          url = "https://github.com/alsa-project/alsa-ucm-conf/commit/badb04bdff4ee808f2609d4eb270101a6212f0f2.patch";
          hash = "sha256-PHroTQAJRPQDRCC7YrFXIjhX4JuHSXevvhrxNQ9raQQ=";
        })
      ];
    });
  });
}
