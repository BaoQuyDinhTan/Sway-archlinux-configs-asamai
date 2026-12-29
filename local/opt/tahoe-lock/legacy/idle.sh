#!/bin/sh
exec swayidle -w \
    timeout 300 'pgrep -u "$(id -u)" -x "swaylock|gtklock" >/dev/null && swaymsg "output * power off"' \
        resume 'swaymsg "output * power on"' \
    before-sleep '/home/asamai/.config/sway/lock.sh' \
    after-resume 'swaymsg "output * power on"'
