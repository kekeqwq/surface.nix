# Check-only. Do not splice any of these patches or objects into a boot kernel.
{
  fetchurl,
  gnupatch,
  kernel,
  lib,
  python3,
  runCommandCC,
}:
let
  usbPatch =
    rev: hash:
    fetchurl {
      name = "${rev}.patch";
      url = "https://git.kernel.org/pub/scm/linux/kernel/git/gregkh/usb.git/patch/?id=${rev}";
      inherit hash;
    };
  timing = [
    (usbPatch "1f9d65e06cab8736476b144401bf67db85e920c8" "sha256-sgihww4m4KfFj2ksW2yeZqWpOCd4iAG1eF0jGqb7m6A=")
    (usbPatch "640d4a56958f9ff49ec2b1bba4f7f88dd1eedef8" "sha256-vHcTRoNVQFFURf6VbwfOzWlJKd7SoSXoFoN/NWKPYI4=")
  ];
  # Reviewed on linux-usb, not yet in the usb-next snapshot above.
  proposals = [
    ./patches/denali-ps883x-keep-firmware-link.patch
    ./patches/denali-ps883x-balanced-disable.patch
  ];
  idle = [ ./patches/denali-ps883x-idle-xo-check.patch ];
  controlHash = "9024742b3adfd96dfeab8318af89b882ccd3b93695dbb4d3fa66c5b1d18e2edd";
  idleHash = "ca0869858dad0dee2110ab5b84c65c121c82912451ce37fb00db99202323db70";
  base = "drivers/usb/typec/mux/ps883x";
  flags = [
    "-p1"
    "--batch"
    "--forward"
    "--fuzz=0"
  ];
  verify = hash: ''
    echo '${hash}  ${base}.c' | sha256sum --check
  '';
  apply = lib.concatMapStrings (patch: ''
    patch ${lib.escapeShellArgs flags} < ${patch}
  '');
  object =
    gate:
    kernel.overrideAttrs (old: {
      pname = "denali-ps883x-${if gate then "idle-xo" else "control"}-compile-object";
      patches = old.patches ++ timing ++ proposals ++ lib.optionals gate idle;
      patchFlags = flags;
      postPatch = (old.postPatch or "") + verify (if gate then idleHash else controlHash);
      buildFlags = [ "${base}.o" ];
      installPhase = ''
        mkdir -p "$out" "$dev" "$modules"
        cp "$buildRoot/${base}.o" "$out/"
      '';
      postInstall = "";
      dontFixup = true;
    });
in
{
  control = object false;
  idleXo = object true;
  replay =
    runCommandCC "denali-ps883x-lifecycle"
      {
        nativeBuildInputs = [
          gnupatch
          python3
        ];
      }
      ''
        for setting in TYPEC_MUX_PS883X=m QCOM_CLK_RPMH=y QCOM_RPMH=y QCOM_PMIC_GLINK=m; do
          grep -Fxq "CONFIG_$setting" ${./config-denali-mainline.aarch64}
        done
        cp ${../tests/denali-ps883x.py} denali-ps883x.py
        cp ${../tests/denali-ps883x-lifecycle.c} denali-ps883x-lifecycle.c
        cp ${../tests/denali-ps883x-rpmh.c} denali-ps883x-rpmh.c
        python3 -IB denali-ps883x.py ${kernel.src} rpmh > "$out"
        mkdir -p drivers/usb/typec/mux
        cp ${kernel.src}/${base}.c ${base}.c
        chmod u+w ${base}.c
        ${verify "e73d203dc2ebba71547668c41719b7b10901f09b550327831e51018adca234e0"}
        python3 -IB denali-ps883x.py . rc4 >> "$out"
        ${apply timing}
        ${verify "a0863a20c11a70b97c752c2f897bbf7e1bb8e9b57cf58dc602c7255cc65600ea"}
        python3 -IB denali-ps883x.py . usb-next >> "$out"
        ${apply proposals}
        ${verify controlHash}
        python3 -IB denali-ps883x.py . cleanup >> "$out"
        ${apply idle}
        ${verify idleHash}
        python3 -IB denali-ps883x.py . idle-xo >> "$out"
      '';
}
