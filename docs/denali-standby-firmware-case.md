# Denali OLED standby: firmware diagnostic case

This is a local, sanitized handoff for kernel/firmware diagnosis, not a filed upstream issue or a completed standby qualification. See [full evidence and capture limits](denali-power-touch-no-reboot.md).

## Reproducer and measured delta

Surface Pro 11 OLED, X1E80100 rev 2.1, UEFI `175.449.235`, kernel `7.4.0-rc4-surface-next-20261124` (Next24 `3dd8c790a7b7027abdd568e36db5e82ffaea7c77`), EL1 with the architectural virtual timer and PSCI OSI. The booted ordinary OLED DTB SHA-256 is `2330561795a2a9a27a88a7327643d4fe4479f0403262c98723cf224e16749a31`. `clk_ignore_unused` and `pd_ignore_unused` were retained. The ADSP file and its DTB match the published unified13 reference; CDSP was offline. No changes to PDC masks, clocks, rails or firmware were made to produce the pair.

Use the one-cycle collectors in this repo, root in an attended TTY. Record same-boot snapshots, actual sleep mode, power source/device conditions and the deliberate power-key wake; an unchanged duration from the `boot` trace clock over a `deep` syscore interval is not an OS-sleep measurement. Let the FullIO holder close normally, leave protection active, and restore it only via the normal keeper policy. On AC with internal display and key retained:

- `sudo bash scripts/denali-fullio-holder-s2idle.sh NEW_DIR --psci-system` starts one safeguarded holder-off `s2idle` and restores the selector. Actual: 140.923 s, IRQ 219, one SS3 `0x0200c354` entry/exit pair; CXSD/AOSD/DDR counts and ticks unchanged, all four detail DDR bins unchanged. APSS added ~0.130 s across the sample, not sustained residency. Separately in a battery capture, CPU10's matching SS3 call had a directly observed `psci_cpu_suspend_enter()` return of 0 after 118.832 s, with the same zero aggregate deltas and unchanged APSS.
- `sudo bash scripts/denali-suspend-trace.sh deep NEW_DIR --request-after-auth` uses the deployed FullIO systemd coordination. Actual: 156.913 s, IRQ 219, `SYSTEM_SUSPEND` wrapper returned 0; APSS added ~156.906 s; DDR gained +1,707 entries and +2,775,872,317 ticks; CXSD/AOSD stayed zero. Detail DDR entries `0xd4` and `0xd0` both advanced. Their summed detail tick delta equals the interval between firmware DDR exit timestamps, not the current host sample or OS-suspend duration.

Raw data stay on the Surface (`/tmp/denali-ddr-s2idle-bb24c6a`, `/tmp/denali-s2idle-psci-0895e18`, `/tmp/denali-ddr-deep-positive`). The observed results are not proof of an electrical state or a particular firmware voter.

## Suggested maintainer questions

1. Does this UEFI/board's AOP publish a supported indication of the last failed CXSD/AOSD admission or an owner-attributed final voltage/clock/resource vote? Upstream `qcom_stats` has no such field and the Linux `apps_rsc` trace is not the final arbiter.
2. In this EL1/OSI configuration, which APSS firmware record should track Hamoa's retention-style SS3 request? Its wrapper returns successfully, but the recorded APSS interval differs strongly from `SYSTEM_SUSPEND`.
3. Is there a documented per-client observation or reversible, board-specific comparator for the residual LPASS/AOSS activity? The two host Q6PRM release calls succeeded; the `deep` entry's final sampled `apps_rsc` BCM sleep programming was all zero/invalid; GPU idle waits succeeded without force-off in the separate `s2idle` trace. The recurring ADSP entries are SMEM accounting, not app-processor interrupts or a PLD attribution. Do not enable a guessed firmware message based on count alone.

## AOSS telemetry boundary

Pinned `qcom_aoss.c` trace events record host QMP send and return; they are not a readback of AOP arbitration. The live QMP clients in DT are ADSP, CDSP and GMU. In pinned `qcom_q6v5.c`, `load_state` changes at remoteproc prepare/unprepare (start/stop), not at normal system suspend; it is not a supported command to claim a running ADSP is unloaded. Likewise, the `prevent_*` debugfs entries have write-only mode and are overrides, not diagnostics. The live DT has 59 direct QDSS clock specifiers referencing AOSS, but `CONFIG_CORESIGHT` is unset and no CoreSight devices are listed in sysfs on this boot. This narrows a Linux CoreSight consumer hypothesis without proving QDSS physically off or sending a QMP message. Fresh official tag checks still found `v7.4-rc4` and `next-20261127`; no kernel rebuild or upstream merge claimed.

## Open acceptance gates

- Sustained, intentional OS sleep/wake passed for both modes; short protected acoustic duplex was observed after both modes. Basic touch and Type Cover input were physically exercised after `s2idle`. Bluetooth controller can scan, but there was no paired peer and no separate HHKB in the observed session.
- SoC residency is **not accepted**: CXSD/AOSD remain zero; `s2idle` still lacks demonstrated DDR residency. The 36-minute battery `deep` survey and 30-minute panel-off awake control are baselines, not a matched two-hour standby qualification. No soak, thermal validation or experimental firmware activation is implied.
