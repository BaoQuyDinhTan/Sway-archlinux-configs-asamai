#!/usr/bin/python3
"""A small Rofi front end for NetworkManager; no background service needed."""

import argparse
import fcntl
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HOME = Path.home()
THEME = HOME / ".config/rofi/network.rasi"
ICONS = Path(__file__).with_name("icons")
ACTION_ICONS = {
    "wifi_list": "wifi", "connect": "wifi", "vpn_list": "shield",
    "vpn": "shield", "import_vpn": "import", "remove_vpn": "trash",
    "toggle": "power", "disconnect": "disconnect", "advanced": "settings",
    "details": "info", "scan": "refresh", "back": "back",
}
ENV = {**os.environ, "LC_ALL": "C", "NO_COLOR": "1"}


def nm(*args, secret=None):
    try:
        return subprocess.run(
            ["nmcli", "--colors", "no", "--wait", "30", *args],
            input=secret, capture_output=True, text=True, env=ENV, timeout=40,
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 1, "", "NetworkManager took too long. Please try again.")


def fields(line):
    """Split nmcli's escaped terse fields, including colons in SSIDs/BSSIDs."""
    result, value, escaped = [], [], False
    for char in line:
        if escaped:
            value.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            result.append("".join(value))
            value = []
        else:
            value.append(char)
    if escaped:
        value.append("\\")
    return result + ["".join(value)]


def safe(value):
    return html.escape("".join(c if c.isprintable() else " " for c in value))


def notify(message):
    subprocess.run(["notify-send", "--app-name=Wi-Fi garden", "--icon=network-wireless", "Wi-Fi garden ♡", message], check=False)


def rofi(message, rows=None, password=False, title="Network"):
    command = [
        "rofi", "-no-config", "-theme", str(THEME), "-dmenu", "-i",
        "-no-sort", "-show-icons", "-disable-history", "-hover-select",
    ]
    if password:
        command += ["-password", "-theme-str", f'''
            window {{ height: 148px; }}
            mainbox {{ children: [ inputbar, listview ]; spacing: 0px; }}
            listview {{ enabled: false; }}
            inputbar {{
                children: [ textbox-title, textbox-connection, entry ];
                orientation: vertical;
                spacing: 8px;
                margin: 0px;
                padding: 0px;
                border: 0px;
                background-color: transparent;
            }}
            textbox-title {{ content: "Network password"; }}
            textbox-connection {{
                content: {json.dumps(message, ensure_ascii=False)};
                markup: true;
                expand: false;
                padding: 0px 2px 0px 10px;
            }}
            entry {{
                placeholder: "Enter password…";
                padding: 8px 10px;
                border: 1px;
                border-color: #4a303f;
                border-radius: 0px;
                background-color: #100b0e;
            }}
        ''']
    else:
        row_count = len(rows or [])
        height = 138 + 64 * min(7, row_count) + 18 * message.count("\n")
        command += [
            "-p", "", "-mesg", message,
            "-no-custom", "-format", "i", "-markup-rows", "-sep", "\x1e", "-eh", "2",
            "-theme-str", (
                f"window {{ height: {height}px; }} "
                f"textbox-title {{ content: {json.dumps(title)}; }} "
                f"listview {{ scrollbar: {'true' if row_count > 7 else 'false'}; }}"
            ),
        ]
        active = [str(i) for i, row in enumerate(rows or []) if row.get("active")]
        if active:
            command += ["-a", ",".join(active)]
    content = "\x1e".join(
        row["label"] + "\0icon\x1f" + str(ICONS / (
            "connected.svg" if row.get("active") else
            ACTION_ICONS.get(row.get("action"), "info") + ".svg"
        ))
        for row in rows or []
    )
    result = subprocess.run(command, input=content, capture_output=True, text=True)
    if result.returncode != 0:
        return None
    return result.stdout.rstrip("\n") if password else int(result.stdout.strip())


def card(title, detail):
    return (
        f'<b>{safe(title)}</b>'
        f'\n<span size="small" foreground="#c9b7c1">{safe(detail)}</span>'
    )


def snapshot():
    devices = nm("-t", "-e", "yes", "-f", "DEVICE,TYPE,STATE", "device", "status")
    if devices.returncode:
        raise RuntimeError(devices.stderr.strip())
    wifi = [fields(line) for line in devices.stdout.splitlines() if len(fields(line)) == 3 and fields(line)[1] == "wifi"]
    wifi.sort(key=lambda d: d[2] != "connected")
    iface = wifi[0][0] if wifi else None
    radio = nm("-t", "-f", "WIFI", "radio").stdout.strip() == "enabled"
    aps = []
    if iface and radio:
        scan = nm("-t", "-e", "yes", "-f", "IN-USE,SSID,SIGNAL,SECURITY,BSSID", "device", "wifi", "list", "ifname", iface, "--rescan", "no")
        if scan.returncode:
            raise RuntimeError(scan.stderr.strip())
        for line in scan.stdout.splitlines():
            parts = fields(line)
            if len(parts) != 5 or not parts[1]:
                continue
            active, ssid, signal, security, bssid = parts
            aps.append(dict(active=active == "*", ssid=ssid, signal=int(signal), security=security, bssid=bssid))
    aps.sort(key=lambda ap: (not ap["active"], -ap["signal"], ap["ssid"].casefold()))
    unique = {}
    for ap in aps:
        unique.setdefault((ap["ssid"], ap["security"]), ap)
    return iface, radio, list(unique.values())


def vpn_profiles():
    """List saved VPN connections and mark only the profiles active right now."""
    saved = nm("-t", "-e", "yes", "-f", "UUID,NAME,TYPE", "connection", "show")
    active = nm("-t", "-e", "yes", "-f", "UUID", "connection", "show", "--active")
    if saved.returncode or active.returncode:
        return []
    active_uuids = set(active.stdout.splitlines())
    profiles = []
    for line in saved.stdout.splitlines():
        parts = fields(line)
        if len(parts) == 3 and parts[2] == "vpn":
            profiles.append(dict(uuid=parts[0], name=parts[1], active=parts[0] in active_uuids))
    return sorted(profiles, key=lambda profile: (not profile["active"], profile["name"].casefold()))


def menu_rows(iface, radio, aps, vpns=()):
    rows = []
    if iface and radio:
        connected = next((ap for ap in aps if ap["active"]), None)
        status = f'Connected to {connected["ssid"]}' if connected else f'{len(aps)} nearby'
        rows.append(dict(label=card("Wi-Fi networks…", status), action="wifi_list"))
    elif iface:
        rows.append(dict(label=card("Turn Wi-Fi on", "Show nearby wireless networks"), action="toggle"))
    active = sum(profile["active"] for profile in vpns)
    rows.append(dict(label=card("VPN…", f'{len(vpns)} saved · {active} connected'), action="vpn_list"))
    if iface and radio:
        rows.append(dict(label=card("Turn Wi-Fi off", "Radio power"), action="toggle"))
    rows.append(dict(label=card("Network Settings…", "Profiles & Ethernet"), action="advanced"))
    return rows


def wifi_menu_rows(aps):
    rows = []
    for ap in aps:
        secure = ap["security"] not in ("", "--")
        status = "Connected" if ap["active"] else ("Secured" if secure else "Open network")
        bars = "▂▄▆█"[:max(1, min(4, (ap["signal"] + 24) // 25))]
        rows.append(dict(label=card(ap["ssid"], f'{status}   ·   {bars} {ap["signal"]}%'), action="connect", ap=ap, active=ap["active"]))
    if any(ap["active"] for ap in aps):
        rows.append(dict(label=card("Wi-Fi details", "Address, signal, and connection status"), action="details"))
        rows.append(dict(label=card("Disconnect Wi-Fi", "Leave the current wireless network"), action="disconnect"))
    rows.append(dict(label=card("Look for networks", "Refresh the Wi-Fi list"), action="scan"))
    rows.append(dict(label=card("Back to overview", "Return to network actions"), action="back"))
    return rows


def vpn_menu_rows(vpns):
    rows = []
    for profile in vpns:
        status = "Connected" if profile["active"] else "Connect"
        rows.append(dict(label=card(profile["name"], f'{status} · ID {profile["uuid"][:8]}'), action="vpn", vpn=profile, active=profile["active"]))
    rows.append(dict(label=card("Import OpenVPN file…", "Add a .ovpn file and connect"), action="import_vpn"))
    if vpns:
        rows.append(dict(label=card("Remove saved VPN…", "Delete a profile"), action="remove_vpn"))
    rows.append(dict(label=card("Back to overview", "Return to network actions"), action="back"))
    return rows


def set_vpn_connection(profile):
    if profile["active"]:
        result = nm("connection", "down", "uuid", profile["uuid"])
        notify(f'Disconnected from {profile["name"]}.' if result.returncode == 0 else "Could not disconnect the VPN.")
    else:
        notify(f'Connecting to {profile["name"]}…')
        result = nm("connection", "up", "uuid", profile["uuid"])
        if result.returncode:
            notify("Could not connect the VPN. Check its credentials in Network Settings.")
        else:
            notify(f'Connected to {profile["name"]} ♡')


def remove_vpn(profiles):
    """Remove one saved VPN by UUID after the user chooses and confirms it."""
    rows = []
    for profile in profiles:
        status = "Connected · Disconnect first" if profile["active"] else "Saved VPN"
        rows.append(dict(label=card(profile["name"], f'{status} · ID {profile["uuid"][:8]}'), vpn=profile))
    choice = rofi("Match the profile ID if names are identical.", rows, title="Remove saved VPN")
    if choice is None:
        return False
    profile = rows[choice]["vpn"]
    if profile["active"]:
        notify("Disconnect this VPN before removing its saved profile.")
        return False
    confirmation = subprocess.run([
        "zenity", "--question", "--title=Remove saved VPN",
        f'--text=Remove <b>{safe(profile["name"])}</b> (ID {safe(profile["uuid"][:8])})?\nThis deletes its saved NetworkManager profile.',
        "--ok-label=Remove VPN", "--cancel-label=Keep VPN",
    ], check=False)
    if confirmation.returncode:
        return False
    result = nm("connection", "delete", "uuid", profile["uuid"])
    if result.returncode:
        notify("Could not remove the VPN profile. Try again in Network Settings.")
        return False
    notify(f'Removed saved VPN {profile["name"]}.')
    return True


def import_vpn():
    picker = subprocess.run([
        "zenity", "--file-selection", "--title=Choose an OpenVPN profile",
        "--file-filter=OpenVPN profiles | *.ovpn *.OVPN",
    ], capture_output=True, text=True)
    if picker.returncode:
        return False
    path = Path(picker.stdout.rstrip("\n"))
    if path.suffix.lower() != ".ovpn" or not path.is_file():
        notify("Choose an existing .ovpn file.")
        return False
    result = nm("connection", "import", "type", "openvpn", "file", str(path))
    if result.returncode:
        notify("Could not import the OpenVPN file. Check the file and try again.")
        return False
    match = re.search(r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b", result.stdout)
    if match:
        notify("OpenVPN profile imported. Connecting…")
        set_vpn_connection(dict(uuid=match.group(), name=path.stem, active=False))
    else:
        notify("OpenVPN profile imported. Select it from the menu to connect.")
    return True


def saved_profile(ssid):
    result = nm("-t", "-e", "yes", "-f", "UUID,TYPE", "connection", "show")
    for line in result.stdout.splitlines():
        parts = fields(line)
        if len(parts) == 2 and parts[1] == "802-11-wireless":
            profile = nm("-e", "no", "-g", "802-11-wireless.ssid", "connection", "show", "uuid", parts[0])
            if profile.returncode == 0 and profile.stdout.rstrip("\n") == ssid:
                return parts[0]
    return None


def connect(iface, ap):
    if ap["active"]:
        details(iface)
        return
    uuid = saved_profile(ap["ssid"])
    if "802.1X" in ap["security"] or "EAP" in ap["security"]:
        if not uuid:
            notify("This network needs enterprise credentials. Add them in Network Settings.")
            subprocess.Popen(["nm-connection-editor"], start_new_session=True)
            return
    command = ["connection", "up", "uuid", uuid, "ifname", iface] if uuid else ["device", "wifi", "connect", ap["bssid"], "ifname", iface]
    secured = ap["security"] not in ("", "--")
    secret = None
    if secured and not uuid:
        secret = rofi(f'Joining <b>{safe(ap["ssid"])}</b>', password=True)
        if secret is None or not secret:
            return
    notify(f'Connecting to {ap["ssid"]}…')
    # --ask reads secrets from stdin: the password never enters the process arguments.
    result = nm(*(["--ask"] if secret is not None else []), *command, secret=(secret + "\n") if secret is not None else None)
    if result.returncode and uuid and secured and any(word in result.stderr.lower() for word in ("secret", "password", "authentication")):
        secret = rofi(f'<b>{safe(ap["ssid"])}</b> needs its password again.', password=True)
        if secret is None or not secret:
            return
        result = nm("--ask", *command, secret=secret + "\n")
    if result.returncode:
        # Do not repeat command output from a password exchange in notifications.
        notify("Could not connect. Check the password and signal, or open Network Settings.")
    else:
        notify(f'Connected to {ap["ssid"]} ♡')


def details(iface):
    result = nm("-t", "-e", "yes", "-f", "GENERAL.DEVICE,GENERAL.TYPE,GENERAL.STATE,GENERAL.CONNECTION,IP4.ADDRESS", "device", "show", *([iface] if iface else []))
    if result.returncode:
        notify("Connection details are unavailable.")
        return
    text = []
    labels = {"GENERAL.DEVICE": "Interface", "GENERAL.TYPE": "Type", "GENERAL.STATE": "Status", "GENERAL.CONNECTION": "Network"}
    for line in result.stdout.splitlines():
        parts = fields(line)
        if len(parts) >= 2:
            key, value = parts[0], ":".join(parts[1:])
            label = "Address" if key.startswith("IP4.ADDRESS") else labels.get(key, key)
            text.append(f'<b>{label}</b>  {safe(value)}')
    rofi("\n".join(text), [dict(label=card("Back to networks", "Return to the Wi-Fi list"))], title="Wi-Fi details")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="Show the menu without executing any selected action")
    parser.add_argument("--inspect", action="store_true", help="Read status as JSON without opening a menu")
    args = parser.parse_args()
    # Avoid stacked menus on repeated clicks. The lock is released automatically.
    with open(Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / f"wifi-garden-{os.getuid()}.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        run_menu(args)


def run_menu(args):
    view = "overview"
    while True:
        iface, radio, aps = snapshot()
        vpns = vpn_profiles()
        if view == "wifi" and (not iface or not radio):
            view = "overview"
        if view == "wifi":
            rows = wifi_menu_rows(aps)
        elif view == "vpn":
            rows = vpn_menu_rows(vpns)
        else:
            rows = menu_rows(iface, radio, aps, vpns)
        if args.inspect:
            print(json.dumps(dict(interface=iface, enabled=radio, networks=aps, vpns=vpns, rows=rows), ensure_ascii=False, indent=2))
            return
        connected = next((ap for ap in aps if ap["active"]), None)
        connected_vpns = [profile for profile in vpns if profile["active"]]
        title = "Network"
        if view == "wifi":
            title = "Wi-Fi"
            message = "Search nearby Wi-Fi by name."
        elif view == "vpn":
            title = "VPN"
            message = "Select a saved profile or import an OpenVPN file."
        elif connected_vpns:
            extra = f' +{len(connected_vpns) - 1}' if len(connected_vpns) > 1 else ''
            wifi_status = f' · Wi-Fi <b>{safe(connected["ssid"])}</b>' if connected else ''
            message = f'VPN <b>{safe(connected_vpns[0]["name"])}</b>{extra}{wifi_status}'
        elif connected:
            message = "Wi-Fi on"
        elif not iface:
            message = "No Wi-Fi adapter found"
        elif not radio:
            message = "Wi-Fi off"
        else:
            message = "Wi-Fi on · Not connected"
        choice = rofi(message, rows, title=title)
        if choice is None:
            if view != "overview":
                view = "overview"
                continue
            return
        row = rows[choice]
        action = row["action"]
        if action == "wifi_list":
            view = "wifi"
            continue
        if action == "vpn_list":
            view = "vpn"
            continue
        if action == "back":
            view = "overview"
            continue
        if args.preview:
            return
        if action == "advanced":
            subprocess.Popen(["nm-connection-editor"], start_new_session=True)
            return
        if action == "import_vpn":
            if import_vpn():
                view = "vpn"
            continue
        if action == "remove_vpn":
            remove_vpn(vpns)
            continue
        if action == "vpn":
            set_vpn_connection(row["vpn"])
            return
        if action == "details":
            details(iface)
        elif action == "connect":
            connect(iface, row["ap"])
            return
        else:
            if action == "scan":
                notify("Looking for nearby networks…")
                result = nm("device", "wifi", "list", "ifname", iface, "--rescan", "yes")
            elif action == "toggle":
                result = nm("radio", "wifi", "off" if radio else "on")
            else:
                result = nm("device", "disconnect", iface)
            if result.returncode:
                notify(result.stderr.strip() or "NetworkManager could not complete that action.")
            if action == "disconnect":
                return


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError) as error:
        print(f"Wi-Fi garden: {error}", file=sys.stderr)
        notify("The network menu could not open. Check that NetworkManager is running.")
        sys.exit(1)
