# Denali: bounded touch recovery on internal OLED enable

**Status (2026-12-04):** built, not activated or accepted. Scope: non-5G
Denali OLED, hardware pin `dd678af`, host `flakes` `b6083eb`, kernel
`7.4.0-rc4-Surface`. This addresses lost touch after a resume, **not** the
source of the unwanted resume. No new suspend, reboot or device rebind was
used to develop or qualify the build.

The Gen 11 short and overnight cases both received a controller reset
notification after warm ON. Only the overnight return was still closed;
three post-reset attempts missed the first A1 reply and exhausted the
budget before lid-open. That is evidence of a missing recovery opportunity,
not proof that the OLED caused the missing reply. The driver already has
one serialized hardware initialization sequence. Do not bypass the A1/A0
handshake, add a fourth attempt, replay individual commands or assert
that a successful ON means input is working.

## What changes

Only the opt-in `touchscreen.native.panelRecovery` pair is selected. The
DT derivative adds the internal DP-AUX panel phandle to the HID-SPI node
and checks that deleting it restores the base tree, including the existing
power/thermal adaptations. The diagnostic touch module registers a DRM
panel follower. Cold boot and unrelated errors retain their existing policy.
Between resume and the first accepted HEAT frame, **if** an existing,
non-fatal retry is due specifically to a timeout waiting for A1 response
number zero, the worker checks whether the internal OLED is enabled. While
off, it keeps the retry pending with no polling; on enable it queues the
same worker with the normal delay. It rechecks panel state at dispatch.
The follower does not issue SPI transactions, enable the display or change
its wake policy. Suspend/remove clear pending work; the three-attempt
budget still applies. The panel may change during a transaction and its
DRM enabled state does not itself guarantee that touch firmware is ready.

## Reproduce the build without putting the machine to sleep

On the normal native AArch64 checkouts at the versions above:

```
cd ~/Repos/surface.nix
nix build --max-jobs 1 --cores 4 --no-link .#denali-touch-panel-retry .#checks.aarch64-linux.denali-panel-retry
cd ~/Repos/flakes
nix build --max-jobs 1 --cores 4 --no-link .#nixosConfigurations.surface.config.system.build.toplevel .#checks.aarch64-linux.surface-boundaries
```

The module source is `geocausa/SP11X1e-touchscreen` at `1cb0ce2`, followed
by the locked regulator, transport, A1 diagnostic and panel-retry changes.
The state-machine checks exercise closed/open ordering, panel reblanking
between queue and dispatch, duplicate enables, boot/unrelated retries,
and cancellation across suspend/removal. They do not emulate the controller.
The staged system has store-path hash `6fcgggfw3a6k0jq8jq5a75w98mp685d7`; module srcversion `14CC1D320746866E0B22AEC`, compressed module
SHA-256 `488db7d605989eb3ea39b0527410442ce351f678b5963aa7677827fbe497ddbd`,
OLED DTB SHA-256 `60cfe536c353c3cf465f8c23368f8d5d390709521ffa61460b7fafc03bb576f4`.
Kernel, EFI kernel image, stub, `etc`, `sw` and `systemd` resolve to the
same store paths as the active Gen 13. Staging does not install a private
UKI, select a generation or change the module loaded in the Gen 11 boot.

## Deployment and acceptance boundary

Only when the owner is available for boot/unlock and the normal generation
and rescue preflight passes: use the usual `sudo nixos-rebuild switch
--flake .#surface` in `~/Repos/flakes`, verify the generated UKI and
retained rollback, then reboot and verify the loaded srcversion and cold
touch. No short sleep is required. During a normal long-use cycle, success
means staying asleep until wanted **and** receiving new touch frames and
working finger input on return. Check both independently. The kernel logs
`waiting for OLED enable` and `dispatching post-resume A1 retry with OLED
enabled` distinguish the candidate path; if recovery already succeeds
without it, that is not proof the gate was responsible. If a gated retry
still times out with the panel enabled, do not expand the retry limit.

For premature wake, the prior GLINK battery activation was observed after
platform return. Pinned `qcom-ipcc.c` handles its parent interrupt with
`IRQF_NO_SUSPEND`; `qcom_glink_smem.c` also requests its IRQ with that
flag. `qcom_ipcc_pm_resume()` can report a *still pending* client and
signal at `resume_noirq`. A pending signal or battery notification can
help narrow the path, not establish what originally woke firmware. Do
not disable the mailbox/charger, re-suspend a closed-lid resume in a
loop, or run an unattended sleep experiment without a proven independent
wake and reconnection mechanism.
