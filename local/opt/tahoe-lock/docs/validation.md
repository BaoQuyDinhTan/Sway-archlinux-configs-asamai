# Tahoe locker validation

**Do not switch the default locker yet.** All tests here use disposable
headless SwayFX, the private Quickshell 0.3.2 / Qt 6.12.0 pair, and test PAM
files. The installed login and `pam_faillock` stack did not receive any test
attempts. Production config checksums are recorded in `../config-before.sha256`.

| Check | Headless evidence | Remaining qualification |
|---|---|---|
| Startup, duplicate requests, and direct suspend refusal | [`tests/test_lock_launcher.py`](../tests/test_lock_launcher.py): four concurrent requests spawn one episode. Wrong-session socket pairs, stale/unrelated PID records and frozen clients are refused. A copy of the current shortcut reaches a dummy `systemctl` only after confirmed readiness. | Run both actual entry points on the physical session during the opt-in trial. An external logind sleep request is not canceled by a failed `before-sleep` hook. |
| Protocol readiness and release | [`tests/test_locker_protocol.sh`](../tests/test_locker_protocol.sh): single, dual, one off, and all off then wake. The actual episode trace verifies a matching `wp_presentation` callback before readiness and `unlock_and_destroy` followed by the same display's `wl_display.sync` and `done` before exit. | Check physical wake/DPMS/lid-close using the installed display modes and camera observation for flashes. Transport/allocation failure of the release barrier was not fault-injected. |
| Ten simulated sleep/wake cycles | [`tests/test_lock_cycles.py`](../tests/test_lock_cycles.py): 10/10; launcher 0.254–0.315 s in the saved run, including all-off and already-locked cases. Powered outputs require fresh presentation after wake. | Repeat ordinary suspend, shortcut suspend, and lid-close on the laptop; headless elapsed time is not proof of meeting logind's delay on cold physical starts. |
| Outputs and focus | Integrated tests cover rotation, fractional scale, adding and removing outputs, DPMS, and retaining the draft and focus on the survivor. An actual `wl-mirror` fullscreen window and Waybar overlay were covered in headless duplicate mode and returned after unlock. | Repeat physical HDMI/eDP hotplug, the live duplicate workflow and workspace/layout recovery during rollout. |
| PAM, keyboard and clock | 13 PAM scenarios run through Quickshell's PAM engine with a test module. [`tests/test_lock_episode.py`](../tests/test_lock_episode.py) reached a focused prompt in 0.283 s; verifies leading/trailing spaces, AltGr, Compose, clipboard shortcut blocking with both selections populated, and no Wayland text-input enable with Fcitx running on the test bus. The launcher suppresses PAM conversation debug logging. [`tests/test_lock_clock.py`](../tests/test_lock_clock.py) exercises midnight in two time zones. | Verify the actual account's intended auth stack once safely during the opt-in trial. Timezone-at-start is tested; a live system timezone change is not. QML strings are cleared by reference; there is no guaranteed zeroization. |
| Media decisions and teardown | Policy tests cover AC/battery defaults, timed expiry, service loss, unknown/off outputs and read-only D-Bus calls. The full episode checks both renditions, teardown before migration and unlock, VCN returning to zero, suspend/resume, missing/invalid clips and a genuinely absent multimedia backend. A sparse synthetic stream exercises the frame-stall watchdog and the still remains unlockable. | Qualify long-run memory growth, physical AC/battery transitions and suspend during active playback. |
| Crash and recovery | `SIGKILL` after readiness leaves the compositor's solid red crash cover across two outputs, including one created after the crash. Test first establishes a distinct desktop color. After the old locker exits, a legacy `swaylock` client acquires a compositor-confirmed lock without a PAM attempt. | Physical crash/hotplug visual check and trusted-TTY recovery rehearsal. |

## Resource and battery evidence

The integrated dual-output measurements in
[`evidence/lock-media/measurements.json`](../evidence/lock-media/measurements.json)
sample the locker itself. In the saved run, native HEVC video used **8.88%
of one CPU**, **356.4 MiB mean PSS** and **146.88 ms/s** of AMD VCN; the
same episode after switching to a still used **0.33% CPU**, **356.3 MiB mean
PSS** and **0 ms/s VCN**. These short samples prove the decoder went idle,
not that its former allocations immediately returned to the OS. The 200 MiB
PSS target was missed, and the long-run memory budget has not been qualified.

The earlier rendition comparison is in
[`measure-latest.json`](../measure-latest.json). This system reported AC online
and no battery discharge. The simulated power services do not provide a
battery wattage measurement. Compare still, timed (10 s), and continuous
playback on actual battery at the unchanged refresh settings; record the
unlocked baseline as well. Physical power, wake and memory results stay
open before changing the default.

## Physical trials and dual-output redesign

The live trial logs are in `~/.local/opt/tahoe-lock/evidence/`. The staged
binary loaded its matching private Qt libraries from the permanent path.
The first physical trial confirmed eDP and HDMI presentation in 372 ms
from launcher start, system PAM success, and acknowledged release. A
laptop-only trial confirmed a fresh HDMI presentation after hotplug and
then released with PAM. The installed candidate has not become the default.

The physical AC-to-battery trial reported **7.112 W median** across 138
locked samples. The device's existing TLP policy selected power-saver;
the decoder tore down and its VCN counter stayed flat. The trial ended
before an unlocked-on-battery baseline, so this is a discharge observation
rather than a measurement of locker overhead.

The centered glass clock and avatar-first UI subsequently passed a physical
two-display trial: both approved renditions produced frames, the first
keypress revealed the masked input, PAM succeeded, both decoders tore down,
and the episode process exited after release acknowledgement. The latest
short headless run measured **592.6 MiB mean PSS** with both decoders.

The earlier one-decoder one-hour run measured **+26.46 MiB** versus its
early baseline, exceeding the 20 MiB growth gate with a 30 s warmup. Its
last 45 minutes had stable five-minute medians around 379 MiB; the run
does not prove a leak or qualify the revised configuration. A new
two-decoder run samples anonymous, file-backed, shared and private-dirty
memory for an hour after 15 minutes of warmup, followed by normal PAM
release. Physical suspend and lid/wake tests and the final long-run
result remain open.

## Rerun

From `/tmp/opencode/tahoe-preview`, after building the helper against the
matched Qt prefix:

```sh
tests/test_protocol_probe.sh
tests/test_locker_protocol.sh
python3 tests/power/test_power_state.py
python3 tests/policy/test_playback_policy.py
python3 tests/pam/test_auth_controller.py
python3 tests/test_lock_episode.py
python3 tests/test_lock_launcher.py
python3 tests/test_lock_cycles.py
python3 tests/test_lock_clock.py
python3 tests/test_lock_media.py
sha256sum -c config-before.sha256
```

Each suite links its latest evidence beneath `../evidence/`. Use the
`locker.stdout` and `locker.stderr` files for opaque presentation and release
traces. Only test passwords are used when tracing keyboard events.
