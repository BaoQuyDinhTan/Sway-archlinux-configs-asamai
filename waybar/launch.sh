#!/bin/sh
# Load the hover animation only in Waybar, preserving any existing GTK modules.
bar_dir="$HOME/.config/waybar"
export GTK_MODULES="${GTK_MODULES:+$GTK_MODULES:}$bar_dir/hover-cards.so"
exec /usr/bin/waybar "$@"
