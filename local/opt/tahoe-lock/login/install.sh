#!/bin/sh
# Run with: sudo sh ~/.local/opt/tahoe-lock/login/install.sh
set -eu
here=$(dirname "$(readlink -f "$0")")
groupadd -rf autologin
gpasswd -a asamai autologin
install -d -m 755 /etc/lightdm/lightdm.conf.d
install -m 644 "$here/50-tahoe-autologin.conf" /etc/lightdm/lightdm.conf.d/50-tahoe-autologin.conf
echo "Done. Reboot to use the Tahoe login screen."
