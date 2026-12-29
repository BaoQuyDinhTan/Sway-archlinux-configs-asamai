#!/bin/sh
# LightDM autologin starts Sway without a password: lock right away with the
# Tahoe locker. A normal password login (PAM service "lightdm") is not locked
# again. Unknown session information fails safe and locks.
service=$(loginctl show-session "${XDG_SESSION_ID:-}" -p Service --value 2>/dev/null || true)
[ "$service" = "lightdm" ] && exit 0
exec "$HOME/.config/sway/lock.sh"
