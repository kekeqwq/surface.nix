{ iptsd }:
# The NixOS iptsd module and its generic udev rules are intentionally not used.
assert iptsd.version == "3.1.1";
assert iptsd.src.outputHash == "sha256-NoqHESTMXyIC9K2ZLzau8ZTdGxPW6Jsh0Y/9bQzcqtI=";
iptsd.overrideAttrs (old: {
  pname = "denali-pen-iptsd";
  patches = (old.patches or [ ]) ++ [ ./patches/denali-iptsd-pen-only.patch ];
  mesonFlags = (old.mesonFlags or [ ]) ++ [
    "-Dforce_access_checks=true"
    "-Ddebug_tools=[]"
  ];
  postPatch = (old.postPatch or "") + ''
    cp ${../tests/denali-pen-iptsd.cpp} src/denali-pen-iptsd.cpp
    cat >> src/meson.build <<'MESON'

    executable(
      'denali-pen-test', 'denali-pen-iptsd.cpp',
      dependencies: default_deps,
      include_directories: includes,
      build_by_default: false,
      install: false,
    )
    MESON
  '';
  # After the main build, avoid a second heavy C++ compile in parallel.
  postBuild = (old.postBuild or "") + ''
    ninja -j1 src/denali-pen-test
    IPTSD_CONFIG_FILE=${../modules/denali/pen.conf} ./src/denali-pen-test
  '';
  patchFlags = [
    "-p1"
    "--batch"
    "--forward"
    "--fuzz=0"
  ];
})
