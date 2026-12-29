#!/bin/sh
set -u

bundle="$HOME/.local/opt/tahoe-lock"
if [ -f "$HOME/.config/sway/tahoe-lock.enabled" ]; then
    "$bundle/bin/sway-video-lock" "${1:-start}" && exit 0
    # Fall back only when no Tahoe client survives; a live but unconfirmed
    # locker may still hold the compositor lock and must not be raced.
    if [ "$("$bundle/bin/sway-video-lock" status 2>/dev/null)" = "inactive" ]; then
        echo "lock.sh: Tahoe locker unavailable; using legacy locker" >&2
        exec "$bundle/legacy/lock.sh"
    fi
    exit 1
fi
exec "$bundle/legacy/lock.sh"
