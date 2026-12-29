#!/bin/sh
# Run with: sudo sh ~/.local/opt/tahoe-lock/login/uninstall.sh
set -eu
rm -f /etc/lightdm/lightdm.conf.d/50-tahoe-autologin.conf
gpasswd -d asamai autologin 2>/dev/null || true
echo "Done. The normal LightDM greeter returns on next boot."
