# Custom SwayFX interactive workspace swipe build

The main `Sway` session uses the flat profile
`~/.config/sway/swayfx.conf`, launched by `~/.local/bin/sakura-swayfx`:

- Installed prefix: `~/.local/opt/sakura-swayfx/`
- Build prefix used locally: `~/.local/src/sakura-swayfx/build-swipe-exp/`
- Configuration keys in `swayfx.conf`:

```text
animation_duration_ms 180
workspace_swipe enable
workspace_swipe_sensitivity 0.5
workspace_swipe_threshold 0.5
workspace_swipe_velocity_threshold 0.8
```

The shared `~/.config/sway/config` stays stock-Sway compatible. The SwayFX
profile adds only the animation and swipe settings above. The production build
intentionally excludes the test hook. Blur, rounded corners, and shadows are
not enabled, keeping the flat black/pink appearance.

## System login entry

LightDM only scans the system session directory. Point the existing `Sway`
entry at the launcher and remove the old experimental entry:

```sh
sudo install -m 0644 ~/.local/share/wayland-sessions/sway.desktop \
  /usr/share/wayland-sessions/sway.desktop
sudo rm -f /usr/share/wayland-sessions/sway-swipe-exp.desktop
printf '[Desktop]\nSession=sway\n' > ~/.dmrc
```

## Local source revisions

These are not stored in this config repository; if the installed prefix is
lost, rebuild from the matching source branches/commits:

- SwayFX source: `~/.local/src/sakura-swayfx`, branch
  `feature/interactive-workspace-swipe`, commit `4e0e511` (built on `584893c`
  and `c42f9bc`, baseline `4d341db`).
- SceneFX source: `~/.local/src/sakura-scenefx`, branch
  `feature/scene-node-clip`, commit `46acb36` (built on `40a90fb` and `68d3fbc`,
  baseline `8169c20`).
- Local test suite in the SwayFX source tree:
  `tests/workspace_swipe/run_tests.sh all` (pure unit tests plus headless
  nested compositor tests). The test-only build uses `-DSWAY_SWIPE_TEST_HOOKS`;
  production builds do not.

If the custom SwayFX prefix is unavailable, the shared `sway/config` still
works with stock Sway: horizontal three-finger gestures use
`next_on_output` / `prev_on_output`, but the follow-finger workspace slide is a
SwayFX feature and vertical swipe bindings stay disabled.
