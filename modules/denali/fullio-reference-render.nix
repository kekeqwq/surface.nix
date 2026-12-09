packages:
{
  config,
  lib,
  pkgs,
  ...
}:
let
  dtb = "x1e80100-microsoft-denali-oled.dtb";
  suspendUser = config.surface.devices.denali.power.fullioDeepSuspendUser;
  kernel = import ./with-hhkb.nix {
    enabled = config.surface.devices.denali.keyboard.hhkb.enable or false;
    kernel = packages.fullio-checked-capture-kernel;
  };
  # The DTB must come from the exact kernel selected for boot.
  renderKernel = config.boot.kernelPackages.kernel;
  renderDtbs =
    pkgs.runCommand "denali-fullio-reference-render-dtbs"
      {
        nativeBuildInputs = [ pkgs.dtc ];
      }
      ''
        install -Dm644 ${renderKernel}/dtbs/qcom/${dtb} "$out/qcom/${dtb}"
        # The native protected render route replaces the silent fixture marker.
        fdtget "$out/qcom/${dtb}" /sound microsoft,denali-fullio-muted-test
        fdtput -d "$out/qcom/${dtb}" /sound microsoft,denali-fullio-muted-test
        fdtput "$out/qcom/${dtb}" /sound microsoft,denali-fullio-reference-render
        ${''
          fdtput "$out/qcom/${dtb}" /sound microsoft,denali-fullio-checked-capture
          fdtget "$out/qcom/${dtb}" /sound microsoft,denali-fullio-checked-capture
        ''}
        ${""}
        swr=/soc@0/soundwire@6b10000
        ${''
          fdtget "$out/qcom/${dtb}" "$swr" qcom,denali-fullio-feedback
          fdtput "$out/qcom/${dtb}" "$swr" qcom,denali-fullio-pm-transition-audit
          fdtput "$out/qcom/${dtb}" "$swr" qcom,denali-fullio-link-gate
          fdtput "$out/qcom/${dtb}" "$swr" qcom,denali-fullio-wait-frame-stop
          fdtget "$out/qcom/${dtb}" "$swr" qcom,denali-fullio-pm-transition-audit
          fdtget "$out/qcom/${dtb}" "$swr" qcom,denali-fullio-link-gate
          fdtget "$out/qcom/${dtb}" "$swr" qcom,denali-fullio-wait-frame-stop
        ''}
        ${''
          fdtget "$out/qcom/${dtb}" "$swr" qcom,denali-fullio-feedback
          fdtput "$out/qcom/${dtb}" "$swr" qcom,denali-fullio-sidechain-audit
          fdtget "$out/qcom/${dtb}" "$swr" qcom,denali-fullio-sidechain-audit
        ''}
        fdtput "$out/qcom/${dtb}" "$swr/speaker@0,0" qcom,denali-fullio-reference-codec
        fdtput "$out/qcom/${dtb}" "$swr/speaker@0,1" qcom,denali-fullio-reference-codec
        fdtget "$out/qcom/${dtb}" /sound microsoft,denali-fullio-reference-render
        fdtget "$out/qcom/${dtb}" "$swr/speaker@0,0" qcom,denali-fullio-reference-codec
        fdtget "$out/qcom/${dtb}" "$swr/speaker@0,1" qcom,denali-fullio-reference-codec
        for property in microsoft,denali-fullio-capture-only microsoft,denali-fullio-post-pa-test \
                        microsoft,denali-fullio-dsp-start-audit microsoft,denali-fullio-ring-map-audit \
                        microsoft,denali-fullio-muted-test; do
          if fdtget "$out/qcom/${dtb}" /sound "$property" 2>/dev/null; then
            echo "reference render fixture cannot use $property" >&2
            exit 1
          fi
        done
        test "$(fdtget "$out/qcom/${dtb}" /sound model)" = "X1E80100-Microsoft-Surface-Pro-11-FullIO-v19c0"
      '';
  topology = pkgs.runCommand "denali-fullio-reference-topology" { } ''
    ${''
      install -Dm644 ${packages.fullio-reference-topology}/share/sp11-fullio/v19c.bin \
        "$out/lib/firmware/qcom/x1e80100/X1E80100-Microsoft-Surface-Pro-11-FullIO-v19c0-tplg.bin"
    ''}
  '';
  renderUcm = pkgs.surfacePackages.alsaUcm.overrideAttrs (old: {
    postInstall = (old.postInstall or "") + ''
      ucm="$out/share/alsa/ucm2/Qualcomm/x1e80100"
      rm "$ucm/MICROSOFT-Surface-Pro-11.conf"
      install -m644 ${./fullio-reference-ucm.conf} "$ucm/SP11-Reference-Render.conf"
      cat > "$ucm/MICROSOFT-Surface-Pro-11.conf" <<'EOF'
      Syntax 4
      SectionUseCase."HiFi" {
          File "/Qualcomm/x1e80100/SP11-Reference-Render.conf"
          Comment "Stereo speakers (protected FullIO) and MicArray"
      }
      EOF
    '';
  });
  # PipeWire's RT module gives up on RTKit when the daemon is not on the
  # system bus yet and never retries, leaving data-loop.0 on normal
  # scheduling; deadline misses then drive the FullIO graph close/reopen
  # path behind playback. Gate the daemon on the RTKit name instead.
  waitRtkit = pkgs.writeShellScript "denali-wait-for-rtkit" ''
    for _ in $(seq 1 100); do
      if ${pkgs.systemd}/bin/busctl --system status org.freedesktop.RealtimeKit1 >/dev/null 2>&1; then
        exit 0
      fi
      ${pkgs.coreutils}/bin/sleep 0.1
    done
    echo "RealtimeKit1 not on the system bus; starting without realtime scheduling" >&2
    exit 0
  '';
  # Seeing RTKit on the bus does not prove that PipeWire's data thread
  # received realtime scheduling. Repair a missed acquisition once, for
  # the current PipeWire service, through RTKit's existing policy/watchdog.
  verifyRtkit = pkgs.writeShellApplication {
    name = "denali-pipewire-rtkit";
    runtimeInputs = with pkgs; [ systemd procps gawk coreutils ];
    text = builtins.readFile ../../scripts/denali-pipewire-rtkit.sh;
  };
  audioTools = pkgs.runCommand "fullio-audio-session-tools" { } ''
    install -Dm755 ${../../scripts/fullio-graph-holder.sh} "$out/bin/fullio-graph-holder"
    install -Dm755 ${../../scripts/fullio-endpoint-keeper.sh} "$out/bin/fullio-endpoint-keeper"
    install -Dm755 ${../../scripts/fullio-reference-volume-once.py} "$out/bin/fullio-reference-volume-once"
  '';
in
{
  options.surface.devices.denali.power.fullioDeepSuspendUser = lib.mkOption {
    type = lib.types.nullOr (lib.types.strMatching "[a-z_][a-z0-9_-]*");
    default = null;
    description = ''
      Denali FullIO deep suspend coordination. Pause and restore this desktop user's
      silent FullIO holder outside systemd-sleep's frozen user session interval.
      Requires no other active audio stream when the holder is running.
    '';
  };
  options.surface.devices.denali.power.fullioDeepWaitForWsaIdle = lib.mkEnableOption ''
    experimental Denali deep admission check for natural WSA runtime autosuspend after PCM closure
  '';
  config = {
    assertions = [
      {
        assertion = !config.surface.devices.denali.power.fullioDeepWaitForWsaIdle || suspendUser != null;
        message = "The WSA runtime-idle comparison requires Denali FullIO deep suspend coordination.";
      }
      {
        assertion =
          config.surface.devices.denali.enable && pkgs.stdenv.hostPlatform.system == "aarch64-linux";
        message = "The FullIO reference render fixture requires an enabled ARM64 Denali configuration.";
      }
      {
        assertion = suspendUser == null || (config.users.users.${suspendUser}.isNormalUser or false);
        message = "FullIO deep suspend coordination requires an explicit normal desktop user.";
      }
    ];
    boot.kernelPackages = lib.mkForce (pkgs.linuxPackagesFor kernel);
    hardware.deviceTree = {
      name = lib.mkForce "qcom/${dtb}";
      filter = lib.mkForce dtb;
      dtbSource = renderDtbs;
    };
    hardware.firmware = [ (lib.hiPrio topology) ];
    systemd.services.systemd-suspend = lib.mkIf (suspendUser != null) {
      overrideStrategy = "asDropin";
      path = with pkgs; [
        coreutils
        systemd
        util-linux
      ];
      serviceConfig =
        let
          helper = "${pkgs.python3}/bin/python3 ${../../scripts/denali-fullio-suspend.py}";
          args = "${suspendUser} ${pkgs.pipewire}/bin/pw-dump";
        in
        {
          RuntimeDirectory = "denali-fullio-suspend";
          RuntimeDirectoryMode = "0700";
          ExecStartPre = "${helper} prepare ${args}${lib.optionalString config.surface.devices.denali.power.fullioDeepWaitForWsaIdle " --wait-wsa-idle"}";
          ExecStopPost = "${helper} restore ${args}";
        };
    };
    # Keep the graph across playback gaps and re-arm the reviewed endpoint
    # transaction after graph reopen. Do not open the MicArray at login.
    systemd.user.services =
      let
        # The scripts shell out to core tools; user units start with a bare PATH.
        sessionPath = with pkgs; [
          bash
          coreutils
          gawk
          gnugrep
          python3
        ];
      in
      {
        pipewire.serviceConfig = {
          ExecStartPre = [ "${waitRtkit}" ];
          # A failed RTKit acquisition should be logged, not disable audio.
          ExecStartPost = [ "-${lib.getExe verifyRtkit} $MAINPID" ];
        };
        fullio-graph-holder = {
          description = "Hold the FullIO render graph alive with a silent stream";
          wantedBy = [ "default.target" ];
          path = sessionPath;
          serviceConfig = {
            ExecStart = "${audioTools}/bin/fullio-graph-holder ${pkgs.pipewire}/bin/pw-cat";
            RuntimeDirectory = "denali-fullio-holder";
            RuntimeDirectoryMode = "0700";
            Restart = "on-failure";
            RestartSec = "2";
          };
        };
        fullio-endpoint-keeper = {
          description = "Re-apply the pinned FullIO endpoint transaction per graph";
          wantedBy = [ "default.target" ];
          path = sessionPath;
          serviceConfig = {
            ExecStart = "${audioTools}/bin/fullio-endpoint-keeper ${pkgs.alsa-utils}/bin/amixer ${packages.fullio-reference-volume} 0";
            # No automatic replay after an interrupted or unacknowledged DSP write.
            Restart = "no";
          };
        };
        # Preserve desktop volume preferences without writing into Gen20's
        # WirePlumber state.
        wireplumber.environment = {
          ALSA_CONFIG_UCM2 = lib.mkOverride 40 "${renderUcm}/share/alsa/ucm2";
          XDG_STATE_HOME = lib.mkOverride 40 "%h/.local/state/denali-fullio";
        };
      };
    services.pipewire.wireplumber.extraConfig."51-surface-speaker" = lib.mkOverride 40 {
      "monitor.alsa.rules" = [
        {
          matches = [
            { "device.name" = "alsa_card.platform-sound"; }
          ];
          actions.update-props = {
            "api.alsa.use-ucm" = true;
            "device.profile" = "HiFi";
            # The independent FullIO PCM is RW-interleaved only.
            "api.alsa.no-mmap" = true;
          };
        }
      ];
    };
  };
}
