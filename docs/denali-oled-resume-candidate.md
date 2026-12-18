# Denali: bounded touch recovery on internal OLED enable

**Status (2026-12-05):** deployed with host `flakes` `a1b7a0c`. The owner
confirmed working finger touch after the first overnight Gen 15 cycle, but
reported an early wake and a red flash. At 03:18:17 local time the observer
recorded a return after 15,351.646 s suspended with the lid closed, on AC
and with DP-2 connected. This is not an uninterrupted 18-hour sleep pass.

Original staged build: non-5G Denali OLED, hardware pin `dd678af`, host `flakes` `b6083eb`, kernel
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

## Gen 52 observation (2026-12-16, internal panel only)

The owner reported normal operation and **no visible red flash** on the
power-key wake after [39 min 32 s on battery](denali-platform-qualification.md#12-月-16-日晚裸机筛查).
The internal OLED was connected and enabled at all five samples. DP-1 and
DP-2 were disconnected; neither a dummy plug nor an external display was
present. **The red-flash issue remains open.** This was neither a test of
the earlier external-output path nor a reason to credit the touch retry.
For a future authorized observation, distinguish a connected DP sink from
an active one, note whether the internal panel was lit, and record the
owner's first visible frame separately from DRM state and input readiness.

The [11-cycle kernel replay](denali-resume-timeline.md#触控窗口) now
retains exact touch messages for up to 90 s. It separates A1 reply timeouts,
waiting for OLED enable, actual retry dispatch, feature 05 timeouts,
controller initialization and first valid HEAT. In two older internal-only
cases the final A1 failure preceded the logged lid opening. Neither the
DRM follower nor that journal ordering proves physical lid position. Keep
the current retry limit and cold recovery; this replay does not change input.
The [separate worker and lid checks](denali-touch-retry.md) distinguish
a possible duplicate dispatch from exhausting the budget while closed.
Both old internal-only cycles used the retained-mode configuration, not
today's OFF setting. Neither check is installed.

## Gen 55 DP-2 night

On [December 17–18](denali-platform-qualification.md#gen-55-外屏电池夜),
the session was locked before the command-initiated suspend. Both eDP-1
and DP-2 were enabled in all five samples, including the first minute
after resume. In the completed journal window from 60 s before entry
to 90 s after exit the only selected display event was Niri's unlock
message at +4.096 s. No selected lid edge or output reconstruction.
Closing and reopening a cover while the OS is asleep need not leave
two observable edges. These records cannot establish the physical
posture, who unlocked, what was visible, or whether a red frame appeared.

The same Niri instance logged eDP removal and DP-2 placement at +159.812 s,
**outside** that window. A later check found eDP connected but disabled,
DP-2 enabled and logind reporting the lid open. Do not attribute this
later change to suspend. One OFF acknowledgement and a G6 initialization
message were present, but the later snapshot still showed
`awaiting_ready_heat=1`. The battery observer’s `touch_ready` checks only
`mode_enabled=1`. The driver waits for a structurally valid, demand-driven
Heat frame before clearing this flag. This is neither a verified post-wake
finger sample nor a reason to reset the controller.

## Awake lid controls on Gen 55

**December 17, 2026: system sleep is not necessary to reproduce the red
flash.** With AC, DP-2 and the [dark software-cursor trial](#cursor-crossing-while-awake)
retained, the owner reported repeatable red on opening after locking, no
other problem. The first opening was unlocked; the next two followed
`Win+L`. This is an owner observation for each condition, not a count of
frames. No power key, sleep observer, new tracing, display probe or mode
request was needed. All three effective logind lid actions were `ignore`.

The two read-only snapshots bracketed 314.957 s awake. Success/fail stayed
`0/0`, the BOOTTIME minus MONOTONIC difference changed by only −1 µs
(separate reads), and there were no kernel suspend edges. For the completed
window, filter existing records from this boot with `collect()` and
`classify()` in [the journal reader](../scripts/denali-display-journal.py),
not `--cycle` with invented PM timestamps. Require one Niri identity,
ordered journal times and corresponding logind close/open pairs. Times in
the table are journal MONOTONIC, relative to **each Niri lid-open**; a dash
means no such event in that interval.

| Condition | Niri closed duration (s) | Lock request (s) | eDP connecting (ms) | eDP placed (ms) | Unlock (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Desktop | 2.825 | — | +0.270 | +1.581 | — |
| Lock 1 | 17.514 | −19.332 | +0.000 | +10.218 | +3.888 |
| Lock 2 | 53.151 | −55.213 | +0.000 | +4.381 | +2.852 |

Each close logged eDP disconnecting and DP-2 placement. Each open logged
eDP connecting and placement of both outputs. The paired logind durations
were 2.826, 17.516 and 53.150 s. Both endpoints had the same 120/60 Hz
modes, two XR24 primary planes and no Niri restart. G6 Touch stayed ready,
HEAT and output frames both advanced by 289, with no new panel reset,
transport/protocol error or failed recovery. No input or screen contents
were recorded. Neither the placements nor a missing independent cursor
plane in those snapshots identify the first frame presented.

**Follow-up, same boot and Niri process.** The owner clarified that with
DP-2 removed **the OLED stayed lit under the cover**, with no red flash
on opening. With DP-2 present the panel went dark on closing; reopening
flashed when locked, not when unlocked. The order matters: there were
three further openings. “DP-2 absent” below means between the Niri
disconnecting and connecting messages, not an electrical measurement.

| Sequence | DP-2 in Niri | Closed (s) | Lock request (s) | eDP disconnect / connect | eDP placed (ms) | Unlock (s) |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| 4 | absent | 31.067 | −32.935 | neither logged | — | +2.484 |
| 5 | present | 96.836 | — | both logged | +1.579 | — |
| 6 | present again | 51.511 | −55.092 | both logged | +1.208 | +20.579 |

DP-2 disconnected before the fourth lock request and reconnected **after**
its unlock. It disconnected again for 3.252 s after opening 5, but was
already back 3.829 s before the lock request for 6. Opening 4 was **not**
a screen-off/on control. Rebuilding eDP alone is insufficient: it also
happened in the long unlocked control without a reported flash. The
leading candidate is the interval between locked output creation and
the new locker surface becoming presentable, not proof of a specific
frame or of external DP being universally necessary.

Success/fail remained 0/0 with no PM edges. The display layout did change:
DP-2 moved from the right of eDP-1 to its left, with unchanged modes and
scales. Account for the actual edge on later pointer and streaming checks.
Keep these observations separate from overnight energy measurements.

### Last-output blanking is a separate requirement

In 26.04, `set_lid_closed()` recomputes configuration. The TTY backend's
`should_disable_laptop_panels()` requires an external connector. With no
external display and the daily logind policy, neither Niri nor logind
would blank the last panel. Leaving it lit is not a fix for red.

Surface host `flakes` `c368c02` binds the two lid edges, not tablet mode.
Only for a sole eDP-1, request Niri DPMS without deleting the output or
its lock surface. Keep the normal dual-output path. This is not a new
sleep or lock policy. The single-panel power cycle is a useful control
for the flash: compare **real blanking without removing eDP** against
removal and re-addition while locked. Require a visible check, panel
status, still-locked session, and unchanged PM counters. Acceptance of a
DPMS request alone does not establish that the OLED switched off.

Both generated themes passed validation and the native host check. On
the installed Gen 55, an equivalent dark configuration containing only
the new switch bindings over the cursor trial was hot-loaded with no
Niri restart. This is not a generation switch. Record this override
separately for subsequent battery work.

**Attended DPMS control, same evening.** With just the HDMI dummy
removed, DP-2 disappeared but returned **3.271 s** later. At the next
lid close, logind still reported docked, eDP had no CRTC, DP-2 remained
enabled with an active CRTC, and the new helper had no pending restore.
The physical dummy is not a reliable indication of the logical output
set. No inference about the adapter's EDID, power or HPD signaling.
This is not a Sunshine client test.

With the dock itself removed and AC retained, both external connectors
were disconnected. Two subsequent lock / close / open sequences lasted
31.747 and 642.564 s from close to open. Neither logged eDP removal or
addition. At +14.504 s into the **first** closure:

- logind lid closed, not docked, locker present, restore marker present;
- eDP connected, disabled, DPMS Off; no assigned CRTC, all four CRTCs
  inactive; Niri still had the sole logical eDP-1 at 2880×1920 / 120 Hz.

The later snapshot after the **second** opening showed no pending restore,
DPMS On, eDP enabled on an active CRTC and the same logical mode. The
journal unlock lines followed the openings by 2.643 and 3.061 s. Across
the whole control there were no PM edges, PM counts stayed 0/0, and
Niri did not restart. The owner reported **no red flash**. Do not count
this as two separate visual confirmations or infer automatic relighting,
authentication method or power savings from the last snapshot. This
strengthens the locked-output reconstruction hypothesis, but changing the
topology also changes the path. Dual-output red flash remains open.

## Locked output reconnection

**What was observed.** On December 16, 2026, the [read-only projection](../scripts/denali-display-journal.py)
was cross-checked against an independent allowlist for 11 existing deep
cycles across four boots. Times below are journal MONOTONIC seconds
relative to the paired kernel PM exit; they exclude time asleep. Negative
times do not say how long the lid stayed closed. Placement is not a frame.

| Case | Niri lock request | eDP disconnecting | Niri lid open / eDP connecting | eDP placed | Unlock |
| --- | ---: | ---: | ---: | ---: | ---: |
| S1, flash | −8.231 | +0.002 | +60.266 | +60.267 | +67.641 |
| W1, flash | −8.384 | +0.020 | +30.451 | +30.453 | +34.517 |
| S3, flash | −8.304 | +0.001, +1.076 | +0.160, +1.231 | +0.161, +1.232 | +4.407 |
| Internal only, no flash | −8.153 | — | +8.181 / — | — | — |
| Internal only, no flash | −8.325 | — | +33.007 / — | — | +35.292 |

All three flash cases retained DP-2 placement during internal panel removal.
S3's two Niri sequences need not represent two physical lid cycles. The
internal-only controls share the S1/W1 boot. In the second, DP-2 was added
**after** unlock. The two ACWake nights show eDP disconnecting well *after*
unlock, not a pre-unlock reconnect. Neither short ACWake control, nor the
two Gen 52 samples, showed this pre-unlock reconstruction in the retained
window. The Gen 52 bare sample has a lock request but no unlock in-window.
A dash means no matching event, not proof of absence. Earlier December
2/3 lid windows lack the required kernel PM pair and are not counted.

Reproduce **after** a completed, attended measurement:

```sh
sudo -n python3 -IB scripts/denali-display-journal.py --cycle /path/to/completed.jsonl
nix build --no-link -L --max-jobs 1 --cores 2 .#checks.aarch64-linux.denali-battery-cycle
nix build --no-link -L --max-jobs 1 --cores 2 .#checks.aarch64-linux.denali-niri-lock-scene
```

For historical journals without JSONL, use `--archived BOOT_UUID EXIT_SECOND`
with an ISO whole second and explicit UTC offset. Only selection uses
realtime. Exact JSONL entry/exit matching is preferable. The window runs
from 60 s before entry to 90 s after exit, clipped at neighboring PM
midpoints, with a single Niri identity. systemd 262.2 emits ANSI-laden
stdout as byte arrays; parse bounded ASCII, not arbitrary payloads. Keep
the reduced timestamps and receipt hashes private. No input, screen,
client titles, EDID or live compositor connection are needed.

**Mechanism reproduced, not a physical diagnosis.** In
[Niri 26.04](https://github.com/YaLTeR/niri/blob/8ed0da44d974c32c6877d2f4630c314da0717ecb/src/niri.rs),
[waiting for lock surfaces](https://github.com/YaLTeR/niri/commit/4f16be9e4d3b13925f5fb5368f4e24cba50227c6)
covers the initial lock. That commit is from 2025-03-13, before v25.05, so it
is already in 26.04; it does not cover an output added to a session that is
already locked. A new output in an already locked session starts
without a lock surface. The [TTY backend](https://github.com/YaLTeR/niri/blob/8ed0da44d974c32c6877d2f4630c314da0717ecb/src/backend/tty.rs)
can remove an internal output on lid close with an external CRTC present.
The new output has to be published, bound, configured and painted by
the locker. This also applies to a dummy DP sink.

The [private fixture](../tests/denali-niri-lock.rs) ran on native AArch64 at
`5b06739` with [locked sources and software EGL](../pkgs/denali-niri-lock-check.nix).
Initial lock waited for both surfaces. The surviving output kept its
locker. With one server redraw before client binding, the replacement
scene contained only opaque RGBA **(0.3, 0.1, 0.1, 1)**. A configure alone
still left only that background. After the client's first commit the
locker was present, and normal unlock succeeded. Status file SHA-256
`1bc35449cfc3a4ea5455f1734ad8d91ae059cb356d9d6ec6291ad36e0447e21b`.
The run also emitted Fontconfig setup errors and an upstream unused-import
warning. It tests the scene list, not text, pixels or presentation.

**Two more cases now run in the same check (2026-12-17).**

- *Relock after unlock*: two full lock cycles on the same client. Both must
  wait for the surfaces, reach `Locked`, render the locker and return to
  `Unlocked`. This catches a stale confirmation or a leaked deadline token
  from the first cycle.
- *Deadline expiry*: a lock requested but never confirmed by a locker must
  still fire niri's one-second deadline, move through `Locking`, and reach
  `Locked` on the following render pass, with every output rendering only
  the dark-red background. This is a possible scene when the locker is late,
  not evidence that the deadline fired or that a panel displayed it.

Two further cases were tried and dropped as protocol-hostile rather than
product bugs: destroying a lock surface before it commits, and destroying the
lock object to model a dead locker. Both make the fixture's Wayland client
hit a protocol error (`ext_session_lock_v1` object), because the server
expects a specific destroy ordering. They are not expressible through the
test client and were removed rather than weakened.

All three cases pass natively at `7a46c1f`: the check's `result` file carries
`replug_during_confirmed_lock ... ok`, `relock_after_unlock ... ok` and
`lock_deadline_expires_to_fallback ... ok`, and `tests` lists the three
names.

**Two post-26.04 upstream fixes touch exactly this path, and neither is in
our release.** Our niri is the `v26.04` tag (2026-04-25). Two later commits
change the code that produces the dark-red fallback:

| Commit | Date | Subject |
| --- | --- | --- |
| [`6072f67d9f`](https://github.com/YaLTeR/niri/commit/6072f67d9f) | 2026-11-21 | solid_color: Set UnderlyingStorage to enable direct scanout |
| [`6b23973db6`](https://github.com/YaLTeR/niri/commit/6b23973db6) | 2026-12-11 | Clear primary scanout output if surface not presented |

Checked directly in the pinned source: our
`src/render_helpers/solid_color.rs` still returns `None` from
`underlying_storage()`, and `src/niri.rs` contains neither the
"Clear the output if the surface wasn't presented" block nor any
`primary_scanout_output = PrimaryScanoutOutput::default()`. So the locked
fallback we reproduced is the pre-fix path.

These two are **unreleased**: no niri tag after `v26.04` exists, and both sit
in `master` alongside a Smithay upgrade (`ee50accd57`) that they depend on
for SolidColor scanout. That makes a 26.04 backport a dependency change, not
a small patch. They are therefore a candidate for the **next niri release**,
not something to splice into the daily compositor now. There is also no
claim here that they fix the observed flash. Comparing the two sources
directly, the fallback is **identical in `master`**: both versions create the
output state with `lock_surface: None`, both define
`CLEAR_COLOR_LOCKED` as `[0.3, 0.1, 0.1, 1.]`, and both push
`SolidColorRenderElement::from_buffer(&state.lock_color_buffer, …, Kind::Unspecified)`
and then `return` when the locked render has no lock surface. Only
`underlying_storage()` differs, from `None` to
`Some(UnderlyingStorage::SolidColor(self.color))`.

That change is an optimisation, not a behavioural fix: it lets the renderer
scan a solid colour out directly instead of compositing it. Whether that
alters the transition on freedreno is untested, and it cannot change the
fact that a new output in a locked session has no lock surface and therefore
gets the dark-red background. So the next niri release should **not** be
expected to remove the fallback by itself. Reproducing the fixture against
`master` would only show whether the scene list differs, and it has not been
run; the source comparison above already shows the scene list does not.

### First pixels on a private GLES target (2026-12-18)

The older scene-list test is superseded by the two-variant check at
`surface.nix` `c0af5e3`, also built on the Surface from the locked input in
`flakes` `124c585`. Both native AArch64 builds passed seven exact tests per
variant. `tests` lists the cases; `result` and `bounded/result` each have
SHA-256 `d900df1e4f50941dfa766774f19d998c669c511e6992ab07dd65085669d91d4d`.
The three output files match across the two builds, and neither output
references a runnable compositor in the store. The lock update leaves the
evaluated Surface system, kernel and daily Niri unchanged. Reproduce with
the check above on AC while awake, or in `flakes` with its locked input:

```sh
nix build --impure --no-link -L --max-jobs 1 --cores 2 --expr \
  '(builtins.getFlake (toString ./.)).inputs.surface.checks.aarch64-linux.denali-niri-lock-scene'
```

`add_output` calls `reposition_outputs`, which can queue a redraw;
`refresh_and_flush_clients` redraws before flushing the new global to the
client. The new fixture lets that redraw happen without requesting it itself.
On the original Niri, the fresh 2880×1920 eDP-1 target (scale 2) is uniformly
opaque dark red, including after configure and after attach/ACK without
commit. Committing the synthetic green ARGB buffer replaces the red. A
committed fully transparent buffer instead reveals red: a mapped surface
or its appearance in renderer bookkeeping is not proof that it covers the
background. DP-2 keeps the same locker surface and the session stays locked.
The fixture checks pixel readback and damage on separate targets per output
object, including no damage for an unchanged scene and full damage on the
color transitions. Focus changes may independently queue another redraw
before paint; that is not a locker commit.

The [check-only patch](../pkgs/patches/denali-niri-lock-replug-check.patch)
uses opaque black only on a new eDP-1 under a live, confirmed lock with a
mapped peer belonging to the same locker. It affects `RenderTarget::Output`
only and neither postpones redraw nor changes lock confirmation. The test
finds black instead of red until a mapped buffer or the one-second timer;
expiry alone redraws red, and a late opaque commit still paints correctly.
Socket shutdown, rather than an invalid Wayland destroy request, tests
locker death. The warning returns on death and remains for transparent
lockers, initial-lock timeout, no eligible peer and new external outputs.
Relock does not reuse the gap, and simulated Off/On of a retained sole
panel preserves its locker. The timer is not a bound on visible light.

The installed swaylock's pinned source and four package patches were checked
in order: output creation, configure, scale, role setup and damage scheduling
remain on the original paths. Its background renderer still paints a source
color before the wallpaper and attaches/damages before commit. This explains
why publishing and configuring an output need not supply a first buffer; the
fixture does not run swaylock, wallpaper or authentication. TTY rendering
uses Smithay's DRM compositor, where rendering, queueing, submission and
page-flip completion are separate. The private llvmpipe readback records
none of those hardware events and cannot identify the first physical OLED
frame or the duration of a flash. Niri main at `1c42182a` still contains the
same dark-red fallback and redraw-before-flush order; it was not run in
this comparison. No deployment or further flash reproduction was performed.

### A configuration lever exists, with a real cost

`should_disable_laptop_panels()` in `src/backend/tty.rs` only returns true
when **all** of these hold: the lid is closed, `debug.keep_laptop_panel_on_when_lid_is_closed`
is false, and some non-laptop connector is present in the DRM scanner. So
setting that flag makes niri keep eDP alive while the lid is closed, and the
output is then never torn down and never has to be reconstructed.

It is called from two places that matter here. The per-CRTC cleanup path
(around line 1081) disables panels that `should_disable` rejects. The other
is `on_output_config_changed()` (around line 2373): when the session is
inactive it only sets `update_output_config_on_resume`, and
`on_session_event()` re-runs `on_output_config_changed()` once the session
becomes active again (around line 722). A wake need not involve such a
session transition. Without an external connector in the scanner,
`should_disable_laptop_panels()` returns false. That rules out this specific
lid-removal path, not every possible cause of a visible flash.

This is the only lever found so far that removes the reconstruction cycle
**structurally** rather than trying to hide its first frame. It is not
enabled, for three reasons. It sits under `debug`, so upstream treats it as
a diagnostic and the option has existed since 0.1.10 without being promoted.
Keeping the panel enabled while the lid is closed means the OLED stays lit
for every headless session, which costs power and risks burn-in on the exact
display we are trying to qualify for battery life. And it diverges from the
laptop behaviour Windows and every other compositor use. Whether it is worth
it is an owner decision about the dummy-DP-2 Sunshine setup, not something
to switch on silently.

The scheduled server-first iteration is **one possible order**, not evidence
of the actual locker commit, DRM submission, completed scanout or emitted
light. A transient fallback need not mean locker death. Keep authenticated
unlock, the dead-locker warning and recovery; do not keep the lid-closed
OLED on, remove the lock or hide persistent errors to mask the flash. The
non-red cursor crossing flicker is separate.

## Cursor crossing while awake

2026-12-17, Gen 55 (`flakes` `48ac41c`), AC, Niri 26.04, both outputs
enabled. The owner still saw flicker moving from the dummy DP-2 to the
OLED. Niri's cached layout showed eDP-1 at (0,0), 2880×1920 at 120 Hz,
scale 2; DP-2 at (1440,0), 1920×1080 at 60 Hz, scale 1. Both normal, VRR
off. One DRM software-state snapshot showed a 512×512 linear AR24 plane
above the internal XR24 primary. It was absent in another **before**
the change. Snapshots cannot identify a particular bad frame.

In the same session, load the same dark configuration with only
`debug.disable-cursor-plane` enabled. In `src/backend/tty.rs` this removes
`ALLOW_CURSOR_PLANE_SCANOUT`, independently of the direct scanout and VRR
flags. Smithay `ff5fa7df392c` then declines `try_assign_cursor_plane()`.
Niri logged the reload without a service restart. Geometry and rates were
unchanged; a later snapshot showed only the two primaries. Asked to repeat
the crossing five times, the owner reported no more flicker. No captured
pixels, input events, mode change, suspend or reverse challenge. This is
an observed workaround, not proof of a DPU or compositor root cause.

The host-only change in `flakes` `cbbe0ccb36b967b67483dfbe588aa06793cec441`
uses `my.desktop.niri.extraConfig` for both themes. Reproduce the build
from that checkout with `nix build --no-link --max-jobs 1 --cores 2
.#checks.aarch64-linux.surface-boundaries`. Both validated configs matched
the Gen 55 comparison builds byte for byte; only the dark variant was
visually tested. SHA-256 of the generated KDL:

- dark: `43961c25f406dcbcc341a88319c7e6be731cab6da959b647a9bb43d0128994c9`
- light: `5877b6bea673699202aa0167450a6977cd54da6cf76afa565f764db5d87705f3`

The session reload does not change the installed generation. Record the
active variant for any battery comparison; the Gen 55 review code does
not identify transient compositor settings. Recheck both themes after
normal deployment. Compositing the pointer may cost redraws while moving;
no awake or sleep power effect was measured.

## A separate, verified defect: a lock can be released by a skipped redraw

Found 2026-12-17 while reading the resume path. This is **not** the red flash
and does not explain it, but it is a real defect in our pinned 26.04 and it
is in the same code that runs across a resume.

Our pinned `src/niri.rs` has, in the per-output render path:

```rust
if res != RenderResult::Skipped || !self.monitors_active {
    state.lock_render_state = if is_locked { Locked } else { Unlocked };
}

match mem::take(&mut self.lock_state) {
    LockState::Locking(confirmation) => {
        if state.lock_render_state == LockRenderState::Unlocked {
            // We needed to render a locked frame on this output but failed.
            self.unlock();          // <-- releases the lock
        }
```

`Tty::render()` returns `Skipped` early when `!device.drm.is_active()`, with
the source comment saying that this "hits any time we try to render while the
user had switched to a different VT". When that happens
`lock_render_state` keeps its **previous** value, so a `Locking` state that
observes a stale `Unlocked` calls `unlock()`.

`unlock()` clears `lock_surface` on every output and queues a redraw, so what
the user then sees is the **unlocked** scene. That is a lock released without
anyone asking for it, not the dark-red fallback.

Upstream fixed exactly this in
[`c80120646e21`](https://github.com/YaLTeR/niri/commit/c80120646e212c90d9caffa246cdf085a5c7e9de)
("Don't fail the lock when we couldn't redraw", 2026-11-27, after 26.04).
It only advances the `Locking` state machine when `lock_render_state` is
`Locked`, and it also lets a new lock replace a `Locking` client that has
died, because, quoting the commit, "we might get stuck in Locking(_) for a
while when the TTY is inactive".

The pinned `src/niri.rs:4652–4654` still has the conditional and call to
`self.unlock()` shown above.

What is **verified**: the VT-switch trigger is stated in the source comment
itself, and `PauseSession` in our tree calls `device.drm.pause()` without ever
setting `monitors_active = false`, so during a pause the guards disagree —
`Tty::render` returns `Skipped` while `monitors_active` is still true, which
is exactly the combination that leaves `lock_render_state` stale.

What is **not** verified: that a resume on this machine produces a
`PauseSession` at all. `PauseSession` is emitted by the session backend, not
by niri, and niri itself has no `PrepareForSleep` handling, so the suspend
case depends on smithay's logind session backend, which is not in the local
store to read. Treat the suspend path as a hypothesis and the VT-switch path
as established.

The existing [journal projection](#locked-output-reconnection) already
includes `unlocking session`. It marks entry into `unlock()`, not its
caller. A normal unlock can produce the same line, and the inactive-DRM
skip itself is silent. Timing or an unrelated service's PAM result cannot
establish an unintended unlock. There is no such incident confirmed here.

Keep the hypotheses separate: the locked fallback (`CLEAR_COLOR_LOCKED`)
can render dark red; an unintended unlock could show session content instead.
Neither the fallback nor that defect has been established as the source of
the observed flash.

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

## Gen 15 overnight evidence (Asia/Shanghai, December 4–5)

The kernel entered `deep` at 23:02:22, returned at 03:18:17; logind did
not report lid-open until 08:10:20. Only one sleep succeeded; none failed.
The trace retained 192/192 entries with no reported overruns/drops. Its
boot clock accounts for suspended time in `syscore_resume`; the repeated
clock value at `machine_suspend` is not a zero-duration sleep. On CPU 0:

| Boot seconds | Event |
| --- | --- |
| 29843.646589 | `syscore_resume` end |
| 29843.646701 | GLINK battery notification `129` (`0x81`, `NOTIF_BAT_INFO`) |
| 29843.646728 | `qcom-battmgr-bat` activation |
| 29843.647333 | secondary CPU bring-up starts |
| 29843.663829 | first recorded post-return battery status **reply** |
| 29844.946475 | SAM `BAT1` activation |

There was no `pm_system_irq_wakeup` event and `pm_wakeup_irq` had no data.
In the pinned driver `0x81` invalidates cached battery info and signals
`power_supply_changed()`; it is not `0x83` (charging-state change). This
identifies the first observed notification, not the firmware wake cause.
`ssam_wakeup` IRQ 168 increased by one between snapshots, which also span
awake time on both sides. The count does not timestamp the IRQ. The next
useful discriminator is a latched platform wake reason or the pending
controller interrupt at platform return, not suppressing either battery
provider. The owner saw a red flash; no corresponding DP/DPU error in the
collected filtered log establishes a cause or ties it to the wake.

At 03:18:18 the first post-reset A1 timed out with response 0 and logged
`waiting for OLED enable`. The closed-lid snapshot had `mode_enabled=0` and
1,074 HEAT frames / 507 contacts. At 08:10:21 the worker dispatched attempt
2/3 with OLED enabled; initialization succeeded at 08:10:22 and the first
valid HEAT was logged at 08:10:35. The owner confirmed finger input; the
subsequent read had `mode_enabled=1`, 1,432 frames / 780 contacts. This
qualifies the gated path for this failure case, independently of red flash
and early wake. No retry limit or wake setting was changed after readback.
Raw evidence stays on Surface: `gen15-oled.w0PhCY08/wake-read.D4lyhgJd/`
under `~/.local/state/denali-sleep/`; original ring snapshot in
`/var/log/denali-long-wake.2EfPNzWF/`.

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
