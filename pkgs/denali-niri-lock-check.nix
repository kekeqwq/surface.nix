# Compare two headless test binaries. No installed compositor, desktop
# connection, screen capture, DRM device or physical presentation claim.
{
  lib,
  mesa,
  niri,
}:
assert niri.version == "26.04";
assert niri.src.outputHash == "sha256-ehSMsSpE+0k8r+2Vseu8kangsYxToZv3vinynsDp9zs=";
niri.overrideAttrs (old: {
  name = "denali-niri-lock-scene-${niri.version}";
  inherit (niri) cargoDeps;
  postPatch = old.postPatch + ''
    cp ${../tests/denali-niri-lock.rs} src/tests/denali_lock.rs
    echo 'pub(crate) mod denali_lock;' >> src/tests/mod.rs
    substituteInPlace src/backend/headless.rs \
      --replace-fail 'let connector = format!("headless-{n}");' \
        'let connector = match n { 1 => "DP-2".to_owned(), 2 => "eDP-1".to_owned(), _ => unreachable!() };' \
      --replace-fail 'let states = RenderElementStates::default();' \
        'crate::tests::denali_lock::record(niri, output, self.renderer.as_mut().unwrap());
        let states = RenderElementStates::default();'
  '';
  buildPhase = ''
    runHook preBuild
    set -o pipefail
    unset DISPLAY WAYLAND_DISPLAY WAYLAND_SOCKET NIRI_SOCKET DBUS_SESSION_BUS_ADDRESS
    export XDG_RUNTIME_DIR="$TMPDIR/runtime" XDG_CACHE_HOME="$TMPDIR/cache"
    mkdir -m 700 "$XDG_RUNTIME_DIR" "$XDG_CACHE_HOME"
    export __EGL_VENDOR_LIBRARY_FILENAMES=${mesa}/share/glvnd/egl_vendor.d/50_mesa.json
    export LIBGL_DRIVERS_PATH=${mesa}/lib/dri
    export LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe LP_NUM_THREADS=1
    export CARGO_PROFILE_TEST_DEBUG=0 CARGO_INCREMENTAL=0
    args=(test --offline --locked --lib -p niri --jobs "$NIX_BUILD_CORES"
          --no-default-features --features ${lib.concatStringsSep "," old.buildFeatures})
    printf '%s\n' replug_during_confirmed_lock transparent_locker_keeps_warning \
      replug_deadline_and_late_paint replug_locker_disconnect retained_panel_and_scope \
      relock_after_unlock lock_deadline_expires_to_fallback > names
    failed=0
    for variant in upstream bounded; do
      echo "Checking $variant"
      if [[ $variant == bounded ]]; then
        patch --batch --fuzz=0 -p1 < ${./patches/denali-niri-lock-replug-check.patch}
      fi
      export DENALI_LOCK_CASE=$variant
      cargo "''${args[@]}" --no-run
      while read -r testName; do
        name="tests::denali_lock::$testName"
        # Fontconfig can write to stderr between libtest's name and verdict.
        if ! timeout 30 cargo "''${args[@]}" -- --exact "$name" --test-threads=1 --color never \
             > test.log 2> test.err || ! grep -Fx "test $name ... ok" test.log; then
          tail -n 80 test.err test.log >&2
          failed=1
          continue
        fi
        grep -Fx "test $name ... ok" test.log >> "$variant.result"
      done < names
    done
    test "$failed" = 0
    runHook postBuild
  '';
  # Save statuses only. The two runs intentionally require different first
  # pixels; a stale binary or an unapplied patch cannot satisfy both.
  doCheck = false;
  doInstallCheck = false;
  installPhase = ''
    mkdir -p "$out/bounded" "$doc"
    cp names "$out/tests"
    cp upstream.result "$out/result"
    cp bounded.result "$out/bounded/result"
  '';
  postInstall = "";
  dontFixup = true;
})
