# Denali premature `deep` return: distinguish the interrupt route from the cause

Scope: non-5G OLED Surface Pro 11, Gen 15 and Gen 22 runtimes, kernel
`b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f` (`7.4.0-rc4-Surface`),
UEFI `175.449.235`. This is an observation tool, **not** a wake-policy
change. Keep the OLED-gated touch recovery; red flash is separate.

**Gen 30 touch loss, 2026-12-07 (same boot, before ACWake boot).** At 20:34:24 feedback A1 timed out while the lid was closed; retry 2/3 after lid-open/OLED-enable succeeded at 20:34:55. At 20:41:33 the first eDP-only disconnect return reported panel reset #3; A1 then timed out three times, including retries 2/3 and 3/3 logged as “OLED enabled”, and exhausted the budget at 20:41:39. The next disconnect return at 20:42:44 repeated all three failures through 20:42:50. The log proves what the DRM follower gate allowed, not when the panel/touch controller became electrically ready or whether the lid was already open when the retries ran. At 21:43 the owner tapped the lit inner panel: zero evdev events, no new HEAT/output frames (250/250), `feedback-a1`, `mode_enabled=0`, with the original driver still bound. This is a controller reinitialization failure, not Niri mapping, the ACWake build, or the RTKit request. Retain the evidence before reboot; do not add unbounded retries or replay the baseline sleep. Private trace `~/.local/state/denali-sleep/w1-touch-live.efYterab/`.

## What changed the diagnosis

- The December 5 ring reports `0x81` (battery *information* changed) on
  CPU 0, 112 µs after `syscore_resume` ends, then the first battery wakeup
  source 27 µs later. This is not a charging transition (`0x83`). No early
  Linux wake IRQ was latched. See [the exact trace](denali-oled-resume-candidate.md#gen-15-overnight-evidence-asiashanghai-december-45).
- The LPASS receiver routes through `408000.mailbox` (Linux IRQ 13 on this
  boot, GIC INTID 261) to `glink-smem` (Linux IRQ 246, IPCC `0x00030000`).
  The live LPASS `glink-edge` DT property specifies client 3, signal 0.
  `IRQF_NO_SUSPEND` on the IPCC and GLINK actions permits delivery during
  resume independently of `pm_system_irq_wakeup`. The existing IPCC
  `resume_noirq` callback can see only **still-pending** messages. Normal
  IRQ delivery already resumed after `syscore_resume`; a sentinel there
  cannot exclude a signal that was already cleared in the IRQ handler.
- The SAM EC GPIO handler does not retrieve the EC event reason. The live
  wake policy for `surface_serial_hub` was `disabled`; its driver enables
  the ordinary IRQ across suspend unconditionally, but only calls
  `enable_irq_wake()` if `device_may_wakeup()`. A one-count delta does not
  establish which event woke firmware. Wi-Fi device wake and `iw ...
  wowlan show` were both disabled when checked awake; no Wi-Fi wake was
  established. The RTC constraint is unchanged. The live APPS RSC has
  zero CONTROL TCS, so the pinned `rpmh_rsc_write_next_wakeup()` exits
  without programming its next-wakeup register. None of these checks
  excludes a firmware-originated wake invisible to Linux.
- [January 2025 upstream discussion](https://lists.openwall.net/linux-kernel/2025/01/30/338)
  describes some chargers producing a `0x283` notification and a wake.
  That is a different notification and is not evidence about hours-long
  steady AC. The [November 29 proposed series](https://lore.kernel.org/all/20261129134442.579-1-tvlad744@gmail.com/)
  changes when Linux dispatches PMIC GLINK messages; the charger policy
  explicitly does not enable the X1E variant. Evaluation on SM8750 in
  `s2idle` is not a fix for Denali PSCI `SYSTEM_SUSPEND`.
- December 5 awake power snapshot: `ADP1` and Qualcomm `ac` online, Qualcomm
  USB and both UCSI inputs offline, `BAT1/alarm=0`. `BAT1` reported 80%
  (38.216/47.770 Wh) and Qualcomm 100% (47.770/47.770 Wh) at nearly
  identical voltage. The [November 28 AC transition checks](denali-power-touch-no-reboot.md)
  already showed the same discrepancy before, during and after an AC edge.
  A gauge offset in these two awake reads does not show a new overnight
  charge transition. No charge threshold or AC configuration was changed.

## Candidate selection (2026-12-05)

Official kernel.org tag checks returned `v7.4-rc5`
(`c8cbaa094f4f7cc4e4d5a1e3ea7be5dfb362dcbb` tag object) and
`next-20261204` (`43e43ba26bd6085bf63c91fb6ea07fb4195b43ce` tag object).
Compared the file contents with the pinned rc4 tree, not just tag dates:
IPCC, PDC, RPMh RSC, PMIC GLINK, GLINK-SMEM, battmgr, Hamoa and Denali
DTS are byte-identical in rc5. In linux-next, the PDC change maps GIC
ESPIs, the RSC change selects read request length for newer controllers,
and the battery diff includes additional supply properties/variants and
lifecycle handling, not selective `0x81` suppression. IPCC and the two
GLINK files remain unchanged. No demonstrated early-wake fix here; retain
rc4 rather than interrupt the current candidate. Microsoft lists the
installed UEFI version in the October 30 Surface update (“idle low-power
state” and Windows sleep/hibernate/restart notes); that wording doesn't
establish applicability or a newer firmware fix for this Linux case.
The local `fwupdmgr get-updates` check against the available LVFS and
vendor-directory metadata did not offer a system or device firmware
update. It does not cover every Microsoft distribution channel.

## Reproduce the read-only diagnostic

`scripts/denali-wake-route.sh` uses checked, narrow tracefs kprobes. A
mismatched running kernel or battery ELF fails before any probe is added;
verify against the `.notes` of the exact kernel package's `dev/vmlinux`
and the loaded battery module's build-ID note. Kbuild GNU build ID
`e00e5fc32ba9545ee4af8ae5b180f86bdbe7ce09` matches the recorded section.
On this ELF, `qcom_ipcc_irq_fn+0x2c` is reached after the regular read of
`RECV_ID`, with non-sentinel ID in `w19`, before the write at `+0x54`.
`qcom_ipcc_pm_resume+0x48` observes `w4` including `0xffffffff` (no pending
event). No extra MMIO read, acknowledge, or message interception.

First qualify `--awake-check` as root in an attended terminal: one native
`status` read must record the parent action, IPCC `3:0` **before the
clear**, GLINK action, then a battery status reply on the same CPU. No
suspend is requested. This passed at **09:45:56 on December 5**: CPU0 at
53105.872960 (GIC parent IRQ 13), .872961 (ID `0x00030000`), .872963
(GLINK IRQ 246), and .872972 (battery status reply). The trace contained
46/46 records, all overrun/drop counters zero, and sleep counts stayed at
1 success / 0 failure. Evidence: `~/.local/state/denali-sleep/route-check.5uBb24OJ/`
(root original `/var/log/denali-wake-route.DxlHv5SH/`). This validates
probe offsets and the awake route only; neither one-shot PM trigger
fired in this test.

For the owner's next **ordinary** sleep, `--next-deep` arms collection on
`machine_suspend[3] begin` and stops at `dpm_resume_early`, after noirq
resume. Use the exact tested kernel/module and a checksum-verified,
root-owned copy of the script (the running service must not use writable
user files). Example, from the attended root shell:

```sh
systemd-run --unit=denali-ipcc-next-deep.service --service-type=notify \
  --property=NotifyAccess=all --property=TimeoutStartSec=30s \
  --property=RuntimeMaxSec=36h --setenv=PATH=/run/current-system/sw/bin \
  /run/current-system/sw/bin/bash "$rootdir/route.sh" --next-deep 64800
systemctl show denali-ipcc-next-deep.service -p ActiveState -p StatusText
```

The awake budget is 600 seconds by default, or up to 64800 (18 hours)
when explicitly supplied. Awake polling uses monotonic time with a
30-second interval, not a wake alarm. The actual trace window is set
by kernel events, not polling. The transient service neither changes
wake settings nor initiates sleep. Both modes save root-only evidence
under `/var/log/denali-wake-route.*` and clean up their probes. Verify
return markers, the stop-trigger count, and buffer loss. The intended
comparison is whether `3:0` is present in the very first interrupt
delivery before secondary CPUs return or only later, and which other
paths and notification types were visible in that same window.

### December 5 readiness for the next ordinary sleep

- `denali-ipcc-next-deep.service` reported `ActiveState=active` after both
  trace triggers were read back. Start **09:57:52 CST**, with an 18-hour
  awake window (until approximately **03:57:52** if it never enters
  sleep). Root archive: `/var/log/denali-wake-route.HCweSHCf/`. The old
  ring (`denali-early-wake-ring.service`) and user lid/timeline observer
  remained active; the earlier archive was not overwritten.
- On this same boot, `s2idle [deep]`, `pm_test=[none]`, suspend counters
  `1/0`, and touch srcversion `14CC1D320746866E0B22AEC` were unchanged.
  No RTC wakealarm file or `WakeSystem=yes` among the listed timers;
  that neither measures nor rules out firmware wake mechanisms. `/var/log`
  and `/run` have space for the bounded capture. The first arm/stop across
  real sleep is still unexercised; the kernel config has no synthetic
  trace event injection, and no test suspend or new boot was requested.
- After return, first confirm the same boot ID, the suspend counter
  advanced, and the unit reported a successful snapshot (not a timeout,
  abort, or reboot). In the attended root readback, preserve the exact
  `baseline`, `triggers`, `events`, `losses`, `irq-map`, the original ring
  snapshot for the new counter, and the corresponding PM/lid journal.
  Keep the raw files private and unedited. Use the user timeline for
  elapsed sleep and lid state; boot-clock timestamps can repeat across
  `machine_suspend` before timekeeping resumes. No daytime test of the
  trigger is counted as a measured overnight result.
- `python3 scripts/denali-wake-route-readout.py <private-copy>` parses the
  saved `events` and `losses`. It rejects missing or repeated boundaries,
  malformed/partial records and nonzero/incomplete loss counters. It
  preserves the event order and marks which were before the first
  secondary CPU return. The parser was checked on the historical 192/192
  real trace and fixtures for early IPCC, a competing wake IRQ, missing
  boundaries and record loss. Silence in a qualified trace only means
  *not recorded* in the traced Linux window.

### December 6 preflight on Gen 22

The SysV IPC rebuild kept `7.4.0-rc4-Surface` but changed the kernel notes SHA-256 to `658eecba16fdf325c4cde697650044035b89d6885f1fca2eccbce512e7722568`. For booted package `kdali8nvw1p50qml365rk2z7wpmpgrg7-surface-mainline-7.4.0-rc4`, use its raw ARM64 `Image` with offsets from `_text` in its own `System.map`. The bytes spanning `__start_notes` to `__stop_notes` match `/sys/kernel/notes` exactly. Compare with the previous reviewed Image, identified the same way: both IPCC routines moved; in `irq_fn` (192 bytes) and `pm_resume` (128 bytes) only the relative `bl` encodings differ, targeting the same mapping, dispatch and stack-check routines. Disassembly confirms `irq_fn+0x2c` still reads the already-loaded `w19` before the `+0x54` ACK, and `pm_resume+0x48` still sees `w4` including the sentinel. Loaded `qcom_battmgr` note hash is unchanged. The recorder explicitly accepts those two known kernel note hashes, not the release string alone.

Preflight observed `s2idle [deep]`, suspend success/fail `0/0`, external power and DP-2 connected, and the existing docked/AC lid actions both `ignore`. The independent user observer (`denali-gen22-lid-timeline.service`) recorded an initial snapshot under `~/.local/state/denali-sleep/gen22-bedtime.*` and is capped at 36 hours. The attended arm then passed the live awake IRQ-chain check (`/var/log/denali-wake-route.WYnyOoB7/`) and reported both root services ready at **02:23:34–35 CST**, still `pm_test=[none]`, success/fail `0/0`. The one-shot trace is `/var/log/denali-wake-route.4ea5Lpa9/`, the independent ring `/var/log/denali-long-wake.y3cvbKUj/`, and the user lid/timeline is `~/.local/state/denali-sleep/gen22-bedtime.fWp0IaFz/`, boot `d06310d5-85f5-4bde-b96c-fecdd07c5b82`. This verifies readiness only. No suspend was requested by the tools and no previously collected archive was replaced.

### December 6 overnight result: first delivered IRQ, not a firmware cause

Kernel journal: `PM: suspend entry (deep)` at **02:26:51**, `PM: suspend exit` at **07:31:56 CST**. The user timeline measured **18,301.728 s** asleep, one success, zero kernel failures. At return logind reported the lid closed, AC present, docked and DP-2 connected. `Lid opened` did not arrive until **12:51:14**. The three earlier `ExecStartPre` refusals at 02:25–02:26 were active client audio streams; `systemd-sleep` had not yet run and those are not extra sleep returns.

The one-shot service saved successfully at 07:32:06. The parser accepted **748/748 records** with complete, zero per-CPU loss counters. On CPU 0, relative to `syscore_resume end` in this trace:

| Offset | First records on return |
| ---: | --- |
| +17 µs | IRQ 13 `408000.mailbox` (GIC INTID 261) |
| +34 µs | IPCC ID `0x00030000` (LPASS `3:0`), **before clear** |
| +46 µs | IRQ **254** `glink-smem` (Linux IRQ numbering differs from Gen 15) |
| +80 µs | battery information notification `0x81` |
| +105 µs | IRQ 11 `arch_timer`, **after** the mailbox chain |
| +464 µs | first secondary `CPU_ON` begins |

The independent ring retained **618/618** records with zero losses. It recorded the same `0x81`, then `qcom-battmgr-bat` wakeup-source activation 12 µs later. Neither recorder saw `pm_system_irq_wakeup` in the return window. The later IPCC noirq read saw `0xffffffff` (empty), consistent with the earlier ACK. This answers whether the battery route arrived only late in Linux resume: **it was the first delivered IRQ we could see**. It does not establish what caused firmware to leave `deep`; a queued message can also be delivered first. The next useful evidence would be a documented X1E/Denali firmware wake-reason latch or a supported selective policy with a controlled comparison, not another identical trace or disabling the shared mailbox.

Touch diagnosis is separate: first A1 timed out while closed, retry 2/3 initialized after opening at 12:51, and a valid HEAT frame arrived. This is not an owner finger-input or red-flash observation for this night. Raw records are private on Surface: `~/.local/state/denali-sleep/gen22-bedtime.fWp0IaFz/readback.f73n6O7r/` (`route/`, `ring/`, journal extracts and timeline). Both trace units and the timeline observer were inactive after readback; nothing was rearmed.

### Intervention B: do not request the battmgr push subscription

This is a causal A/B intervention, **not** another night with a recorder and not an accepted fix. In the pinned `drivers/power/supply/qcom_battmgr.c`, the service-up callback marks the client available and schedules a worker that sends opcode `0x04`. Only the opt-in Denali OLED comparison omits this subscription request, including after reconnect. It does not send an undocumented disable command, filter messages after delivery, change IRQ masks, alter charge thresholds or turn off GLINK. The firmware may send unsolicited events regardless. Existing status queries and incoming messages are handled normally. Since `0x81` normally invalidates the pack-info cache, the comparison also bounds that cache to 60 s **on read**; it adds no polling or wake timer. This changes the whole battmgr push subscription, not just `0x81` or just sleep. Do not ship it as a general battery policy. On the baseline, sysfs confirmed `BAT1` and `ADP1` are driven independently by `surface_battery` and `surface_charger`, and USB-C supplies by `ucsi_glink`; the desktop gauge explicitly selects `BAT1`.

- Build without activating: on Surface in `~/Repos/surface.nix`, `nix build --max-jobs 1 --cores 4 --no-link .#checks.aarch64-linux.denali-battmgr-comparison`. Passed on Gen 22 (`a00a95c`): Kbuild linked the candidate against the booted kernel's dev output. The check compared ordinary vs experimental NixOS module trees, the auxiliary-device alias, signature format and inclusion of the exact candidate certificate in `modules.cer`. A same-name replacement failed the last gate and is **not** used. The working candidate uses a distinct module name, `denali_battmgr_compare` (srcversion `11A863E6D23B80FE2B31FA8`); the live stock driver remained `qcom_battmgr` (`90F22856CF4BF54740460C6`). The upstream tag check on Dec 6 again reported final `v7.3`, `v7.4-rc5`, `next-20261204`; no kernel baseline change is needed.
- Deployment is a separate step: lock the reviewed hardware input in `flakes`; only on the experiment branch add `inputs.surface.nixosModules.denali-battmgr-comparison` to the Surface host imports. Keep Gen 22 and the independent rescue entry, deploy via normal `sudo nixos-rebuild switch --flake .#surface`, then owner-controlled normal reboot. The import both blacklists the **old client module** from early boot and loads its replacement. No in-place unload/reload: it cannot retract an existing firmware subscription. Do not arm the old battery kprobes against the replacement.
- Deployment record (Dec 6): `flakes` branch `experiment/denali-battmgr-subscription` at `543a141` selects hardware rev `d3a5a92`. Materialized the exact Git input locally on Surface with `nix flake archive` and the locked NAR hash; no push, input override or secondary flake. Built the installed host natively: same kernel image, DTB and stub as Gen 22; only `module_blacklist=qcom_battmgr` added to the command line. Signed replacement, Type Cover initrd aliases, ZFS, `dm-crypt` and FIDO2 token in the candidate initrd were checked. Normal attended switch installed **Gen 23** (`cnwypqs0…`); the generated UKI selects that exact system with `deep` and the blacklist. EFI entries and UKI hashes for Gen 22 and Gen 19 were unchanged, and the historical Gen 1 profile was retained (not a current ESP entry). No fresh independent USB boot test was done. At switch readback the machine was still booted on Gen 22 with the stock module bound; the experiment is not live until the owner's normal reboot.
- First boot versus second boot (Dec 6): the owner saw touch-Key, Plymouth activity, black screen and a return to the firmware logo, then successful boot on the second attempt. Both boot records identify the same Gen 23 closure. In failed boot `247b2f94…`, FIDO2 completed, `/dev/mapper/cryptroot` appeared, `surfacepool` imported and stage 2 began. The comparator module inserted, with no subscription-skip marker or driver error retained. The journal ends at **14:03:18** after `Starting Mount ZFS filesystems` and the journal-flush timing line, with no mount completion or orderly shutdown. No panic, oops, hung-task report or pstore file was retained. Boot `1ff0b028…` completed both services and later recorded the comparator marker. This reproduces the historical [Gen 6 stage-2 failure signature](https://github.com/kekeqwq/flakes/blob/master/hosts/surface/README.md#已知风险与取证) even with `Storage=persistent`; it is **not** proof of a ZFS deadlock, watchdog reset, or comparator causation. The current pool reports healthy; that does not explain the failed boot. Private logs: `~/.local/state/denali-sleep/battmgr-compare.xN6U9y8k/first-boot.weKqLiFr/`. Do not request a repeat boot or an overnight test to diagnose this. Keep the RTC/monotonic clock discontinuity across switch-root in mind.
- Awake gate before any sleep comparison: check the candidate is actually bound (`readlink -f /sys/class/power_supply/qcom-battmgr-bat/device/driver/module`), the stock module is absent, the service-up journal says `not requesting battery push notifications`, and on a normal AC change both `ADP1/online` and `qcom-battmgr-ac/online` track power correctly. Verify `BAT1` capacity/status and Qualcomm status/temperature still read, Type-C/dock and audio still work. Stop and roll back on missing/stale safety or power indications. The marker proves what Linux requested, not what firmware accepted or remembered.
- Gen 23 awake power gate (Dec 6, boot `1ff0b028…`): the stock module is absent and the experimental module is bound; at 14:04:35 it logged the skipped subscription. Owner's one AC disconnect/reconnect kept the dock in place. At 14:13:51 both SAM and Qualcomm reported offline, and at 14:14:20 both reported online; both battery statuses became `Charging` one second later. Temperature stayed readable (31.4 °C); both capacities updated, retaining the known SAM/Qualcomm discrepancy. These are readings, not direct measurements of pack drain. DP-2 was connected afterward, the protected playback graph and MicArray were present, no failed user units, and no suspend happened (`0/0`). This passes the awake power-readout and dock check, not an audible listening or suspend test. Private samples: `~/.local/state/denali-sleep/battmgr-compare.xN6U9y8k/ac-edges.jsonl`. The separate ZFS ordering comparison (`flakes` `04745bc`) was built and passed generated-unit verification but was not deployed, and is not a prerequisite for the wake trial.
- Only after passing that gate, compare a normal owner-initiated sleep on the same AC/dock setup. The outcome is **stays asleep until the owner wakes it**, not absence of a battery log. An early return under B means skipping Linux's subscription did not solve it: roll back; don't request another identical night or disable the shared mailbox. A single normal night is encouraging, not proof that the firmware bug is fixed or that `0x81` specifically caused it. Rollback is the retained stock generation, then remove the experiment import and return to the normal lock; no change to encryption or storage.

### December 7: subscription comparison did not prevent the early return

The owner initiated a normal overnight sleep on AC with the dock and DP-2 connected. The observed boot (`5bcf3486…`, kernel `7.4.0-rc4-Surface`) had the replacement module bound (`11A863E6D23B80FE2B31FA8`), no stock module, and the current-boot service-up message **not requesting battery push notifications**. At 23:12 CST the lid was open, `s2idle [deep]`, `pm_test=[none]`, counters `0/0`.

At **03:42:07 CST** the same-boot observer recorded a single return after **16,021.641 s** of measured sleep (4 h 27 min 1.641 s); success/fail became **1/0**. The lid was still closed, on external power, docked, DP-2 connected; `pm_wakeup_irq` had no data. The current-boot journal confirms `PM: suspend entry (deep)` at **23:15:03**, `PM: suspend exit` at **03:42:07**, and `Lid opened` at **08:07:08**, about 4 h 25 min after resume. The `Lid closed` message was delivered at resume; it does not timestamp the owner's physical lid closure. The owner reported early wake and a red flash. These are two observations, not evidence of a common cause. A touch A1 timeout at 03:42 waited for OLED enable; at 08:07:09 retry 2/3 ran, and at 08:07:17 the first valid HEAT frame arrived. This is touch recovery, not a diagnosis of the red flash. The kernel journal also contains a PCIe L2-entry timeout and Wi-Fi allocation fallback around the PM boundary; neither identifies the wake source or the cause of the flash. The userspace clock/counter trace did not sample IRQ delivery or battery notification subtypes. In particular, the `0x81` seen on Gen 22 is **not** a measurement from this night. The monitor was stopped after readback; private records: `~/.local/state/denali-sleep/battery-B-bedtime.QLcSYiZt/morning.k2sbelXV/`.

**Decision:** omitting Linux's `0x04` request was not sufficient; retire this trial rather than repeat it or mask the shared mailbox. Use the current stock-client mainline configuration for rollback (preserves Steam, thermal guard and RT scheduling), not the old Gen 22 system. No in-place driver swap. Pursue independent wake-cause evidence, not an inference from the first post-resume interrupt.

### After B: check the firmware side before changing wake policy

The owner localized the transient **red flash to the internal OLED at lid-open/first light**. DP-2 is a headless Sunshine output, not a second physical screen on which a flash could be observed. Do not label it unaffected or treat its `connected` status as evidence of who woke the machine. The primary fault remains the 03:42 resume, long before lid-open.

`fstrim.timer` ran at 03:42:07, but its actual `WakeSystem=no` (as for all five loaded system and two user timers); `rtc0` has no `wakealarm`. That timing is consistent with catch-up, not evidence that fstrim woke the platform. Do not disable trim. One *different* evidence source is the live, normally unbound ADSP RPMSG service `PMIC_LOGS_ADSP_APPS`, distinct from `PMIC_RTR_ADSP_APPS`. Pinned `drivers/soc/qcom/pmic_pdcharger_ulog.c` sends the upstream charger-log GET request, up to 8192 bytes, traces newline-delimited firmware messages and schedules another read one second after a reply. It does not issue its defined SET-properties command. The driver deliberately doesn't autoload. Module and endpoint are present on the running system; retention across hours, firmware timestamps, and availability of a wake reason are **not** implied.

`scripts/denali-pd-log-snapshot.sh --awake` makes an attended, bounded capture on AC with the stock debug reader, not a sleep hook. Use a hash-checked immutable script, a transient root unit with a runtime cap, and redirect stdout to a private file. It refuses an existing module/bound endpoint, registers only the ChargerPD event in a new trace instance before probe, then removes that instance, unloads only the module it loaded, and verifies endpoint release and unchanged sleep counters. Never leave the one-second poller active overnight. First check if the firmware actually returns useful PD/charger records and whether their *own* time base spans the return. Linux's timestamp on a newly requested page is the **read** time. A verified contract loss/reconnect **before** a wake would justify isolating the power source while preserving AC and the headless output; messages about normal initialization **after** resume, or no retained history, would not. This is not a fix and does not require another unchanged overnight run.

**Power topology, confirmed by the owner:** the original Microsoft charger supplies power through the magnetic **Surface Connect** port, not USB-C or a PD dock. An awake readback agreed: `ADP1=1`, Qualcomm AC `1`, Qualcomm USB `0`, both UCSI sources `0`. These are current values, not a record of uninterrupted supply in `deep`. Do not pursue USB-C charger negotiation or disconnect the Sunshine output as the next power-input test. In the pinned `drivers/power/supply/surface_charger.c`, SAM adapter event `0x17` causes a fresh EC power-source query; the driver reports a supply change only if the sampled state changed. This is not a timestamped history of magnetic-input edges. The archived kernel/logind excerpt contains no explicit AC disconnect/reconnect across entry/return; a short edge that ended before Linux sampled it is neither proved nor excluded. [Microsoft Wake-on-Power](https://learn.microsoft.com/en-us/surface/wake-on-power-for-surface) documents startup on *reconnection* and a shutdown test, not a four-hour Linux `deep` timer. Do not change UEFI, charging thresholds or wake masks based on this topology.

### Next decision: can a real Surface Connect power edge wake this `deep`?

Treat the machine as a test host; do not ask for an eighth unchanged night. Return the failed comparator to the already built stock-client configuration (`flakes` `f5b150f`), preserving the newer Steam, thermal, audio and touch stack and the Gen 29 UKI. A successful switch alone is not driver rollback: after an owner-controlled reboot, check stock `qcom_battmgr` bound, srcversion `90F22856CF4BF54740460C6`, no comparator/blacklist, actual `deep` and `pm_test=[none]`. Do not unload/reload a live battery driver.

The earlier unplug/replug qualified *awake readings*, not a wake from sleep. Queue this as **S1, one owner-attended evening intervention** on the stock boot. Timing and the independent drain track are maintained in the [long-sleep work plan](denali-long-sleep-plan.md); do not schedule even a short cycle without the owner:

1. Preserve the boot ID, suspend counters, lid/dock state, both AC readings, owner-wake method and a Mac–Surface wall-clock comparison. Keep the same charger, dummy head, peripherals and normal FullIO pre-suspend gate. Owner initiates ordinary suspend and closes the lid. No timer, SSH polling, IRQ mask change or resuspend loop.
2. Once settled, change only the magnetic connector. On the separate Mac note the time of **disconnect**, leave it out for at least 30 seconds, then separately note **reconnect**. Do not touch the lid or keyboard in that window. After a further interval, record the time and method of the owner's deliberate recovery, if needed. Prefer observing the actual power/PM events afterward; an LED change or a missing SSH response is not proof of sleep.
3. Require a journal-confirmed `PM: suspend entry (deep)` before either edge, the same boot and a new suspend success, and compare the recorded return to both edges and to the later deliberate wake. If entry was refused, timing is ambiguous, or resume preceded the edges, mark the edge test inconclusive. If it returns at an edge, that demonstrates a possible wake route on this setup, **not** that an unobserved overnight disconnect happened. Investigate source stability and firmware policy before proposing a narrow change. If it stays in `deep` through both edges until the owner wakes it, deprioritize a *simple* adapter reconnection as the explanation; do not alter charging policy. Neither outcome qualifies the machine for daily use until normal long AC sleep and recovery pass.

### Why the failures look like a 04:00 wake

Across the seven AC returns (Dec 1–7), elapsed sleep spans approximately **4 h 16 min to 5 h 27 min** (median about 5 h 05 min), not a fixed timeout. Six entries were between 22:09 and 23:22. The discriminating night is Dec 6: **02:26 → 07:31**, asleep through 04:00. Together with [the first four nights and the older battery-only control](denali-power-touch-no-reboot.md#cross-night-comparison-and-daytime-discriminators-2026-12-04-no-new-suspend), this favors an elapsed-time or evolving power-state condition on AC over an unconditional daily 04:00 alarm. Different software generations and limited battery controls preclude identifying a specific timer, EC, or charger transition from the timestamps alone.

Dec 7 daytime ChargerPD check: the private capture `~/.local/state/denali-sleep/pd-log-daytime.Qoalx2fn/` contains a trace header with **0 entries written**, exit `1`; the module was no longer loaded, the endpoint unbound, and sleep counts remained `1/0`. This supplied **no firmware history** for the 03:42 return. It is not evidence that power was stable throughout sleep or that a PD event did occur.

Read the two traces together: if a different identifiable IRQ appears
before the LPASS route, take that path to source rather than treating
`0x81` as the trigger. If the LPASS route is first and carries `0x81`
before secondary CPUs resume, it is an earlier lead, not a reason to
mask a shared controller. If nothing is attributable, list the visibility
limit; do not request another identical night or call normal duration a
fix after one run. The lid observation, physical touch check, and any red
flash stay separate from IRQ attribution.

Do not equate the first Linux IRQ with the latched platform reason. An
LPASS message can be queued behind a different actual wake. If the
hardware offers no cause latch, a future targeted intervention must be
supported by a firmware contract or a matched comparison; do not drop
`0x81` in the callback (too late for `deep`), disable a shared IRQ or
invent values for `BATTMGR_REQUEST_NOTIFICATION`. Its published Linux
caller passes zeroed filter fields during service setup; that does not
specify a safe per-notification mask. A downstream Qualcomm Android
`battery_chg_notify_disable()` uses opcode `0x05` to turn off notifications
as a group on a different client variant. It is not a selective `0x81`
mask, does not establish Denali firmware support, and is not a safe
substitute. An old battery-only negative
control is a lead, not an accepted fix or a reason to require overnight
battery operation with the observed drain.
