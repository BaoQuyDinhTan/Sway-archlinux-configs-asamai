#!/bin/sh
# Require the lock to be active before asking logind to suspend.
set -e
"$HOME/.config/sway/lock.sh"
exec systemctl suspend
