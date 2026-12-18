# Network menu

A flat black, square NetworkManager menu with soft pink accents, signal
strength, connected status, a search field, saved VPN profiles, and a matching
masked Wi-Fi password prompt.

Right-click the Wi-Fi icon in Waybar, or search for **Wi-Fi Garden** in the app
launcher. Left-click opens network details; choose **Network Settings…** inside the
menu for the full connection editor.

The first screen is a short overview. Choose **Wi-Fi networks…** to search nearby
networks by name, refresh the scan, or disconnect Wi-Fi. Selecting the current
network shows its details. Longer lists scroll, with networks
listed before menu actions. Press Esc or choose **Back to overview** to return.

Open **VPN…** from the first screen, then choose **Import OpenVPN file…** and an existing
`.ovpn` file to import it into NetworkManager and attempt to connect. This submenu
is available even when no VPNs are saved. Saved profiles also appear here to
connect or disconnect. If the VPN needs credentials or
certificate settings, use **Network Settings…** to edit it. You only need to
import a file once.

To remove a duplicate, open **VPN…**, choose **Remove saved VPN…**, select
the profile by name and short ID, and confirm. The menu deletes only that saved
NetworkManager VPN profile. Disconnect an active VPN before removing it.

The overview also has a Wi-Fi radio toggle and **Network Settings…**. Open
**Wi-Fi details** from the Wi-Fi list. The connection editor handles enterprise
credentials, hidden networks, and Ethernet.
Opening the garden only reads status; network changes happen when you select
an action. Wi-Fi passwords are passed to nmcli through stdin.

The theme lives in `~/.config/rofi/network.rasi`. The black panel opens
near the right end of the topbar and sizes to its content. It matches the
topbar: square corners, JetBrains Mono text, a `#4a303f` hairline outline,
white labels, muted pink-grey descriptions, soft pink accents and square icon
tiles from `icons/`. The selected row uses a dark plum fill with a pink
border. A pink tile with a checkmark identifies active connections. Long
labels are truncated with an ellipsis so both lines stay inside each row.

Run a preview that cannot execute selected actions:

```sh
/usr/bin/python3 ~/.config/network-menu/menu.py --preview
```

Run the behavior checks without touching the real network:

```sh
/usr/bin/python3 ~/.config/network-menu/test_menu.py
```

The pre-change Waybar configuration is in the directory named by `latest-backup`.
To restore the old network button, copy its `network` section from `waybar-config`
back into `~/.config/waybar/config` and reload Waybar with `pkill -USR2 -x waybar`.
