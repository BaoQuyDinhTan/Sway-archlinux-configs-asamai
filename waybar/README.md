# Pink Terminal bar

One solid black 24 px strip, square edges, white JetBrains Mono text,
soft pink icons, and thin vertical separators. Workspace numbers use 14 px
ExtraBold; the focused workspace has a pale pink number, a subtle pink fill,
and a soft pink underline. Low battery uses a white warning and, at
critical level, a dark pink background.

The clock uses 15 px Adwaita Sans Black with tabular digits, laid out horizontally.
White hours, a pale pink colon, and soft pink minutes complement the dark background;
the date uses muted pink monospace text with a stronger day number,
a middle-dot separator, and a thin rule before the time. The strip stays 24 px tall.
Power, audio, Wi-Fi and battery readings use 13 px JetBrains Mono ExtraBold;
percentage signs are smaller and muted so the values stand out.
Status glyphs use 16 px Nerd Font icons, and tray icons use 18 px.

The power indicator shows an icon and Performance, Balanced or Battery Saver instead of
`pwr perf`. Battery and Wi-Fi use icons. Audio distinguishes speakers, wired
headphones and Bluetooth headphones; Bluetooth has a separate Bluetooth mark.
System tray icons for Bluetooth, input method and Teams have matching soft pink assets.

Left-click the clock, battery, audio or network indicator to open its card.
Left-click power to choose a supported profile from the menu; the active profile is marked.
Esc cancels without changing it. Right-click power still cycles supported profiles.
The label refreshes immediately on both monitors after changing the profile.
Failed changes show a notification.
Hover alone never opens these cards. Moving from a button into its card keeps it
open; leaving both closes it after a short grace period. Click the same indicator
again to close. Right-click audio for pavucontrol, network for the connection menu,
and power to cycle through supported profiles. Volume scrolling still works.

The calendar highlights the selected day in soft pink and marks days with events
with pink dots. Use arrows or scroll to browse months, click a date to select it,
and use Today to return. The agenda shows two events at a time; scroll for more.
Reopening selects today; background refresh preserves the date being browsed.

The cards use the same square geometry, white text and pink borders as the bar.
The helper reads native module tooltip content and refreshes it while open.
`launch.sh` loads `hover-cards.so` only into Waybar. Its source is `hover-cards.c`.
The bar and music controller read `pink-theme.css`, a local override that
preserves black backgrounds and stays in place when the desktop theme is regenerated.
Other desktop applications continue to use their existing palette. Rebuild after editing the C source:

```sh
cd ~/.config/waybar
cc -shared -fPIC -Wall -Wextra -O2 -o hover-cards.so.new hover-cards.c $(pkg-config --cflags --libs gtk+-3.0 gtk-layer-shell-0 gmodule-2.0 json-glib-1.0) -lm
mv hover-cards.so.new hover-cards.so
swaymsg reload
```

Regression checks live in `tests/`: power profile selection/cancellation/errors (headless), calendar selection (headless), music click,
leave and media actions (headless), and GTK popup event routing (Wayland display).
The last also verifies GTK's widget class is initialized before signal lookup,
detail-card clicks intercept Waybar's native handler, power clicks reach the selector,
and right-click remains available.

### Google Calendar agenda

Click **Connect Google Calendar** in the calendar dropdown. In Google's calendar
settings, select a calendar, open **Integrate calendar**, and copy its **Secret
address in iCal format** into the local setup dialog. Do not make the calendar
public. This subscribes to one calendar in read-only mode; **Manage** lets you
replace or disconnect it. Workspace administrators may disable private iCal links.
Google's guide: https://support.google.com/calendar/answer/37648

The subscription refreshes every five minutes while Waybar runs; the refresh
button checks immediately. Google's feed can have its own update delay. Previously
synced events remain visible offline, with an explicit offline label. Recurrence
rules, exceptions, all-day spans, and event timezones are expanded by `icalendar`
and `recurring-ical-events`. Events are shown in the computer's local timezone.
The synced window extends 400 days back and 800 days forward; browsing beyond it
shows an explicit notice. Event changes happen in Google Calendar in the browser.

The private subscription is stored in `calendar/subscription.json` with mode 600;
the directory has mode 700. The cached agenda is in
`~/.cache/waybar-calendar/agenda.json`, also private. The link is never put in
command arguments, logs, or the agenda cache. Disconnect removes the subscription
and clears the agenda. This local subscription works independently of any calendar
connector installed in Codex.

`calendar-sync.py` uses system Python and pure Python dependencies in `calendar-lib`.
To reinstall those dependencies without changing system Python:

```sh
python -m pip install --target ~/.config/waybar/calendar-lib -r ~/.config/waybar/calendar-requirements.txt
```

Right-click the network icon for the flat black and soft pink connection menu.
It has search, signal strength, saved VPNs and a matching password prompt.
See `~/.config/network-menu/README.md`.

The center music segment appears for a Firefox YouTube media session. Its
compact header is flat, with vertical separators and the same monospace font. Click to
expand the 384 × 208 card; leaving the controller collapses it. Click the header
again to close it. Hover alone keeps the compact header closed. Long titles show up to
two lines with an ellipsis; artist names stay on one line. Separate controls
provide back 10 seconds, play/pause, forward 10 seconds and a clickable progress
bar with playback times. The expanded card overlays the desktop without reducing
app space. Text is clipped so it cannot overlap the controls.
The music controller hides behind fullscreen windows (including YouTube fullscreen
and Super + F) and returns automatically when fullscreen ends.

The expanded music card uses square controls, a pink outline and white text.
Both the controller and the bar stay opaque.
The app launcher opens with Super + Space; the file explorer with Super + E.
Normal app windows remain borderless with no gaps.

See `~/.config/desktop-theme/README.md` for the shared dark styling, wallpaper
credit, backup details, and optional SwayFX background blur.
