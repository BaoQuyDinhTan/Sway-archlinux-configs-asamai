#!/bin/bash
INTERNAL="eDP-1"
MODE_HELPER="$HOME/.config/sway/display_mode.py"
MIRROR_TITLE="Sway Display Mode Mirror"
MIRROR_WORKSPACE="Display Mirror $$"

display_error() {
    notify-send "Display Error" "$1"
    exit 1
}

stop_mirror() {
    swaymsg "[app_id=\"^at[.]yrlf[.]wl_mirror$\" title=\"^$MIRROR_TITLE$\"] kill" >/dev/null
}

lock_layout() {
    exec {layout_lock}>"$XDG_RUNTIME_DIR/display-layout-${SWAYSOCK##*/}.lock" &&
        flock -w 8 "$layout_lock" ||
        display_error "Another display mode change is still in progress."
}

# Sway schedules output changes; a successful IPC reply doesn't mean the
# destination is already active and safe to switch to.
wait_for_outputs() {
    local requested=$1 also_requested=${2:-$1} disabled=${3:-} outputs attempt
    for ((attempt = 0; attempt < 20; attempt++)); do
        outputs=$(swaymsg -t get_outputs) || return 1
        if jq -e --arg first "$requested" --arg second "$also_requested" --arg disabled "$disabled" '
            def ready($name):
                any(.[]; .name == $name and .active and .power != false
                    and .rect.width > 0 and .rect.height > 0);
            ready($first) and ready($second) and (any(.[]; .name == $disabled and .active) | not)
        ' <<< "$outputs" >/dev/null; then
            printf '%s\n' "$outputs"
            return 0
        fi
        sleep 0.1
    done
    return 1
}

get_dimensions() {
    local outputs
    outputs=$(wait_for_outputs "$INTERNAL" "$EXTERNAL") ||
        display_error "Both displays need to be active."
    read -r INT_W INT_H EXT_W EXT_H < <(
        jq -r --arg internal "$INTERNAL" --arg external "$EXTERNAL" '
            def size($name): .[] | select(.name == $name) | .rect | [.width, .height];
            (size($internal) + size($external)) | @tsv
        ' <<< "$outputs"
    )
}

place_outputs() {
    local int_x=0 int_y=0 ext_x=0 ext_y=0
    local difference
    case $1 in
        "Right of Laptop"|"Left of Laptop")
            difference=$(( (EXT_H - INT_H) / 2 ))
            if ((difference > 0)); then int_y=$difference; else ext_y=$((-difference)); fi
            if [ "$1" = "Right of Laptop" ]; then ext_x=$INT_W; else int_x=$EXT_W; fi
            ;;
        "Above Laptop"|"Below Laptop")
            difference=$(( (EXT_W - INT_W) / 2 ))
            if ((difference > 0)); then int_x=$difference; else ext_x=$((-difference)); fi
            if [ "$1" = "Below Laptop" ]; then ext_y=$INT_H; else int_y=$EXT_H; fi
            ;;
    esac

    swaymsg output "$INTERNAL" pos "$int_x" "$int_y" &&
        swaymsg output "$EXTERNAL" pos "$ext_x" "$ext_y"
}

enable_output() {
    swaymsg output "$1" enable power on && wait_for_outputs "$1" >/dev/null ||
        display_error "Could not enable $1."
}

enable_both() {
    swaymsg output "$INTERNAL" enable power on && swaymsg output "$EXTERNAL" enable power on &&
        wait_for_outputs "$INTERNAL" "$EXTERNAL" >/dev/null ||
        display_error "Could not enable both displays."
}

maximize_modes() {
    local message
    if ! message=$("$MODE_HELPER" --maximize "$@" 2>&1); then
        notify-send "Display refresh" "${message:-Could not apply maximum timings; kept the working modes.}"
    fi
}

configure_duplicate_modes() {
    local message
    maximize_modes "$EXTERNAL"
    if ! message=$("$MODE_HELPER" --match-aspect "$EXTERNAL" --output "$INTERNAL" 2>&1); then
        notify-send "Display mirror" "${message:-Could not match the external aspect ratio.} The external image will be cropped to fill."
    fi
}

select_only() {
    lock_layout
    enable_output "$1"
    stop_mirror
    swaymsg output "$1" pos 0 0 || display_error "Could not position $1."
    if [ -n "$2" ]; then
        swaymsg output "$2" disable && wait_for_outputs "$1" "$1" "$2" >/dev/null ||
            display_error "Could not switch to $1 only."
    fi
    maximize_modes "$1"
}

focus_laptop_after_mirror_maps() {
    local attempt
    for ((attempt = 0; attempt < 50; attempt++)); do
        kill -0 "$1" 2>/dev/null || return 0
        if swaymsg -t get_tree | jq -e --arg output "$EXTERNAL" --arg title "$MIRROR_TITLE" '
            any(.nodes[] | select(.type == "output" and .name == $output) | .. | objects;
                .app_id == "at.yrlf.wl_mirror" and .name == $title and .fullscreen_mode == 1)
        ' >/dev/null; then
            swaymsg focus output "$INTERNAL" >/dev/null
            return
        fi
        sleep 0.1
    done
    return 1
}

keep_mirror_visible() {
    local workspaces state event read_status
    # The mirror is a fullscreen window on one workspace. A shortcut can
    # still select a workspace assigned to HDMI, so move that workspace to
    # the laptop and return HDMI to its presentation workspace.
    coproc MIRROR_EVENTS { exec swaymsg -m -t subscribe '["workspace","output"]'; }
    local events_pid=$MIRROR_EVENTS_PID events_fd=${MIRROR_EVENTS[0]}
    while kill -0 "$1" 2>/dev/null; do
        workspaces=$(swaymsg -t get_workspaces) || break
        state=$(jq -r --arg output "$EXTERNAL" --arg mirror "$MIRROR_WORKSPACE" '
            first(.[] | select(.visible and .output == $output)) as $workspace
            | if $workspace.name == $mirror then
                if $workspace.focused then "focus-laptop" else "visible" end
              elif $workspace.focused then "move-workspace"
              else "restore"
              end
        ' <<< "$workspaces")
        case $state in
            "") break ;;
            "focus-laptop")
                swaymsg focus output "$INTERNAL" >/dev/null || break
                ;;
            "move-workspace"|"restore")
                # If Extend or a single-display mode has already closed the
                # mirror, leave its layout and focus alone.
                if ! jq -e --arg mirror "$MIRROR_WORKSPACE" '
                    any(.[]; .name == $mirror)
                ' <<< "$workspaces" >/dev/null; then
                    break
                fi
                if [ "$state" = "move-workspace" ]; then
                    swaymsg move workspace to output "$INTERNAL" >/dev/null || break
                fi
                swaymsg "workspace --no-auto-back-and-forth \"$MIRROR_WORKSPACE\"; focus output \"$INTERNAL\"" \
                    >/dev/null || break
                ;;
        esac
        read -r -t 1 -u "$events_fd" event
        read_status=$?
        if ((read_status != 0 && read_status <= 128)); then
            break
        fi
    done
    kill "$events_pid" 2>/dev/null || true
    wait "$events_pid" 2>/dev/null || true
}

EXTERNAL=$(swaymsg -t get_outputs | jq -r --arg internal "$INTERNAL" '
    first(.[] | select(.name != $internal and .name != "NOOP") | .name) // empty
')

options="Laptop Only"
if [ -n "$EXTERNAL" ]; then
    options+="\nExternal Only\nBoth (Extend)\nDuplicate (Mirror)\nRefresh: Automatic\nRefresh: Preferred / 60 Hz"
fi
selected=$(printf '%b\n' "$options" | rofi -dmenu -i -p "Display Mode") || exit 0
[ "$selected" = "Laptop Only" ] || [ -n "$EXTERNAL" ] || exit 0

case $selected in
    "Laptop Only")
        select_only "$INTERNAL" "$EXTERNAL"
        ;;
    "External Only")
        select_only "$EXTERNAL" "$INTERNAL"
        ;;
    "Duplicate (Mirror)")
        mirror_command=$(command -v wl-mirror || printf '%s' "$HOME/.local/bin/wl-mirror")
        [ -x "$mirror_command" ] ||
            display_error "Duplicate requires wl-mirror. Install it with: sudo pacman -S wl-mirror"

        lock_layout
        exec {mirror_lock}>"$XDG_RUNTIME_DIR/display-mirror-${SWAYSOCK##*/}.lock" ||
            display_error "Could not open the display mirror lock."
        flock -n -E 75 "$mirror_lock"
        case $? in
            0) ;;
            75)
                configure_duplicate_modes
                get_dimensions
                place_outputs "Right of Laptop" || display_error "Could not position both displays."
                exit 0
                ;;
            *) display_error "Could not lock the display mirror." ;;
        esac
        enable_both
        trap 'maximize_modes "$INTERNAL"' EXIT
        configure_duplicate_modes
        get_dimensions
        # Fill the external display without stretching; crop the laptop
        # image at the edges when the displays have different aspect ratios.
        place_outputs "Right of Laptop" || display_error "Could not position both displays."
        swaymsg "focus output \"$EXTERNAL\"; workspace --no-auto-back-and-forth \"$MIRROR_WORKSPACE\"" >/dev/null ||
            display_error "Could not create the mirror workspace."
        "$mirror_command" --title "$MIRROR_TITLE" --fullscreen-output "$EXTERNAL" --scaling cover "$INTERNAL" \
            {layout_lock}>&- &
        mirror_pid=$!
        if ! focus_laptop_after_mirror_maps "$mirror_pid"; then
            kill "$mirror_pid" 2>/dev/null
            wait "$mirror_pid" 2>/dev/null
            swaymsg focus output "$INTERNAL" >/dev/null
            display_error "The mirror window did not open on $EXTERNAL."
        fi
        exec {layout_lock}>&-
        if kill -0 "$mirror_pid" 2>/dev/null; then
            keep_mirror_visible "$mirror_pid"
            if kill "$mirror_pid" 2>/dev/null; then
                wait "$mirror_pid" 2>/dev/null
                exit 0
            fi
        fi
        wait "$mirror_pid" || display_error "Could not mirror $INTERNAL to $EXTERNAL."
        ;;
    "Both (Extend)")
        pos_options="Right of Laptop\nLeft of Laptop\nAbove Laptop\nBelow Laptop"
        pos_selected=$(printf '%b\n' "$pos_options" | rofi -dmenu -i -p "Position of External?") || exit 0
        case $pos_selected in
            "Right of Laptop"|"Left of Laptop"|"Above Laptop"|"Below Laptop") ;;
            *) exit 0 ;;
        esac

        lock_layout
        enable_both
        stop_mirror
        maximize_modes "$INTERNAL" "$EXTERNAL"
        get_dimensions
        place_outputs "$pos_selected" || display_error "Could not position both displays."

        # Force Workspaces 1-5 to External
        for i in {1..5}; do
            swaymsg workspace $i output "$EXTERNAL"
        done

        # Force Workspaces 6-10 to Laptop (Internal)
        for i in {6..10}; do
            swaymsg workspace $i output "$INTERNAL"
        done
        ;;
    "Refresh: Automatic")
        if message=$("$MODE_HELPER" --set-policy auto --output "$EXTERNAL" 2>&1); then
            notify-send "Display refresh" "$message"
        else
            notify-send -u critical "Display refresh" "${message:-Could not apply automatic refresh; kept the working mode.}"
            exit 1
        fi
        ;;
    "Refresh: Preferred / 60 Hz")
        if message=$("$MODE_HELPER" --set-policy compatibility --output "$EXTERNAL" 2>&1); then
            notify-send "Display refresh" "$message"
        else
            notify-send -u critical "Display refresh" "${message:-Could not apply compatibility refresh; kept the working mode.}"
            exit 1
        fi
        ;;
esac
