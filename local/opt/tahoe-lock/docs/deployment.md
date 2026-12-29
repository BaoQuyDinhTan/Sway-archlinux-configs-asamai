# Tahoe locker trial and rollback

> **Deployed 2026-12-28 21:56.** `~/.config/sway/lock.sh` and `idle.sh` now use
> the staged hooks; selector `~/.config/sway/tahoe-lock.enabled` is set and
> swayidle was restarted once. Originals: `~/.config/sway/backups/before-tahoe-lock-20261228-215651/`.
> `lock.sh` falls back to the legacy locker only when `status` reports
> `inactive` (no surviving Tahoe client). Full headless suite re-run passed
> before deployment. Physical suspend/lid-close cycles are still to be checked.

The candidate is staged at `~/.local/opt/tahoe-lock`. The live hooks still
use the legacy locker. The user approved a switch only after the physical
and resource gates in [validation.md](validation.md) pass. The scratch
workspace and its test suites remain under `/tmp/opencode/tahoe-preview`.

## Candidate configuration

Keep the pinned Quickshell 0.3.2 / Qt 6.12.0 runtime together with the helper
built against that exact Qt. Keep system Qt, TLP, Waybar, SwayFX and output
profiles in place. Point `TAHOE_LOCK_CONFIG` at a regular local JSON file
based on [`config/example.json`](../config/example.json). Relative media
paths are based on the config file's directory.

- Native 1920×1200 60 FPS HEVC Main 10 is the laptop default. Wide outputs use
  the 1440p rendition; each has its matching still. By request the staged
  config animates both powered displays when the power policy permits.
  `output.animateAll: false` returns to one decoder, preferring `eDP-1`.
- On AC: balanced/performance animate; power-saver uses a still. On battery
  all defaults are still. To trial timed balanced mode, set
  `power.battery.balanced` to `{"mode": "timed", "seconds": 10}`.
  `reducedMotion: true` disables video and skips the unlock fade.
- The centered glass-style clock has no panel behind its text. The existing
  GTKLock avatar is reused; typing reveals the centered password field.
- `bin/sway-video-lock start` succeeds only on live, current readiness from
  the matching Sway session. `status` reports `inactive`, `starting`, `secure`
  or `releasing` and exits zero only for `secure`. Normal authentication is
  `/etc/pam.d/swaylock` for the launcher UID; private PAM configs are accepted
  only by the explicit test entry in verified headless evidence directories.
  `before-sleep` additionally keeps a cold start static until logind's wake
  notification. It uses the same lock readiness test as `start`.

## Approved rollout and rollback

1. From an unlocked session, back up the exact `~/.config/sway/lock.sh` and
   `~/.config/sway/idle.sh` to a dated directory. Preserve the old locker
   chain as a separate legacy entry point. Verify the backup externally
   before editing either hook.
2. Use one opt-in backend selector in `lock.sh`, shared by the manual lock,
   direct suspend shortcut and swayidle sleep hook. Expose the confirmed
   locker state to the existing 300 s blank-while-locked predicate while
   retaining the compatible legacy predicate. Keep one swayidle process;
   do not change the display-on/resume behavior.
3. If the new path times out, preserve the still-running locker; timeout
   does not mean the compositor never locked. A legacy fallback may count
   only after it acquires its own confirmed lock. The direct shortcut must
   return an error before running `systemctl suspend` if neither path
   confirms. An external sleep request can still proceed after logind's
   delay inhibitor expires; any unconfirmed external sleep is a blocker.
4. To roll back while unlocked, run:

   ```sh
   ~/.local/opt/tahoe-lock/bin/rollback
   ```

   It clears the backend selector. The staged wiring checks that selector
   on each lock and idle timeout, so the next operation uses the legacy
   path without a swayidle restart. Exact originals are staged in
   `~/.local/opt/tahoe-lock/legacy/` for full file restoration if needed.

If a locker becomes stuck, use a trusted local TTY and identify the affected
graphical session before doing anything to it. After confirming the prior
Wayland client is gone, a legacy client can request its own lock; the headless
test confirmed takeover. If takeover cannot be confirmed, end only the
affected graphical session from the trusted TTY and log in again. Do not
automate an unlock or end the session as part of ordinary rollback. The
physical recovery and deployed-selector rollback are still to be rehearsed.
