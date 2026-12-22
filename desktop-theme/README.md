# Sky Terminal

One fixed dark desktop with a pure black background and black app backgrounds. The
earlier landscape by [monorisu](https://www.pixiv.net/en/artworks/50109402)
remains in `wallpapers/`, with its source metadata in `wallpapers/sources.json`.

The bar is flush with the top edge and reserves 24 pixels. The theme button,
clock theme-changing action, and Super + Shift + T theme shortcut are removed.
Normal app windows use the full available area without gaps or borders.
The topbar clock shows a sand-colored monospace date with a bold day number
beside a bold horizontal time, fading
from ice-white hours through a pale-blue colon to sky-blue minutes. It uses
Adwaita Sans Black to match the lock clock and keeps the bar at 24 pixels.
Power, audio, Wi-Fi and battery readings use JetBrains Mono ExtraBold, with
smaller muted percentage signs, 16 px status glyphs and 18 px tray icons.
Workspace numbers are 14 px ExtraBold, with ice-blue text and a subtle blue
fill on the focused workspace.
Click it to open the calendar and leave to close it.

The palette uses black surfaces, white primary text, and sky blue accents. The
active workspace has a blue underline. The launcher, bar, music card, and GTK apps have solid black
backgrounds without gradients. Kitty keeps an opaque background for
clear text, 6-pixel padding, simple tabs, and the short smooth cursor animation.
VS Code retains the smooth cursor and scrolling settings from the previous setup.

**Super + Space** opens the app launcher, **Super + E** the file explorer, and
**Super + V** the clipboard picker. There is no theme switching. To reapply the
fixed styling manually, use `~/.local/bin/theme dark`.

## SwayFX session

The Sway login session starts the isolated [SwayFX](https://github.com/wlrfx/swayfx)
build through `~/.local/bin/sakura-swayfx` with the flat profile
`~/.config/sway/swayfx.conf`.

Interactive three-finger horizontal swipes follow the finger and cycle
workspaces only on the current output. Vertical three-finger swipe bindings are
disabled. Blur, shadows, rounded corners, and gradients stay off on this profile,
so the flat black/pink theme is preserved. The older optional effects profile
remains in this folder as `swayfx.conf`, but the main launcher no longer loads
it, and the system Sway package is unchanged.

## Backup

The configuration before this dark glass revision is recorded in the directory
listed in `glass-backup`. The earlier full desktop backup remains in
`backups/20261014-134134/`, and can be restored with `python3 ~/.config/desktop-theme/restore.py`.

Current previews: `previews/sky-launcher.png`, `previews/sky-explorer.png`, and
`login/preview.png` (a visual login mockup, not an authenticated greeter session).

The shared desktop/login landscape and login GTK theme live in `login/`. Install with:

```sh
sudo python3 ~/.config/desktop-theme/login/install-login.py
```

This changes only LightDM appearance and backs up previous files under
`/var/backups/sky-login/`. It takes effect at the next login and never restarts
LightDM. The card uses `50%,center 50%,center` so its center, rather than its
top-left corner, aligns with the center of each active monitor. The desktop
uses the same landscape as the login screen, with fill scaling on every output.
To restore, pass `--restore TIMESTAMP` to the installer with sudo.

Super + L locks with GTKLock: a bold two-line clock (hours above minutes), date, a pure black
background and a rounded password entry showing one bullet per character. Press
Enter or the arrow button to unlock. Its layout and style live in `~/.config/gtklock/`.
The clock shifts from ice white on the hour digits to sky blue on the minute
digits. The clock and password form share a centered vertical layout so they
stay separated on shorter screens. `time-format` stores the line break as `\n`.
The circular avatar above the username/password field uses
`~/.config/gtklock/avatar.jpeg`, copied from
`/mnt/windows/Anh linh tinh/G1yDFA6aQAEsriK.jpeg`. GTK crops it with a centered
cover background and an 80 px circle with a thin ice-blue border; the Windows
partition is not needed to display it.
The launcher gives GTKLock its own XDG config directory so desktop GTK overrides
do not replace its styling. GTKLock uses PAM and ext-session-lock; its daemon
reports readiness before the suspend hook continues.
`follow-focus=false` avoids GTKLock's keyboard focus issue on Sway with multiple
monitors (upstream issue #138). `lock.sh` serializes startup with `flock` so a
shortcut and the before-sleep hook cannot start competing lockers. The guard
is released once the locker reports readiness, including the swaylock fallbacks.

If GTKLock cannot start, the launcher falls back to the earlier local
`~/.local/lib/swaylock-effects/swaylock`, then the stock swaylock configuration.
Super + Shift + L locks before suspending. While locked, the displays turn off
after five minutes of inactivity and wake on input. Current previews are
`previews/sky-lock-avatar-1920x1080.png`, `previews/sky-lock-avatar-1920x1200.png`
and `previews/sky-lock-avatar-1366x768.png`.

The desktop before Sky Terminal is backed up under
`~/.config/waybar/backups/before-skybar-20261027-130217/`.
Nautilus list zoom is large, with larger file/folder icons and 16 px labels.
List rows have a minimum height of 72 px.

The desktop and all lock-screen backends use a solid `#000000` background.
The previous wallpaper remains at `wallpapers/Shizuku_53_art.png`, copied from
`/mnt/windows/Anh linh tinh/Shizuku_53_art.png` so the Windows partition is not
needed to access the saved image. Reapplying the theme preserves the black background. LightDM's
login screen still uses the previous alpine lake image.
Nautilus header buttons have approximately 44 px click targets and 20 px icons;
path buttons and sidebar rows also have larger click areas. These size rules
apply only to Nautilus in GTK4 and survive reapplying the desktop theme.

The active icon theme is Sky-Terminal: folded sky blue folders and coordinated
white/blue icons for text, Word, PDF, image, audio, video and archive files.
Application logos still inherit Adwaita/hicolor. The SVG sources are regenerated
by `folder_icons()` in `theme.py`. Previews are `previews/sky-icons.png` and
`previews/sky-files-large.png`. Nautilus list zoom remains large with 16 px labels.
