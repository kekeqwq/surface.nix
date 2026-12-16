# Scene-construction diagnostic only. Do not install a compositor, open a
# desktop connection, or interpret the fake backend as physical scanout.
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
      --replace-fail 'let states = RenderElementStates::default();' \
        'crate::tests::denali_lock::record(niri, output, self.renderer.as_mut().unwrap());
        let states = RenderElementStates::default();'
  '';
  buildPhase = ''
    runHook preBuild
    set -o pipefail
    unset DISPLAY WAYLAND_DISPLAY WAYLAND_SOCKET NIRI_SOCKET DBUS_SESSION_BUS_ADDRESS
    export XDG_RUNTIME_DIR="$TMPDIR/runtime"
    mkdir -m 700 "$XDG_RUNTIME_DIR"
    export __EGL_VENDOR_LIBRARY_FILENAMES=${mesa}/share/glvnd/egl_vendor.d/50_mesa.json
    export LIBGL_DRIVERS_PATH=${mesa}/lib/dri
    export LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe LP_NUM_THREADS=1
    export CARGO_PROFILE_TEST_DEBUG=0 CARGO_INCREMENTAL=0
    testNames="replug_during_confirmed_lock relock_after_unlock lock_deadline_expires_to_fallback"
    printf '%s\n' $testNames > names
    args=(test --offline --locked --lib -p niri --jobs "$NIX_BUILD_CORES"
          --no-default-features --features ${lib.concatStringsSep "," old.buildFeatures})
    cargo "''${args[@]}" --no-run
    # Accumulate every test's output; tee would overwrite the previous one.
    : > result
    while read -r testName; do
      name="tests::denali_lock::$testName"
      timeout 30 cargo "''${args[@]}" -- --exact "$name" --test-threads=1 >> result
      grep -Fx "test $name ... ok" result
    done < names
    runHook postBuild
  '';
  # Only save the test statuses. No runtime output from the test build.
  doCheck = false;
  doInstallCheck = false;
  installPhase = ''
    mkdir -p "$out" "$doc"
    # names is a build artefact, so recreate the list here.
    printf '%s\n' replug_during_confirmed_lock relock_after_unlock \
      lock_deadline_expires_to_fallback > "$out/tests"
    while read -r testName; do
      name="tests::denali_lock::$testName"
      grep -Fx "test $name ... ok" result >> "$out/result"
    done < "$out/tests"
  '';
  postInstall = "";
  dontFixup = true;
})
