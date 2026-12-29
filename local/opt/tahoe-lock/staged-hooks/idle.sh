#!/bin/sh
exec swayidle -w \
    timeout 300 '"'"$HOME"'/.local/opt/tahoe-lock/bin/display-off-if-locked"' \
        resume 'swaymsg "output * power on"' \
    before-sleep '"'"$HOME"'/.config/sway/lock.sh" before-sleep' \
    after-resume 'swaymsg "output * power on"'
