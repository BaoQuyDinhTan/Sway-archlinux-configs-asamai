#!/usr/bin/env bash
# Usage: theme.sh [dark|subtle|current] [--prepare] — reapply the fixed dark style.
set -euo pipefail
exec /usr/bin/python3 "$HOME/.config/desktop-theme/theme.py" "$@"
