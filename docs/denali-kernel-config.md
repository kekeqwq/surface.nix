# Denali OLED kernel configuration audit

## Reproduce the rc4 daily configuration (2026-12-16)

The source pin is Linux `b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f`,
with the daily patch stack and the compiler from the locked
`daily-kernel-nixpkgs` input. Use the repository, not a config copied from
another machine. Run on AArch64 Linux, on external power:

```sh
nix build --no-link -L --max-jobs 1 --cores 2 .#checks.aarch64-linux.denali-mainline-patch-stack
nix build --no-link -L --max-jobs 1 --cores 2 --print-out-paths .#checks.aarch64-linux.denali-mainline-kconfig
```

The second check runs the normal patched kernel's manual configuration
phase, then `listnewconfig` on the **input**. Removing `AF_UNIX_OOB`
must make the outstanding question visible. Finally it checks the complete
resolved config, not just individual drivers. Its output is a text file,
not a kernel. No MSI, previous installation, private receipt or device
access is required. Expected SHA-256:

- [Input](../pkgs/config-denali-mainline.aarch64): `0fbe8fb9f50fa9b97d30fe15cebaf92892491c387ae0630e7c9ef101da07352d`.
- Resolved rc4 config: `65f5e1fc40801e1023e21130e8679c96dd8fbbefd54a587ec900d6009297ff2e`
  (also verified against Gen 52's embedded and kernel development configs).

The first native PS883x control object built, but Kconfig prompted 17 times
and reported EOF on noninteractive stdin. The old seed
`8353b827fcc8a31b7e463bef2e80a056dc0cf05167821297311b26d02be013ac`
had the wrong ASIX symbol for rc4. The seed now records the actual
`USB_NET_AX88179_178A=m`, `AF_UNIX_OOB=y`, `RAID6_PQ_BENCHMARK=y`
and 14 disabled choices. These were already the resolved settings, not
new features or fixes for power draw. The inactive cutoff seed stays
identical except for its own module option. A changed derivation still
requires a coherent rebuild, not reuse of old external modules. For any
intentional config/toolchain change, review the resolved diff before
updating the digest.

## Gen 55 deployment: the ADC gen3 module, and a retention fix (2026-12-17)

Gen 55 was built and switched on 2026-12-17. It carries exactly one
deployed-behaviour change — `CONFIG_QCOM_SPMI_ADC5_GEN3=m` — plus a boot
retention fix that had to land first.

### The retention hazard this deployment exposed

Three generations existed (`configurationLimit = 3`) and **Gen 52, the
oldest, was running at the time**. Deploying Gen 55 under the old limit
would have pruned the UKI of the running system mid-switch, leaving the
machine booting from a generation whose payload had just been deleted.

So `flakes` `ac4eafd` raised the limit to 4, which keeps the booted
generation plus three rollback entries. The ESP arithmetic was checked
first: each generation UKI is about 55 MiB (Gen 52 56.2, Gen 53 and 54
54.7), the ESP also holds 134 MiB of `Image`/`initrd` files that **no boot
entry references**, and 309 MiB of 888 MiB was in use. Four UKIs project to
about 361 MiB used and 527 MiB free.

`configurationLimit` is baked into `systemd-boot-builder.py` at **build**
time, so the new generation's own builder prunes to four and Gen 52 survives
in a single switch — no two-step dance was needed.

### Result

```
before: booted Gen 52, current Gen 54, 3 entries, ESP 579M free
after : booted Gen 52, current Gen 55, 4 entries, ESP 458M free
entries: 55 (default), 54, 53, 52 (selected)
```

- **Gen 52's UKI survived** (`generation-d32612a5…efi`, 56.2 MiB, still
  present), which is the whole point of the change.
- ESP went from 579 MiB to 458 MiB free — 121 MiB, close to the 56 MiB
  predicted for one UKI plus systemd-boot's staging copy.
- 0 failed units, `mem_sleep` still `s2idle [deep]`, suspend 2/0, touch
  `mshw0485-touch`, eDP connected, WLAN connected, ZFS root/home/nix
  mounted (the parent dataset has mountpoint `none`), ALSA card 0 with MultiMedia1 playback and MultiMedia3 capture.

### Gen 55 boot verification

Before the reboot the system was running Gen 52. Only Gen 55 of the four profiles has
`qcom-spmi-adc5-gen3.ko.zst`. Check the exact running release **under
`/run/booted-system/kernel-modules/lib/modules`**, not `/lib/modules`
(absent here), the switched closure or just `uname -r`.

On Dec 17 at 20:21 UTC+8 the owner authorized a normal reboot. The boot
ID changed. The read-only checks below ran from the host's locked
`surface.nix` input `0566215fcce8c0f24809923959514aa17e1188fe` (diagnostics,
not a new deployment). The checker returned 0 without notes.

| Check | Before | After |
| --- | --- | --- |
| Booted / current / system profile | 52 / 55 / 55 | 55 / 55 / 55; bootloader selected and default 55 |
| `adc@9000` binding and IIO labels | unbound | `qcom-spmi-adc5-gen3`; 16 temperature and 1 voltage labels, all 8 target die labels matched |
| `temp-alarm@a00` consumers | 8 deferred, 0 bound | 8 bound to `spmi-temp-alarm`, no deferred devices |
| Unique PMIC zones with readings | 0/8 of 51 total zones | 8/8 of 59 total zones; first readings 36.535–43.207 °C |

LUKS2 mapping active, ZFS pool healthy and root, home and Nix mounted.
The OLED and DP-2 were connected and enabled; G6 Touch was ready, WLAN
up, Bluetooth controller present. Both FullIO services were running.
System and user failed units: zero. These are boot checks, not a physical
input, audio or suspend test. The known APM probe timeout for opcode
`1001021` still appeared once. No new sleep cycle (`deep`, 0/0).

Read-only inspection of the **installed** Gen 52 and 55 entries found each
UKI's `.system` sidecar matched its profile. Both ARM64 PE `.dtb` sections
were byte-identical to their respective `dtbs/qcom/x1e80100-microsoft-denali-oled.dtb`,
SHA-256 `587d1a856358e562c262141da016bcf0cf2d0bb1c01c1eee363b83065e08c379`.
Trace the phandles, not just node names:

- `pm8550-thermal`, `pm8550ve-{2,8,9}-thermal` and `pmc8380-{3,4,5,6}-thermal`
  reference the eight enabled alarms. Each alarm's named `thermal` channel
  points to the same Gen3 ADC with specifier `(SID << 8) | 3`.
- `pm8010-thermal` points to `pmic@c/temp-alarm@2400` (both phandles
  `0x1c8` in these images). Its parent is **disabled**; it has no
  `io-channels`. It is not the ninth ADC consumer.
- Of 59 DT zones, 50 are registered plus non-DT `qcom-battmgr-bat` = 51.
  If the other providers stay unchanged, expect **59** registered after
  adding eight, not 60. Count and hwmon names are context, not acceptance.

From the hardware repository:

```sh
nix build --no-link --max-jobs 1 --cores 2 .#checks.aarch64-linux.denali-gen55-check
sudo -n python3 -IB scripts/denali-gen55-check.py
```

The [checker](../scripts/denali-gen55-check.py) also supports `--json` and
`--check FILE`. It reads only the relevant PMIC thermal inputs, not raw
ADC registers. A valid reading is not proof of calibration or trip handling.
At `17bd775`, [19 synthetic cases](../tests/denali-gen55-check.py) passed
on AArch64; the pre-reboot Gen 52 negative control correctly returned 1.
All four entries (52–55) remained after reboot with 457 MiB free. The next
generation would evict 52; review fallback retention and independent
ARM64 recovery before another deployment.

## Gen 54 deployment (2026-12-16)

The formal host at `flakes` `8aedf280c84cfeb1af0bad1232689a72e3083ef4`
locks `surface.nix` `5b06739c11c57408cb43ade98070aedca17ee3ac`.
On the non-5G OLED, the [patch stack](denali-platform-qualification.md#补丁栈复现2026-12-16)
and explicit Kconfig answers are in the daily build. No kernel version,
OpenZFS pin, storage, authentication or wake policy change. No experimental
pen, Iris, PS883x, extra GMU or VBUS changes. Use the regular host repository
and its private [MSI staging](local-live-build.md), not old kernel objects:

```sh
cd ~/Repos/flakes
nix build --no-link --print-out-paths -L --max-jobs 1 --cores 2 \
  .#nixosConfigurations.surface.config.system.build.toplevel \
  .#checks.aarch64-linux.surface-boundaries
# Only after checking ESP headroom, booted generation retention and fallback:
sudo -n nixos-rebuild switch --flake .#surface
```

The native build and host checks passed. The kernel build had no outstanding
Kconfig prompts or fuzzy hunks. The config, auto.conf, Module.symvers, release,
System.map, final DTB and kernel parameters matched Gen 52/53. The raw Image
did **not** have the same SHA-256. Only two ranges differed: the 20-byte GNU
build ID (validate the note at `__start_notes`) and the 477-byte generated
X.509 certificate (`__module_cert_start` to `__module_cert_end`). Compute
offsets from `_text` in each System.map. With just those ranges zeroed in
memory both hash to `fc89c9bd431381c56dd7dc70b7ea40fc4ebbcacbfb3ce48a56b0079f8bf64055`.
This is a diagnostic comparison, not an integrity check for boot. Gen 54:

| Payload | SHA-256 |
| --- | --- |
| Image | `772616fafa0b127ea9120f83d33dc8a6e566c801241de60158658e04bc8931b6` |
| surface-boot/linux (zboot; expands to Image and zero padding) | `2a886cbefaffa65ead517fd2ef5226bf5c34558a58509fcd64dd2bf305c11b9b` |
| surface-boot/dtb | `587d1a856358e562c262141da016bcf0cf2d0bb1c01c1eee363b83065e08c379` |
| surface-boot/initrd (public portion) | `79d3a81dbff78535f2ddffc11cf11e84a7a930a8d4cba44dc7613a95ccb2f982` |

Following symlinks in both module trees gave 1,763 matching paths. All
1,760 in-tree compressed modules and native touch were byte-identical.
SPL and ZFS differ in appended signatures, build IDs and kernel development
store-path strings in .rodata, not code. Offline OpenSSL CMS verification
against the corresponding .ko.cer succeeded for all three external modules.
This does **not** establish kernel trust. The running Gen 52 modules show
taint E. The zboot builds do not inject the aggregate modules.cer, signing
is not enforced and Secure Boot is disabled. OpenZFS still warns that Linux
7.4 is experimental. Do not use this comparison to relax any of those checks.

At 23:58 UTC+8 the switch exited 0. The normal installer verified the new
private UKI; separate readback matched the kernel, DTB, initrd prefix, uname
and generation init for all three entries. Gen 54 default, Gen 53 and
booted Gen 52 UKIs unchanged, 579 MiB free. ZFS online, root/nix/home still
mounted, no failed system/user units. The attached USB's ISO EFI executable
was x86-64; do not assume that it is the archived Surface rescue image.
**Not rebooted or sleep-qualified.** The next new generation would evict
the last booted entry at limit three. Keep it until [attended acceptance](../TODO.md).

## APR/GPR probe timeout and upstream fixes (2026-12-17)

Every one of the last eight boots logs the same probe-time message ~5.0–5.5 s
after `Adding APR/GPR dev: gprsvc:service:2:1`:

```
qcom-apm gprsvc:service:2:1: CMD timeout for [1001021] opcode
```

`1001021` is `0x01001021` (APM `GET_SPF_STATE`) and `gprsvc:service:2:1` is
`qcom-apm`; `gprsvc:service:2:2` is `qcom-prm`. The message is present on both
`7.4.0-rc4-Surface` and an earlier release boot, and no other APR/GPR error
class matched. On the live system only `aprbus` exists (`/sys/bus/aprbus`);
there is no `/sys/bus/apr`. This is a probe-time state query, separate from
the runtime FullIO endpoint `EAGAIN` and from standby drain.

Upstream carries four related fixes in `linux-next` (`next-20261216`); they
are **not** in stable `v7.3.9`, and `apr.c`/`q6prm.c` in the daily stack are
still stock `7.4.0-rc4` (no local patch rewrites them). Only `q6apm.c` is
touched by the daily patch list. The four fixes are:

| Commit | Subject |
| --- | --- |
| `a5d51dee5f570362f262301dcdab66ebb6aaf634` | soc: qcom: apr: Fix theoretical use-after-free of GPR port on removal |
| `822f34b6506fa91bf943721487d75dc55693cfb7` | ASoC: qcom: q6apm/q6prm: publish driver data with release semantics |
| `c12be8fcd6ca53fa923d514a3c88aa69e66be540` | soc: qcom: apr: Install GPR callback before client probe |
| `d585740aaf1049fdd2ff033a5f259e41abb2947b` | soc: qcom: apr: Flush RX workqueue on device removal |

Applied in that order on the real pinned FullIO stack (the kernel's own
64-patch list replayed with GNU patch 2.8.1 `--batch --forward --fuzz=0`),
they produce the reviewed post-image digests byte-for-byte:

| File | Daily (FullIO stack) | Daily + 4 fixes |
| --- | --- | --- |
| `drivers/soc/qcom/apr.c` | `80e235996a68a1fde81ad25a515ffcd596b1a31cc8b7ce6cd29df9259aec16fe` | `21d25f52886bba799004b880e822fcc553bfecbd6e5a9bc6e0cdc925802c4d69` |
| `sound/soc/qcom/qdsp6/q6apm.c` | `d4ea6e343d575ec260767597ffd39a7215fa130905a82bd7b095f5ac48883d11` | `9035b5bd244a139ecb75d185531f56a4f271a732d2f4b0aa4ffc0174f49ab4f6` |
| `sound/soc/qcom/qdsp6/q6prm.c` | `77e2b8204bf937bcf022d7fb2447bd21c26d8f218dc64921adcd999466779c19` | `c97cebfda594a3da3de8b877c31ed07b53ca12e8a5fa1843930525cb4d4cae90` |

`822f34b6` lands at offset 1,805 lines in the daily `q6apm.c` (the FullIO
backport grows it), which is why a clean apply on stock rc4 is not evidence
it applies here. The other three land at −1/−2/−2 and −2 in `apr.c`.
`q6apm-dai.c`, `q6apm.h`, `q6apm-lpass-dais.c`, `q6dsp-lpass-ports.c`,
`audioreach.c`, `audioreach.h` and `topology.c` are unchanged by the four
fixes. The composed `gpr_free_port()` calls `flush_workqueue(gpr->rxwq)`
after removing the port; this is exactly the path FullIO's
`q6apm_graph_close()` → `gpr_free_port()` takes.

The native check `.#checks.aarch64-linux.denali-apr-composition`
(`pkgs/denali-apr-check.nix`) fetches the four patches from linux-next with
pinned SRI hashes, replays the daily patch list on the pinned kernel source
with the checked-in GNU patch binary, asserts the reviewed daily digests and
that `apr.c`/`q6prm.c` stay stock rc4, applies the four fixes and asserts the
candidate digests plus no unrelated file change, then compiles and runs a
userspace C replay of the extracted probe/dispatch/close paths.

The C replay distinguishes the two behaviors on the same extracted source:
with the daily stack, one synchronous SPF reply during probe is dropped
because the callback is installed only after `adrv->probe()`, so the wait
times out (`matched=0 timeout=1`); with the four fixes the callback is
installed before probe and the same reply is received, so the wait matches
(`matched=1 timeout=0`). The replay also covers deferred/failed probe,
in-flight RX removal (the `flush_workqueue` must join the already-dispatched
callback before devres cleanup), 100 graph closes, a stale FullIO OOB token
never satisfying the SPF wait, transport `-EAGAIN` staying distinct from a
reply timeout, and the legacy APR callback path. It refuses to drain the RX
workqueue from a PCM trigger.

This is a **check only**. None of the four fixes are in the daily, recovery
or Live kernels; nothing here reaches a boot image. No candidate has been
selected, natively compiled into a kernel or runtime-validated. The runtime
`EAGAIN` and standby drain are separate problems and are not addressed by
these fixes.

### Later upstream q6apm fixes are already in the daily stack (2026-12-17)

A follow-up sweep of `broonie/sound` `for-7.5` found four more `q6apm` fixes
from October 2026, all of which reach `next-20261216`:

| Commit | Subject |
| --- | --- |
| `6977822f9daca68daf4524e3ffbe8442d8595b50` | ASoC: qcom: q6apm: Fix unmap regions response handling |
| `43c69604271d8b54c494fde70bd4a9eaab7a974d` | ASoC: qcom: q6apm: Clear the right handle on pos buffer unmap |
| `a51c5dd7f7fc7cdf4ae28fec4a013d8418d1cb53` | ASoC: qcom: q6apm: Unmap DSP buffers before removing the topology |
| `ef7062864c0511bba52775d0eb3aa72d886b5f3a` | ASoC: qcom: q6apm: Guard callbacks until probe data is ready |

**No action needed: the daily stack already carries all four**, and in the
first three cases an equivalent or stronger form:

- Unmap response: `apm_callback()` already reads `result->opcode` and
  `result->status` for `APM_CMD_SHARED_MEM_UNMAP_REGIONS` rather than
  `hdr->opcode`, and already clears the handle only when `!result->status`.
- Position-buffer handle: `__q6apm_unmap_memory_fixed_region()` already
  takes `bool is_pos_buf`, sets `pos_mask`, and passes
  `graph_id | pos_mask` as the token; the callback already masks the token
  into `graph_id` plus `is_pos_buf` and clears `pos_buf_mem_map_handle`
  separately from `mem_map_handle`. This matters here because the FullIO
  transport is a push/pull graph with two mapped regions per graph.
- Teardown order: `q6apm_audio_remove()` already unmaps both regions for
  every `graph_info_idr` entry **before** `snd_soc_tplg_component_remove()`,
  with `remove_order = SND_SOC_COMP_ORDER_LAST`. The local comment records
  the same reason the upstream commit gives: the card core frees PCMs after
  removing components, so `pcm_free()` would run too late.
- Callback guard: `ef706286` is the weaker half of the problem. It only adds
  an early `if (!apm) return 0;`, which turns a NULL dereference into a
  **silently dropped reply**. `next` keeps that guard **and** `822f34b6`'s
  release/acquire pair. The daily stack already has the stronger local form
  `if (!apm || q6apm_fullio_oob_reply(apm, data)) return 0;` in
  `apm_callback()` and `if (!prm)` in `prm_callback()`, so adopting
  `ef706286` alone would be a regression, not a fix.

So the four-patch candidate above stands unchanged: `ef706286` is not added,
and the three unmap fixes need no backport. Only `a5d51dee`, `822f34b6`,
`c12be8fc` and `d585740a` remain as the distinct set, which is what
`denali-apr-composition` checks.

### The candidate compiles, and a control proves the patches reach the code

`denali-apr-composition` establishes that the four patches apply to the real
64-patch tree and reproduce the reviewed sources, but not that those sources
build. `denali-apr-compile-object` compiles the five affected objects with
the daily kernel's own config and patch list, on native AArch64:

```sh
nix build --impure --no-link -L --max-jobs 1 --cores 2 \
  .#checks.aarch64-linux.denali-apr-compile-object \
  .#checks.aarch64-linux.denali-apr-compile-object-control \
  .#checks.aarch64-linux.denali-apr-compile-object-diff
```

`postBuild` asserts the patch markers are in the tree that was compiled.
Only markers absent before the patch are checked for presence;
`flush_workqueue(apr->rxwq);` already appears once in the daily `apr.c`, so
its count is asserted as three instead. The FullIO marker
`q6apm_fullio_oob_reply` is checked too, so a candidate built against a
tree without the backport would fail.

`denali-apr-compile-object-control` is the same build with none of the four
patches. `denali-apr-compile-object-diff` requires the three rewritten files
to produce **different** objects and the two untouched files to stay
**byte-identical**. Result on 2026-12-17:

| Object | Patched SHA-256 (16) | Control SHA-256 (16) | Patched/control size (B) |
| --- | --- | --- | --- |
| `apr.o` | `82f6418dddca32c2` | `2b432cf091710615` | 25,656 / 25,336 |
| `q6apm.o` | `951e84b0345bc5de` | `d95b55cf08756f97` | 70,824 / 70,792 |
| `q6prm.o` | `1d73de6163310183` | `7acb9a2ed4d014e7` | 7,248 / 7,232 |
| `audioreach.o` | `c4407fab89c337a0` | `c4407fab89c337a0` | identical |
| `topology.o` | `8456a2c821ef048d` | `8456a2c821ef048d` | identical |

The growth matches the patches. `apr.c` gains three separate additions: the
`flush_workqueue(gpr->rxwq)` and its comment in `gpr_free_port()`
(`a5d51dee`), the callback install before `probe()` plus the NULL-and-flush
failure path (`c12be8fc`), and the removal flush (`d585740a`).
`q6apm.c`/`q6prm.c` gain the release/acquire pair (`822f34b6`). All five
objects are AArch64. The only
build warning is nixpkgs' existing `--replace` deprecation in
`scripts/gen-randstruct-seed.sh`, not a compiler diagnostic.

This is still a **check only**: the objects are relocatable and are never
installed into the daily, recovery or Live module trees, and no kernel with
these four fixes has been booted. Runtime qualification of the probe-time
timeout remains open, as do the runtime `EAGAIN` and standby drain, which
these fixes do not address.

## PMIC ADC and the eight deferred temp-alarms (2026-12-17)

15 of 178 platform devices lack a `driver` symlink on Gen 52. Nine belong to
the same PMIC problem: `c42d000.spmi:pmic@0:adc@9000`
has no driver and eight `temp-alarm@a00` nodes sit in
`/sys/kernel/debug/devices_deferred`.

Gen 52 only had the older `CONFIG_QCOM_SPMI_ADC5` driver, which does
not match `qcom,spmi-adc5-gen3` at
`soc@0/arbiter@c400000/spmi@c42d000/pmic@0/adc@9000`. The live device has
eight platform consumer links. In `qcom-spmi-temp-alarm.c`, `qpnp_tm_probe()`
propagates `-EPROBE_DEFER` from `devm_iio_channel_get(..., "thermal")`,
but other lookup errors can leave `chip->adc` NULL. The latter permits a
coarse non-ADC fallback in `qpnp_tm_get_temp()`. Leaving the deferred list
is not by itself evidence of successful binding or ADC conversion.

**What that does and does not cost, measured rather than assumed.** The
system is **not** blind to temperature. Gen 52 registers 51 thermal zones,
and the Surface Aggregator stack already binds `surface_temp` to a 12-channel
hwmon plus `surface_fan`:

```
/sys/class/hwmon/hwmon58  surface_thermal   temp1..temp12
/sys/class/hwmon/hwmon57  surface_fan       fan1_input
```

On this DTB, the 17 channels map via `adc5_gen3_chans_pmic` to **16
temperature channels and one voltage channel**, not 17 voltage/current
monitors. Nine are die temperatures (including PMK8550), five AMUX
thermistors and two GPIO thermistor inputs. `pm8550_vph_pwr` is a voltage,
not a current reading or a per-port USB-C VBUS sensor. Channel descriptions
do not prove that every external thermistor is fitted or calibrated.

SAM `temp1_input` and `temp12_input` read **−273100 m°C** repeatedly,
consistent with an unavailable value, whereas the rest read 24.3–29.1 °C.
Do not substitute those EC measurements for PMIC temperatures or infer
thermal safety from the number of registered zones.

The fix is one option, with all its dependencies already satisfied
(`SPMI=y`, `THERMAL=y`, `REGMAP_SPMI=y`, `AUXILIARY_BUS=y`,
`QCOM_VADC_COMMON=m`):

```
CONFIG_QCOM_SPMI_ADC5_GEN3=m
```

Enabling it makes two more options visible, which are answered explicitly
rather than left to a default. `CONFIG_QCOM_SPMI_MBG_TM=n` because there is
no matching `qcom,pm8775-mbg-tm`. `CONFIG_QCOM_SPMI_ADC_TM5_GEN3=n` because
the auxiliary driver requires channels marked `qcom,adc-tm`, not merely the
presence of the Gen3 IIO provider. None of the 17 carries that property.

The resolved `.config` moves from `65f5e1fc…` to
`2e448679a533e5f20486baccb37a91aa6ec41b67c4a2e5b9742a247350d2e8b5`, and
`denali-mainline-kconfig` passes with the `AF_UNIX_OOB` negative control.
`denali-pmic-adc-compile-object` builds the single object on AArch64
(28,552 B, `Machine: AArch64`) so a future drop of the option fails with the
driver's name instead of an opaque hash mismatch.

**Boot-tested on the non-5G OLED.** See the [Gen 55 checks](#gen-55-boot-verification).
The two later [defensive fixes](#two-queued-adc5-gen3-fixes-checked-on-rc4-2026-12-17)
are **not** part of that deployment.

### The other unbound devices, and why they stay that way

Platform and SAM bus census on Gen 52, 2026-12-17. This is not an
inventory of every bus (in particular, not rpmsg).

**Unbound platform devices (15):**

- `10c3000.rng` is unbound because `CONFIG_HW_RANDOM_QCOM` is not set. That is
  **not** a defect: the system already uses `smccc_trng`, and
  `rng_quality` reads **1024**, the same value `QCOM_TRNG_QUALITY` defines. The
  DTB node lists `qcom,x1e80100-trng` then `qcom,trng`, and `qcom-rng.c`
  matches only the latter, so a successful probe could add a second
  source. With SMCCC already registered, an equal quality does not displace
  it (`drivers/char/hw_random/core.c` uses `>`). These are driver estimates,
  not an entropy test. Do not bundle a TRNG change with the ADC.
- `c42d000.spmi:pmic@0:adc@9000` and its eight
  `c42d000.spmi:pmic@N:temp-alarm@a00` consumers: the Gen3 ADC change above.
- `10001000.ctcu` is a CoreSight TMC Control Unit, **not** a cluster timer.
  The DT fallback compatible `qcom,sa8775p-ctcu` matches
  `drivers/hwtracing/coresight/coresight-ctcu-core.c`; the daily configuration
  disables CoreSight. No tracing driver is needed for the ADC check.
- The remaining four are `efivars.0`, `rtc-efi.0`, `timer` and `dummy-sink`.

**Surface aggregator (1):** `ssam:01:03:01:00:01`, the platform-profile
TMP/SAM instance, covered by the section below.

**Other sampled bindings.** The two PS883x retimers (`i2c-1-0008`,
`i2c-3-0008`, both `parade,ps8830` under `soc@0/geniqup@bc0000/i2c@b8c000`
and `…b9c000/typec-mux@8`) bind `ps883x_retimer`. The only SPI device,
`spi0.0` (`spi:mshw0485`), binds `mshw0485-touch`, the native finger path.
The seven `i2c-N` entries are adapters, not seven missing client drivers. WLAN, NVMe, audio, GPU, touch, keyboard, the
battery/AC pair and all 51 thermal zones (none with an `unknown` type) are
present; enumeration is not functional acceptance. Check the eleven SAM
instances under `/sys/bus/surface_aggregator/devices`, not `/sys/bus/ssam`.
Ten are bound and only `01:03:01:00:01` is not.

Likewise, eight of 20 entries on the SPMI bus have no driver symlink, but
are not the eight deferred **platform** alarms. Two are controllers under
the bound PMIC arbiter. Six `*.auto` children have no OF node and reuse
their parent's USID (`spmi_subdevice_alloc_and_add()` in `drivers/spmi/spmi.c`).
The distribution matches the bound users of those helpers: two SDAMs and
PON under `0-00`, one eUSB2 repeater each under `1-07`, `1-0a` and `1-0b`.
Do not infer six missing PMIC drivers or six independent devices from these.

## Four queued qcom_battmgr fixes, checked on rc4 (2026-12-17)

`drivers/power/supply/qcom_battmgr.c` is **stock rc4** in the daily kernel:
no daily patch rewrites it (the `denali-battmgr-no-subscription` patch only
feeds the separate comparison module). Upstream carries five correctness
fixes there; four apply cleanly and one does not.

| Commit | Subject | rc4 apply |
| --- | --- | --- |
| `4f9bf356cbfb8aa6e73b1d05e182445723a4bb49` | Fix pmic_glink client use-after-free on unbind | clean |
| `82d5c85ec288d23ea382644348e9d263b93cdc5a` | Hold battmgr->lock in `qcom_battmgr_enable_worker()` | clean |
| `1deea85dbbee9604bb17297178832399c43530b8` | fix negative temperature values | clean |
| `ffce9bb777f28733e981928fb19f2d13be40b6b9` | return charge threshold write errors | clean |
| `cfbb37e60332cc8e47f13f0c63de4c0243874540` | complete ack on callback payload errors | **conflicts** |

All four apply with GNU patch 2.8.1 `--batch --forward --fuzz=0` and no
fuzz, in that order. `cfbb37e6` fails hunks 2–5 in both callbacks on rc4 (and still fails
when applied after the other four), so it needs the later refactor and is
left out rather than fuzzed in.

What each one changes, and why it matters here:

- **`4f9bf356` (UAF on unbind).** On teardown the `pmic_glink` client is
  released before the power supplies are unregistered, so a property access
  or a pending `enable_work` can still call `pmic_glink_send()` on a freed
  client. The fix registers a devres action right after the client is
  allocated that `disable_work_sync()`es the work and sets `client_gone`
  under `battmgr->lock`; `qcom_battmgr_request()` then returns `-ENODEV`.
  rc4 instead relies on `devm_work_autocancel`, which is cancelled by a
  devres action registered *before* the client. `Cc: stable`.
- **`82d5c85e` (worker lock).** `qcom_battmgr_enable_worker()` touches the
  client without `battmgr->lock`, racing the request path that the same
  commit series serialises. rc4 holds the lock in six places; the patched
  file holds it in eight. `Cc: stable`.
- **`1deea85d` (negative temperature).** Firmware reports hundredths of a
  degree as a signed value, but rc4 keeps `status.temperature` as `unsigned
  int` and divides it with `DIV_ROUND_CLOSEST(val, 10)`, so a sub-zero
  reading like −5.00 °C (`0xfffffe0c`) becomes **429496680** instead of
  **−50**. The fix makes the field and
  `qcom_battmgr_sc8280xp_convert_temp()` `int` and casts the SM8350 payload
  to `s32` before dividing. The commit notes the author only hardware-tested
  the SM8350 path at +35 °C; our X1E80100 path is untested by upstream.
  `Cc: stable`.
- **`ffce9bb7` (charge threshold write errors).** Both
  `qcom_battmgr_set_charge_start_threshold()` and
  `qcom_battmgr_set_charge_end_threshold()` call
  `qcom_battmgr_set_charge_control()`, store the result in `ret`, and then
  `return 0` regardless. A failed transport or a firmware timeout therefore
  looked like a successful sysfs write while the cached thresholds kept their
  old values. The patch propagates `ret`; it adds neither a disable
  operation nor firmware readback. `Cc: stable`.

On X1E80100 the getter requests battery status but returns the **cached**
`info.charge_ctrl_start/end`. Probe calls
`qcom_battmgr_charge_control_thresholds_init()`; without Denali's missing
`charge_limit_*` NVMEM references it cannot populate the cache from those
cells. The December 17 probe changed the cache from `0/0` to **`95/100`**,
not a verified rollback. The response case for `BATTMGR_CHG_CTRL_LIMIT_EN`
sets `error = 0` without checking actual charging behaviour. The Gen 55
boot reset the driver cache to `0/0`. Neither cached pair establishes
firmware policy or persistence. See the
[probe record](../TODO.md#charge-limit-probe-2026-12-17); no further writes.

Verification is **check-only**; nothing is spliced into the daily, recovery
or Live kernels.

- `pkgs/denali-battmgr-upstream.nix` fetches the four patches from
  linux-next with pinned SRI hashes (`sha256-0aIL8rz5FBDC2euaPl8JMoEKhIjrIVXhQ1+/IEN+R2o=`,
  `sha256-8wVrcQznYSi7Wx2i6aYJ0M/KRbn++yaOsXZbodhzdTs=`,
  `sha256-Cycyf2fDPTE1MCoDpcDyzYLcUcFdlXY+ZxPpXu1r/8s=`,
  `sha256-f6pLSGEHGobH34eufo+rLpgw8idtBjvueEcGhe1SZm0=`).
- `.#checks.aarch64-linux.denali-battmgr-compile-object` compiles
  `drivers/power/supply/qcom_battmgr.o` on AArch64: **27,656 B**,
  `sha256-0osdbVVdS3uZwFw6Wsw8fLQck+mbodD/3oUIzoFO7xM=`, ELF aarch64
  relocatable. The control (unpatched rc4) is **27,096 B**,
  `sha256-59ahQtcXbp6bYWMUclvSYA0ZBvQiSxmaF2QMkU+cFrM=`.
- The fixed build asserts, on the compiled tree: `qcom_battmgr_release_client`
  appears twice, `client_gone = true` under the lock, `disable_work_sync`,
  zero `devm_work_autocancel`, the early `INIT_WORK`, eight
  `mutex_lock(&battmgr->lock)` sites, exactly one tab-indented
  `int temperature;`, the `(s32)val` division, and 14
  `^[[:space:]]+return ret;` sites (12 before the fourth patch, which gives
  each charge-threshold setter its own). Every count was read off the patched
  source first, not guessed. The control asserts the mirror
  image: `unsigned int temperature;`, zero `client_gone`,
  `devm_work_autocancel` present, and the uncast division.
- `denali-battmgr-compile-object-diff` confirms the two objects differ and
  that the signed field exists only in the fixed source.

What this does **not** show. No kernel carrying these fixes has been booted;
there is no runtime evidence that they change suspend, resume or the gauge.
A read of **299** (29.9 °C) does not exercise signed sub-zero conversion.
The suspect `surface_thermal` values come from SAM, not `qcom_battmgr`. No
driver teardown was induced.

## Platform profile is blocked by the ACPI core, not by the device (2026-12-17)

The SAM device `01:03:01:00:01` (`ssam:01:03:01:00:01`) is registered on the
Denali boot but stays **UNBOUND**; `01:03:01:00:02` binds `surface_temp`.
The surface platform profile driver matches `SSAM_SDEV(TMP, SAM, 0x00, 0x01)`
and is compiled (`CONFIG_SURFACE_PLATFORM_PROFILE=m`), but it cannot probe
because the shared `platform_profile` core is still ACPI-gated:

```
surface_platform_profile: Unknown symbol devm_platform_profile_register (err -2)
platform_profile:  could not insert ...: Operation not supported
```

The root cause is in `drivers/acpi/platform_profile.c`:

```
static int __init platform_profile_init(void) {
    if (acpi_disabled)
        return -EOPNOTSUPP;   /* <-- this is us: DT boot, acpi_disabled=1 */
    ...
}
```

The kernel boots from a device tree (`/sys/firmware/devicetree/base` exists,
`/sys/firmware/acpi` does not), so `acpi_disabled` is true and the module
init returns `-EOPNOTSUPP` before the class exists. Loading the dependent
`surface_platform_profile` then fails with `Unknown symbol

devm_platform_profile_register`. The platform profile core is a Linux
framework (class + per-device sysfs), not an ACPI feature; it only happens
to live under `drivers/acpi/`. The surface driver itself makes **zero** ACPI
calls (`grep -c 'acpi_' surface_platform_profile.c` = 0).

Upstream already fixed exactly this. `next-20261216` carries
`699041135f75b13af046e6d847d98f28a3311aae` ("platform profile: Extract the
core from ACPI", Daniel Lezcano, Oct 2026), which moves the implementation to
`drivers/platform/profile/`, introduces the firmware-independent
`CONFIG_PLATFORM_PROFILE`, initializes the class even when ACPI is absent or
disabled, and keeps the legacy ACPI kobject as an optional compat shim that
returns `NULL` when `acpi_disabled`. It is **not** in `torvalds/linux`
`v7.4-rc7` or `master` (both still return the old `drivers/acpi/` file).
`7cda56ade327586956bf1efe5dbb6c884bf63512` completes the class-notification
and registration cleanup in the same tree.

A third queued commit `c9f47f3d6cfcb2213b7b49fd5c72b1bec5207ac1` makes the
legacy ACPI aggregate interface optional behind `CONFIG_PLATFORM_PROFILE_LEGACY`.
It only refactors how that ABI is gated; with `CONFIG_ACPI=y` and the legacy
interface enabled (our seed carries `CONFIG_PLATFORM_PROFILE_LEGACY=y`) its
behaviour is identical, and its `Documentation/` and `MAINTAINERS` hunks do
not apply to v7.4-rc4 (the docs differ), so it is left out of the check.

The seed already carries `CONFIG_PLATFORM_PROFILE=m` and
`CONFIG_PLATFORM_PROFILE_LEGACY=y`; on the unpatched tree
`PLATFORM_PROFILE` was a **dead** symbol (rc4 defines only
`ACPI_PLATFORM_PROFILE`, which `SURFACE_PLATFORM_PROFILE` selects). The
patched tree makes it live and drops `ACPI_PLATFORM_PROFILE`.

Verification (all check-only, nothing spliced into the daily/recovery/Live
kernels):

- `pkgs/denali-profile-upstream.nix` fetches the two queued commits from
  linux-next with pinned SRI hashes (`sha256-Aq/OtUTHApCYu6gTuL1eYRor0K4oBri5TKj4PaMbGiQ=`,
  `sha256-itFgxmTpNYKCIHEchcph1h8BGKjj/ZfnJfmUvsVbFw0=`).
- `.#checks.aarch64-linux.denali-profile-compile-object` builds
  `drivers/platform/profile/platform_profile.o` (core + compat shim) on
  AArch64: `core.o` 21,456 B, composite `platform_profile.o` 21,984 B,
  `sha256-7Qcv84rkg8fnrRNDV++lXnOOQzUpntSfRe6XVX4tEs8=` and
  `sha256-cHm3+cNbkejupJxzWwIifzFHpPfXZjeLQmZx/L+wJ8E=`.
- The control (no patch) builds the old `drivers/acpi/platform_profile.o`
  (21,480 B, `sha256-WHZDXyrLJOt/WnqBhqMmNxzWGRbSuPkweddyUj5bJOo=`).
- `denali-profile-compile-object-diff` proves the patch reached the compiled
  code: `nm -u` on the fixed `core.o` has **zero** `acpi_disabled` undefined
  references, while the control object still references it; the fixed
  composite defines `platform_profile_compat_kobj` (the compat shim linked
  in) and `core.o` has it undefined (the shim is called), proving `acpi.o`
  is compiled and linked under the `CONFIG_ACPI=y` gating.
- `denali-profile-kconfig` runs `listnewconfig` on the patched tree: the
  seed answers the new `CONFIG_PLATFORM_PROFILE` prompt (`=m`, not silently
  defaulted), `ACPI_PLATFORM_PROFILE` is gone, and no other option goes
  unanswered. The resolved `.config` is pinned to
  `b08af3d0c08634daca12b0fe35f86351ef891c77644ac6dd178296768d313354`.

This is a candidate for exposing the profile selector, not demonstrated
Windows parity. With the split, the unbound `01:03:01:00:01` should
bind `surface_platform_profile` and expose
`/sys/firmware/acpi/platform_profile` plus
`/sys/class/platform-profile/platform-profile-0/`. It does **not** by itself
change power draw; the profile selector is a user-visible policy knob. It
remains a check-only candidate: no kernel carrying the split has been booted
and runtime qualification is still required.

## Historical pruning baseline (next-20261120)

The following dependency review and timing predate the current ZFS
installation. They are **not** instructions to install a test boot entry,
replace an input or reproduce the old filesystem layout.

`pkgs/config-denali-mainline.aarch64` targets the **native Surface test desktop** in
`nixosConfigurations.surface`. It is not a general arm64 distro configuration.
The benchmark is a full compile on the Surface, not an incremental Kbuild run.

## Scope and retained dependencies

The review used the evaluated host (including initrd requests, filesystem and
service options), the enabled nodes in the Denali OLED DT, and Kconfig/module
dependencies. The previous running module list can confirm device bindings but
is not a keep list. The resolved config **after the touch patch queue** is what
counts; an `olddefconfig` run on unpatched upstream loses `SPI_HID_OF`.

| Feature | Kernel choice |
| --- | --- |
| ARM64 zboot UKI, NVMe, ext4 root, VFAT ESP | Retain EFI, partitions and native storage, and a strict initrd module closure. Generic initrd suggestions are disabled for Denali, not missing-module checks. |
| Niri, early Plymouth, GPU tests | Keep MSM/DPU/Adreno, eDP, Samsung ATNA panel, DP PHY, simpledrm, console and debugfs/CRC. Remove unrelated DRM controllers and panels. |
| Denali dependencies | Keep RPMh, SCM, SMMU, GLINK, GPI, PHY, TLMM, QFPROM, SDAM, PMIC power key/RTC, thermal/ADC paths. `SC_LPASSCC_8280XP` and `SM_VIDEOCC_8550` are required by the DT despite their names. |
| Touch, keyboard, YubiKey | Keep SPI HID/QSPI, serdev, input/uinput, Surface SAM and ACPI (required by the SAM Kconfig), and USB HID. |
| Wi-Fi, Bluetooth, USB-C | Keep ath12k/WCN7850, UART/QCA Bluetooth, r8152 and common USB Ethernet, DWC3/xHCI, UCSI/GLINK, Type-C mux and DP altmode. |
| Audio and media | Keep native LPASS/SoundWire/WSA884x, USB and DP audio, Iris video engine and USB UVC; remove unrelated card, codec and capture drivers. Retaining a driver is not proof of working firmware or hardware. |
| Desktop and firewall | Keep namespaces, BPF LSM and its tracing dependencies, seccomp, cgroups, iptables/netfilter, multicast and filesystem notification. No VM or specialized networking drivers required. |
| Build speed | Remove DWARF and module/kernel BTF, plus unrelated drivers and optional tracing/test features. Keep debugfs, pstore, kallsyms and embedded config. This build lacks BTF-based debugging. |

Known regression in the pruned `next-20261120` config: both Denali WSA884x
codecs use LPASS GPIO 12 as a shared reset. Removing `GPIO_SHARED_PROXY=m`
left the GPIO proxy devices unbound, with `reset_gpio` and both codecs deferred.
The ALSA card was absent and PipeWire only exposed `Dummy Output`. This remains reproducible on the retained Gen20 closure. Restore
`GPIO_SHARED_PROXY=m` in the normal kernel config alongside `RESET_GPIO=m`;
FullIO now inherits both instead of substituting the proxy in a private config.
The config regression check requires both. This source correction does not
modify Gen20 or install a new default.

The running host still mounts ext4/VFAT only. `BTRFS_FS=m` is now built, and
the Denali initrd retains `dm_mod`, `dm_crypt` and `btrfs`, so a later formal
volume can be unlocked by this kernel. AES, xHCI and USB HID are already
built in, which covers LUKS2 and a touch-only FIDO2 token. This does not
convert `NIXOS_ROOT`, enroll a key, or make the current generation boot a
Btrfs root. Do not point `fileSystems` at LUKS/Btrfs until that volume exists.

## Historical build timing

On the 12-core Surface with prepared dependencies and no compiler cache,
`next-20261120` completed the full kernel build in **514 s** and the system
closure and boundary check in **32 s** (total **546 s**). The built Kconfig
has **1,740** module-valued symbols versus **4,860** in the previous seed.
The resulting private UKI passed offline assembly and section verification;
physical boot validation is a separate step.

## Two queued SSAM teardown fixes, checked on rc4 (2026-12-17)

In rc4, controller removal and late probe unwind in `aggregator/core.c`
(lines 807 and 765) call `ssam_controller_shutdown()` →
`ssh_rtl_shutdown()` → `ssh_ptl_shutdown()`. Ordinary suspend instead calls
`ssam_controller_suspend()`, which changes the state to
`SSAM_CONTROLLER_SUSPENDED`. The reboot/shutdown callback
`ssam_serial_hub_shutdown()` disables notifications and sends display-off
and D0-exit notifications; it does not shut down the packet layer. These
fixes concern **teardown**, not evidence of a normal sleep or reboot defect.
Both apply to rc4 with fuzz=0 and compile on AArch64:

- **`5a73b420` (use-after-free).** Both drain loops call `ssh_packet_put()`
  on the loop variable, dropping the reference the queue or pending set held,
  which can free the packet before the iterator advances. The iterator then
  reads the list node of the freed packet. `list_for_each_entry_safe()`
  caches the next pointer first. This is a real bug in stock rc4: lines 1992
  and 2000 use the unsafe form.
- **`44bf8111` (wrong completion list).** Pending packets were moved via
  `pending_node` into `complete_q`, but their `queue_node` may still be in
  use by the queue for retransmission, so the wrong node was traversed and a
  packet could be completed twice or freed while still queued. rc4 line 1986
  shows the wrong target.

A third queued fix in this file set, `56dd7ee4` (propagate `-EPROBE_DEFER`
from `ssam_irq_setup()`), is **not** included. It handles deferred lookup of
an explicitly described wake GPIO. The live `microsoft,surface-sam` node has
no such GPIO but does have `interrupts-extended` (TLMM 91, rising edge),
matching `x1-microsoft-denali.dtsi` and live `ssam_wakeup` IRQ registration.
Both versions fall back to `fwnode_irq_get()` for this absent GPIO.

No daily patch touches `ssh_packet_layer.c`, so the check is against stock
rc4. Verification is **check-only**:

- `pkgs/denali-ssam-ptl-upstream.nix` fetches the two patches from
  linux-next with pinned SRI hashes (`sha256-cttZ7NMifPGre6jv5mLatnjAE7uaDnmYGxpoZy+0alA=`,
  `sha256-x/CnGEw98Q9MDUHezSArrt1f5kC9aJZgipDt/EfenEY=`).
- `.#checks.aarch64-linux.denali-ssam-ptl-compile-object` compiles
  `drivers/platform/surface/aggregator/ssh_packet_layer.o` on AArch64:
  **43,688 B**, `sha256-AfrkiuR2ncverAx8a8yAdzqbheauWJw7Qed+ex/ib/k=`, ELF
  aarch64 relocatable. The control (unpatched rc4) is **43,624 B**,
  `sha256-Mj4NWLc6GGQBunCMdcH9cm2BXmOUKSm0MflbM8BAYnQ=`.
- The fixed build asserts, on the compiled tree: two
  `list_for_each_entry_safe(p, n, &complete` sites and zero
  `list_for_each_entry(p, &complete` sites, plus the pending move targets
  `complete_p` (1) and never `complete_q` (0). The control asserts the mirror
  image. Every count was read off the patched source first.

## One queued surface_battery fix, checked on rc4 (2026-12-17)

The charger driver names `BAT1` as a consumer. In rc4,
`spwr_external_power_changed()` schedules a battery update after five seconds
on a non-freezable queue. If it runs after the controller suspends,
`ssam_request_sync_submit()` checks for `SSAM_CONTROLLER_STARTED` and can
warn and return `-ENODEV` (`controller.c:1703`). The upstream report names
`ssam_request_do_sync_with_buffer`; it is **not a Denali trace**.

- **`7b422125` (defer the AC-triggered update across suspend).** Queue the
  work on `system_freezable_wq` instead. Freezable workqueues are frozen
  before devices are suspended and thawed after they have resumed, so a
  pending update now runs only once the controller is reachable again.
  Nothing is lost: `surface_battery_resume()` already rechecks the full
  battery state.

Applied with fuzz=0 and compiles on AArch64. Verification is **check-only**:

- `pkgs/denali-sbattery-upstream.nix` fetches the patch from linux-next with
  a pinned SRI hash (`sha256-WiJmWCwBePeh2Dz/wmrC59a0nprpoJWXpXnCvHMHwlQ=`).
- `.#checks.aarch64-linux.denali-sbattery-compile-object` compiles
  `drivers/power/supply/surface_battery.o` on AArch64: **19,304 B**,
  `sha256-2AQ+K2bDR47aempIP45sIL4tQ1S0dBgbh5GFl33c4QQ=`, ELF aarch64
  relocatable. The control (unpatched rc4) is **19,304 B**,
  `sha256-2mjWnVtnA7Wef+FOYCGtpc4udOuJ8R7ZUGTxB2h05Ac=`.
- The fixed build asserts the update is queued on
  `system_freezable_wq` with zero `schedule_delayed_work(&bat->update_work`
  sites and the explanatory comment. The control asserts the mirror image.
  The equal object size is expected: the change is one function call and a
  comment, so the objects differ in content but not in length.

**Not reproduced here.** No matches for the two request function names,
the BST work function or the reported `-19` error in retained kernel logs.
That does not prove the race never occurred. Lid closure is **not** a
suspend trigger on this host. The bare protocol already includes an
unplugged, stable minute before the power-key request; it is not a test of
the five-second AC-edge race or evidence that the fix would save energy.

## Aggregator registry fixes already present in rc4 (2026-12-17)

Two more queued `platform/surface` aggregator fixes were checked and **both are
already in the rc4 baseline**, so there is nothing to apply:

- **`acd0acb8` (missing `fwnode_handle_put()` in the registry walk).** rc4
  `bus.c:492` already carries `fwnode_handle_put(child)` inside the
  `fwnode_for_each_child_node()` loop, and `bus.c:56` has the companion
  `fwnode_handle_put(sdev->dev.fwnode)`. The patch fails to apply because the
  context it targets is already fixed.
- **`bc923d59` (wrong warning when the controller is destroyed in probe).**
  The patch widens `WARN_ON(ctrl->state != SSAM_CONTROLLER_STOPPED)` to also
  accept `SSAM_CONTROLLER_INITIALIZED`. Both conditions are already
  present at rc4 `controller.c:1395–1396`.

Both were excluded from the candidate set rather than fuzzed in, matching the
rule that a hunk conflict is not grounds for acceptance.

## USB-C / retimer fixes already present in rc4 (2026-12-17)

The Parade PS883x retimer is on both Denali USB-C receptacles, so its fixes
matter for the USB3 + DP Alt Mode path used daily. Two queued candidates were
checked and **both are already in the rc4 baseline**:

- **`647f31f3` (disable USB4 on incomplete USB4 platforms).** rc4 already has
  `ps883x_disable_usb4_compats[]` = `qcom,x1e80100`, `qcom,x1p42100`,
  `qcom,hamoa`, `qcom,purwa`, and the probe already logs
  "USB4 disabled until platform USB4 support is complete". The Denali SoC is
  `qcom,x1e80100`, so this quirk already applies here.
- **`b229b22b` (Fix DP+USB3 configuration).** rc4 already writes
  `CONN_STATUS_0_USB_3_1_CONNECTED` to `cfg0` (not `cfg1`), and the switch
  already lists `TYPEC_DP_STATE_D` before `TYPEC_DP_STATE_C` with a
  `fallthrough`, so both regressions from `6bebd9b7` are already closed. The
  patch fails to apply because its context is already correct.

rc4 already waits 30 ms after configuration (`fsleep(30000)`). The
`1f9d65e0` VDDIO delay and `640d4a56` status clearing are present in the
separate [PS883x comparison](denali-ps883x.md), not in the daily kernel.
Neither compilation nor two bound retimers prove SuperSpeed in both
orientations.

## Temp-alarm indexing fix already present in rc4 (2026-12-17)

`51c262cf` fixes indexing a pointer to a map instead of the elements of that
map on db845c. In rc4 `qcom-spmi-temp-alarm.c` already uses
`(*chip->data->temp_map)[threshold]` at both sites (lines 348, 538) and
does not use `chip->data->temp_map[threshold]`. No extra patch. This
source check does not establish that the eight alarms have probed.

## pmic_glink_altmode suspend fix already present in rc4 (2026-12-17)

This is the exact retimer-over-I2C path on this board. The GLINK smem interrupt
is registered with `IRQF_NO_SUSPEND`, so incoming altmode messages can be
delivered during late suspend and early resume, scheduling
`pmic_glink_altmode_worker()` on `system_wq` while the I2C controller (and the
Parade PS883x retimer it drives) is suspended. The queued fix was checked and
is **already in the rc4 baseline**:

- **`c7c56b6e` (Fix device access from worker during suspend).** Moves the
  worker to `system_freezable_wq`. rc4 already has
  `queue_work(system_freezable_wq, &alt_port->work)` at both sites (lines 454
  and 505) and zero `schedule_work(&alt_port->work)`, so the patch fails to
  apply because its context is already correct. Both PS883x retimers are
  bound (`i2c-1-0008`, `i2c-3-0008`). `Transfer while suspended` and
  `pmic_glink_altmode_worker` were not found in the retained logs.
  Absence of those strings alone would not prove the race absent.

## pmic_glink altmode / OF-node fixes (2026-12-17)

Three queued `soc/qcom` fixes were checked:

- **`c7c56b6e` (device access from worker during suspend)** and
  **`65702c3d` (OF node leak)** and **`0c79a829` (avoid losing early rpmsg
  probe)** are all **already in the rc4 baseline**: rc4 has
  `queue_work(system_freezable_wq, &alt_port->work)` at both sites,
  `of_node_put(dev->of_node)` in `pmic_glink_aux_release()` plus the
  error-path put, and `-EPROBE_DEFER` for "no pmic_glink device to attach
  to". All three patches fail to apply because their context is already
  correct.
- **`dc95951a` (use-after-free of work items on unbind).** This one **applies
  cleanly** to rc4. rc4 has no `disable_work_sync` for the per-port works on
  unbind; the patch adds a `pmic_glink_altmode_disable_work()` action that
  disables `enable_work` and every per-port work, registered after the client
  so on unbind the workers are waited for before the client, typec handles and
  altmode context go away. This is a real unbind-time UAF on the Type-C
  altmode path (the PS883x retimers on this board), though it is a teardown
  race rather than a suspend race and is only hit if the driver unbinds while
  work is in flight.

  `.#checks.aarch64-linux.denali-pmic-altmode-compile-object` compiles
  `drivers/soc/qcom/pmic_glink_altmode.o` on AArch64: **23,216 B**,
  `sha256-eWIhExXiZMBFmD80mpVOJ4wKqFDejNvaPrYW74ukDGc=`, ELF aarch64
  relocatable. The control (unpatched rc4) is **22,688 B**,
  `sha256-b8E9+FBDq8sMtFoesAuHZarS6Nbmgu5Vi3XABAutvYU=`. The fixed build
  asserts `pmic_glink_altmode_disable_work` appears twice (definition and the
  `devm_add_action_or_reset`), both `disable_work_sync` calls, and the
  "Registered after the client" comment. The control asserts zero occurrences
  of the action and of any `disable_work_sync`.

## SAM HID fixes already present in rc4 (2026-12-17)

The SAM keyboard and touchpad use `surface_hid`. The native G6 touchscreen
instead uses `mshw0485-touch` on SPI. Two queued fixes were checked and **both are
already in the rc4 baseline**:

- **`2b2bcc76` (Fix get-report request).** The get-report call must mark the
  request as expecting a response (`SSAM_REQUEST_HAS_RESPONSE`), or the
  request returns before the response arrives and the buffer reports zero
  length. rc4 already has `rqst.flags = SSAM_REQUEST_HAS_RESPONSE;` at both
  request sites (lines 63 and 146), so the fix is present. The patch fails to
  apply because its context is already correct.
- **`dc0fd0ac` (Use correct event registry).** The event registry must be
  addressed with the same target ID as the device. rc4 already computes
  `shid->notif.event.reg = SSAM_EVENT_REGISTRY_REG(sdev->uid.target)`, so the
  fix is present. The patch fails to apply because its context is already
  correct.

Our observed SAM HID devices have target ID 2. Neither fix is evidence
about native SPI touchscreen reports.

## Two queued adc5-gen3 fixes, checked on rc4 (2026-12-17)

Gen 55 introduces the module, not these two patches. Its DTB has two
`reg` cells (`0x9000`, `0x9100`) and zero `qcom,adc-tm` channels. Thus
`adc5_gen3_probe()` should neither encounter an empty `reg` nor enter
`if (adc->n_tm_channels > 0)` to create the auxiliary TM device. These
defensive fixes are not prerequisites for the eight thermal IIO consumers.
Both apply cleanly and compile on AArch64:

- **`a843e0f7` (free the TM auxiliary-device wrapper in the release callback).**
  The `tm5_aux_dev_wrapper` and its `tm_props` array were allocated with
  `devm` on the parent ADC device, so they were freed on parent detach, while
  the auxiliary device could still be referenced. The fix allocates them
  plainly, releases them (plus `of_node_put`) in the release callback, and
  unwinds correctly when `auxiliary_device_init()` or the `tm_props`
  allocation fails.
- **`3d5fc662` (reject an empty reg property in probe).**
  `device_property_count_u32()` returning zero elements is not an error for the
  helper, so an empty `reg` property was previously accepted with
  `num_sdams == 0`. It now returns `-ENOENT`.

Two further queued fixes in this file are **already in rc4** and were excluded
rather than fuzzed in (the patches are detected as reversed):

- **`25d15b41`** (reuse the IIO device ID for the ADC_TM aux device): rc4
  already calls `adc5_gen3_add_aux_tm_device(adc, iio_device_id(indio_dev))`.
- **`b39f9b4b`** (share the SDAM0 IRQ with the ADC_TM aux driver): rc4 already
  requests it with `IRQF_ONESHOT | IRQF_SHARED` and the "shared with the
  ADC_TM auxiliary driver" comment.

A third queued fix, **`097eb5d0`** (lock annotations on the mutex helpers), only
changes `__acquires()`/`__releases()` arguments, which expand to nothing
outside sparse. It is excluded because it cannot change codegen and would make
the object-diff check meaningless.

Verification is **check-only**:

- `pkgs/denali-adc5gen3-upstream.nix` fetches the two patches from linux-next
  with pinned SRI hashes (`sha256-4SDvULd3CTe0m+ID2q+LvXGEOuLNJG02mO9fnXnUYDQ=`,
  `sha256-pWgxOhW+dkX7+1VIqLDsUE4/vjb5LlNRRoycrJKhuBs=`).
- `.#checks.aarch64-linux.denali-adc5gen3-compile-object` compiles
  `drivers/iio/adc/qcom-spmi-adc5-gen3.o` on AArch64: **28,656 B**,
  `sha256-YImGfq9/90h0B0Hpf0pPefDyPgVY+ge0XzBUXAqW2xs=`, ELF aarch64
  relocatable. The control (unpatched rc4) is **28,552 B**,
  `sha256-xQz83hRJatpZi7SO/FpRIp5ZmpQ/jI8TkpcCszX4x0k=`.
- The fixed build asserts zero `devm_kzalloc_obj(adc->dev, *aux_device)`, one
  `kzalloc_obj(*aux_device)`, the `of_node_put(dev->of_node)` in the release
  callback, and two `return -ENOENT` sites (the second being the empty-reg
  reject). The control asserts the mirror image. Every count was read off the
  patched source first.
