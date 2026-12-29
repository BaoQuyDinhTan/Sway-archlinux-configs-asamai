#!/bin/sh
set -eu
# Serialize shortcut and before-sleep requests until the locker reports ready.
# Close this descriptor in the locker so its daemon cannot keep the guard held.
exec 9>"${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/sway-session-lock.guard"
flock 9
# The lock is already active when the suspend hook follows the sleep shortcut.
pgrep -u "$(id -u)" -x 'swaylock|gtklock' >/dev/null && exit 0
# Each daemon reports readiness only after the session has been locked.
if command -v gtklock >/dev/null 2>&1 && [ -r /etc/pam.d/gtklock ]; then
    # Keep desktop-wide GTK overrides from replacing the lock screen's styling.
    if XDG_CONFIG_HOME="$HOME/.config/gtklock/environment" gtklock \
        --config "$HOME/.config/gtklock/config.ini" --daemonize 9>&-; then
        exit 0
    fi
fi
if [ -x "$HOME/.local/lib/swaylock-effects/swaylock" ]; then
    "$HOME/.local/lib/swaylock-effects/swaylock" \
        --config "$HOME/.config/swaylock/clock.conf" --daemonize 9>&-
    exit $?
fi
swaylock --config "$HOME/.config/swaylock/config" --daemonize 9>&-
