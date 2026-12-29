# Sway desktop configuration backup

Backup of my Arch Linux Sway / SwayFX desktop setup.

## Current setup

- **Session:** the single `Sway` login entry launches
  `~/.local/bin/sakura-swayfx`, the isolated SwayFX build in
  `~/.local/opt/sakura-swayfx/`, with the flat profile `sway/swayfx.conf`
  (no blur, rounded corners, or shadows; inherited black/pink theme).
- **Workspaces:** workspaces `1-5` on HDMI-A-1, workspaces `6-10` on eDP-1.
- **Gestures:** horizontal three-finger swipes use `workspace next_on_output` /
  `workspace prev_on_output`, so they cycle and wrap only inside the current
  monitor. Vertical up/down swipe bindings are disabled.
- **Scratchpad:** still available through the keyboard bindings in `sway/config`.
- **Interactive swipe:** the flat SwayFX profile enables follow-finger workspace
  slides with normalized distance/velocity thresholds. See
  [`docs/SWAYFX-SETUP.md`](docs/SWAYFX-SETUP.md) for the custom build details.
- **Lock screen:** macOS Tahoe-inspired Quickshell video lock screen in
  `local/opt/tahoe-lock/` with rounded glass clock (Nunito OFL), circular
  avatar, PAM authentication (`/etc/pam.d/swaylock`), and automatic fallback to
  the legacy GTKLock/swaylock chain. On boot, LightDM autologin enters Sway and
  `sway/lock-on-login.sh` locks immediately.

## Repository layout

| Path | Source on the desktop |
|---|---|
| `sway/` | `~/.config/sway/` |
| `waybar/` | `~/.config/waybar/` (local backups/private calendar data excluded) |
| `mako/` | `~/.config/mako/` |
| `rofi/` | `~/.config/rofi/` |
| `swaylock/` | `~/.config/swaylock/` |
| `network-menu/` | `~/.config/network-menu/` |
| `gtklock/` | `~/.config/gtklock/` (personal `avatar.jpeg` excluded) |
| `kitty/` | `~/.config/kitty/` |
| `gtk-3.0/`, `gtk-4.0/` | `~/.config/gtk-3.0/`, `~/.config/gtk-4.0/` (`bookmarks` excluded) |
| `nwg-look/` | `~/.config/nwg-look/` |
| `desktop-theme/` | `~/.config/desktop-theme/` scripts, login assets, wallpapers |
| `local/bin/` | `~/.local/bin/` Sakura SwayFX launcher |
| `local/opt/tahoe-lock/` | `~/.local/opt/tahoe-lock/` Tahoe video lock screen QML, hooks, launcher, LightDM autologin scripts, and OFL fonts |
| `local/share/wayland-sessions/` | LightDM session `.desktop` entry |

## Restore

Back up your current files first, then from the cloned repository:

```sh
cp -a sway waybar mako rofi swaylock network-menu gtklock kitty gtk-3.0 gtk-4.0 nwg-look desktop-theme ~/.config/
mkdir -p ~/.local/bin ~/.local/share/wayland-sessions
cp -a local/bin/* ~/.local/bin/
cp -a local/share/wayland-sessions/* ~/.local/share/wayland-sessions/
chmod +x ~/.local/bin/sakura-swayfx
```

Configs contain absolute `/home/asamai/...` paths; replace `/home/asamai` if
restoring under a different username. The `sakura-swayfx` launcher expects the
custom SwayFX build in `~/.local/opt/sakura-swayfx/`; see
[`docs/SWAYFX-SETUP.md`](docs/SWAYFX-SETUP.md) for build and fallback details.

### Make Sway the single LightDM session entry

LightDM reads the system session directory, so install the launcher entry with
sudo and remove any old experimental entry:

```sh
sudo install -m 0644 local/share/wayland-sessions/sway.desktop /usr/share/wayland-sessions/sway.desktop
sudo rm -f /usr/share/wayland-sessions/sway-swipe-exp.desktop
printf '[Desktop]\nSession=sway\n' > ~/.dmrc
```

## Omitted local/private/generated files

- `waybar/calendar/subscription.json` — private Google Calendar iCal URL. Re-add
  it locally through `calendar-sync.py`; it is deliberately not stored here.
- `waybar/calendar-lib/` — third-party Python packages; install with
  `pip install -r waybar/calendar-requirements.txt`.
- Local backup folders (`waybar/backups/`, `desktop-theme/backups/`,
  `network-menu/backup-*`), generated previews/drafts, Python caches, and the
  personal `gtklock/avatar.jpeg`.
- The SwayFX binary/source tree itself; only configs, the launcher, and build
  notes are stored in this repository.
- Large/local Tahoe lock screen runtime and media files (`assets/`, derived
  still PNGs, private Quickshell/Qt runtime, compiled QML plugin, shader
  caches, and test evidence); only QML, scripts, configs, OFL fonts, and docs
  are tracked here.
