# Custom SwayFX interactive workspace swipe build

The active session uses the flat profile
`~/.config/sway/swayfx-swipe-exp.conf`, launched by
`~/.local/bin/sakura-swayfx-swipe-exp`:

- Installed prefix: `~/.local/opt/sakura-swayfx-swipe-exp/`
- Build prefix used locally: `~/.local/src/sakura-swayfx/build-swipe-exp/`
- Configuration keys in `swayfx-swipe-exp.conf`:

```text
animation_duration_ms 180
workspace_swipe enable
workspace_swipe_sensitivity 0.5
workspace_swipe_threshold 0.5
workspace_swipe_velocity_threshold 0.8
```

The production build intentionally excludes the test hook. Blur, rounded
corners, and shadows are not enabled, keeping the flat black/pink appearance.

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
