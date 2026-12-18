"""Behavior checks with fake NetworkManager responses; never touch real Wi-Fi."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("garden", Path(__file__).with_name("menu.py"))
garden = importlib.util.module_from_spec(spec)
spec.loader.exec_module(garden)


def result(stdout="", code=0, stderr=""):
    return subprocess.CompletedProcess([], code, stdout, stderr)


class MenuTests(unittest.TestCase):
    def test_escaped_network_names(self):
        self.assertEqual(garden.fields(r"*:Cafe\: pink\\cream:95:WPA2:AA\:BB"), ["*", "Cafe: pink\\cream", "95", "WPA2", "AA:BB"])

    def test_names_cannot_inject_markup_or_menu_metadata(self):
        self.assertEqual(garden.safe('<Cafe & tea>\x00\x1e\n'), '&lt;Cafe &amp; tea&gt;   ')

    def test_connected_access_point_wins_over_stronger_duplicate(self):
        with patch.object(garden, "nm", side_effect=[
            result("wlan0:wifi:connected\nwlan1:wifi:disconnected\n"), result("enabled\n"),
            result(" :Garden:99:WPA2:AA\\:BB\n*:Garden:60:WPA2:CC\\:DD\n :Tea:72:--:EE\\:FF\n"),
        ]):
            iface, radio, aps = garden.snapshot()
        self.assertEqual(iface, "wlan0")
        self.assertTrue(radio)
        self.assertEqual(len(aps), 2)
        self.assertEqual(aps[0]["bssid"], "CC:DD")
        self.assertTrue(aps[0]["active"])

    def test_disabled_wifi_still_has_enable_action(self):
        with patch.object(garden, "nm", side_effect=[result("wlan0:wifi:unavailable\n"), result("disabled\n")]) as nm:
            iface, radio, aps = garden.snapshot()
        self.assertEqual(nm.call_count, 2)
        actions = [row["action"] for row in garden.menu_rows(iface, radio, aps)]
        self.assertIn("toggle", actions)
        self.assertNotIn("scan", actions)

    def test_no_adapter_keeps_other_settings_accessible(self):
        with patch.object(garden, "nm", side_effect=[result("eth0:ethernet:connected\n"), result("enabled\n")]):
            iface, radio, aps = garden.snapshot()
        self.assertIsNone(iface)
        self.assertIn("advanced", [r["action"] for r in garden.menu_rows(iface, radio, aps)])

    def test_vpn_profiles_show_active_state_and_escaped_names(self):
        with patch.object(garden, "nm", side_effect=[
            result("wifi-id:Home:802-11-wireless\nfirst-id:Work\\: VPN:vpn\nsecond-id:Personal:vpn\n"),
            result("second-id\n"),
        ]):
            profiles = garden.vpn_profiles()
        self.assertEqual(profiles, [
            dict(uuid="second-id", name="Personal", active=True),
            dict(uuid="first-id", name="Work: VPN", active=False),
        ])
        rows = garden.menu_rows(None, False, [], profiles)
        self.assertEqual(rows[0]["action"], "vpn_list")
        vpn_rows = garden.vpn_menu_rows(profiles)
        self.assertEqual(vpn_rows[0]["action"], "vpn")
        self.assertEqual(vpn_rows[1]["action"], "vpn")
        self.assertEqual(vpn_rows[2]["action"], "import_vpn")
        self.assertEqual(vpn_rows[3]["action"], "remove_vpn")
        self.assertTrue(vpn_rows[0]["active"])

    def test_many_wifi_networks_stay_in_searchable_wifi_menu(self):
        aps = [dict(ssid=f"Cafe {i}", security="WPA2", signal=80 - i, active=i == 0) for i in range(30)]
        overview = garden.menu_rows("wlan0", True, aps)
        self.assertEqual([row["action"] for row in overview].count("wifi_list"), 1)
        self.assertFalse(any(row["action"] == "connect" for row in overview))
        wifi_rows = garden.wifi_menu_rows(aps)
        self.assertEqual(sum(row["action"] == "connect" for row in wifi_rows), 30)
        self.assertEqual([row["action"] for row in wifi_rows[:5]], ["connect"] * 5)

    def test_overview_groups_vpn_actions_in_submenu(self):
        ap = dict(ssid="Garden", signal=80, security="WPA2", active=True)
        vpn = dict(uuid="saved-uuid", name="VPN", active=False)
        actions = [row["action"] for row in garden.menu_rows("wlan0", True, [ap], [vpn])]
        self.assertEqual(actions, ["wifi_list", "vpn_list", "toggle", "advanced"])

    def test_first_vpn_can_be_imported_from_empty_submenu(self):
        overview = garden.menu_rows(None, False, [])
        self.assertIn("vpn_list", [row["action"] for row in overview])
        self.assertNotIn("import_vpn", [row["action"] for row in overview])
        self.assertEqual([row["action"] for row in garden.vpn_menu_rows([])], ["import_vpn", "back"])

    def test_preview_can_open_wifi_chooser_without_connecting(self):
        ap = dict(ssid="Garden", bssid="AA:BB", signal=80, security="WPA2", active=False)
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"XDG_RUNTIME_DIR": directory}), patch.object(sys, "argv", ["menu.py", "--preview"]), patch.object(garden, "snapshot", return_value=("wlan0", True, [ap])), patch.object(garden, "vpn_profiles", return_value=[]), patch.object(garden, "rofi", side_effect=[0, 0]) as rofi, patch.object(garden, "connect") as connect:
            garden.main()
        self.assertEqual(rofi.call_count, 2)
        self.assertIn("Search nearby Wi-Fi", rofi.call_args.args[0])
        connect.assert_not_called()

    def test_vpn_action_uses_profile_uuid(self):
        profile = dict(uuid="saved-uuid", name="VPN", active=False)
        with patch.object(garden, "nm", return_value=result()) as nm, patch.object(garden, "notify"):
            garden.set_vpn_connection(profile)
        nm.assert_called_once_with("connection", "up", "uuid", "saved-uuid")
        profile["active"] = True
        with patch.object(garden, "nm", return_value=result()) as nm, patch.object(garden, "notify"):
            garden.set_vpn_connection(profile)
        nm.assert_called_once_with("connection", "down", "uuid", "saved-uuid")

    def test_remove_one_of_two_same_name_vpns_by_uuid(self):
        profiles = [
            dict(uuid="11111111-aaaa", name="Office", active=False),
            dict(uuid="22222222-bbbb", name="Office", active=False),
        ]
        with patch.object(garden, "rofi", return_value=1) as rofi, patch.object(garden.subprocess, "run", return_value=result()) as confirm, patch.object(garden, "nm", return_value=result()) as nm, patch.object(garden, "notify"):
            self.assertTrue(garden.remove_vpn(profiles))
        self.assertIn("11111111", rofi.call_args.args[1][0]["label"])
        self.assertIn("22222222", rofi.call_args.args[1][1]["label"])
        confirm.assert_called_once()
        nm.assert_called_once_with("connection", "delete", "uuid", "22222222-bbbb")

    def test_remove_vpn_requires_confirmation_and_disconnection(self):
        inactive = [dict(uuid="saved-uuid", name="Office", active=False)]
        with patch.object(garden, "rofi", return_value=0), patch.object(garden.subprocess, "run", return_value=result(code=1)), patch.object(garden, "nm") as nm:
            self.assertFalse(garden.remove_vpn(inactive))
        nm.assert_not_called()
        active = [dict(uuid="active-uuid", name="Office", active=True)]
        with patch.object(garden, "rofi", return_value=0), patch.object(garden.subprocess, "run") as confirm, patch.object(garden, "nm") as nm, patch.object(garden, "notify"):
            self.assertFalse(garden.remove_vpn(active))
        confirm.assert_not_called()
        nm.assert_not_called()

    def test_import_cancel_does_not_change_connections(self):
        with patch.object(garden.subprocess, "run", return_value=result(code=1)), patch.object(garden, "nm") as nm:
            self.assertFalse(garden.import_vpn())
        nm.assert_not_called()

    def test_import_ovpn_then_connects_by_uuid(self):
        uuid = "12345678-1234-1234-1234-123456789abc"
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "my vpn.ovpn"
            profile.write_text("client\n")
            with patch.object(garden.subprocess, "run", return_value=result(str(profile) + "\n")), patch.object(garden, "nm", return_value=result(f"Connection 'my vpn' ({uuid}) successfully added.\n")) as nm, patch.object(garden, "set_vpn_connection") as connect, patch.object(garden, "notify"):
                self.assertTrue(garden.import_vpn())
            nm.assert_called_once_with("connection", "import", "type", "openvpn", "file", str(profile))
            connect.assert_called_once_with(dict(uuid=uuid, name="my vpn", active=False))

    def test_cancel_password_never_attempts_connection(self):
        ap = dict(ssid="Garden", bssid="AA:BB", security="WPA2", active=False)
        with patch.object(garden, "saved_profile", return_value=None), patch.object(garden, "rofi", return_value=None), patch.object(garden, "nm") as nm:
            garden.connect("wlan0", ap)
        nm.assert_not_called()

    def test_new_password_is_passed_through_stdin(self):
        ap = dict(ssid="Garden", bssid="AA:BB", security="WPA2", active=False)
        with patch.object(garden, "saved_profile", return_value=None), patch.object(garden, "rofi", return_value="private secret"), patch.object(garden, "notify"), patch.object(garden, "nm", return_value=result()) as nm:
            garden.connect("wlan0", ap)
        self.assertNotIn("private secret", nm.call_args.args)
        self.assertEqual(nm.call_args.kwargs["secret"], "private secret\n")
        self.assertIn("--ask", nm.call_args.args)

    def test_saved_connection_uses_uuid_without_reprompt(self):
        ap = dict(ssid="Garden", bssid="AA:BB", security="WPA2", active=False)
        with patch.object(garden, "saved_profile", return_value="saved-uuid"), patch.object(garden, "rofi") as rofi, patch.object(garden, "notify"), patch.object(garden, "nm", return_value=result()) as nm:
            garden.connect("wlan0", ap)
        rofi.assert_not_called()
        self.assertEqual(nm.call_args.args, ("connection", "up", "uuid", "saved-uuid", "ifname", "wlan0"))

    def test_saved_password_retry_is_cancelable(self):
        ap = dict(ssid="Garden", bssid="AA:BB", security="WPA2", active=False)
        with patch.object(garden, "saved_profile", return_value="uuid"), patch.object(garden, "rofi", return_value=None), patch.object(garden, "notify"), patch.object(garden, "nm", return_value=result(code=1, stderr="Secrets were required")) as nm:
            garden.connect("wlan0", ap)
        self.assertEqual(nm.call_count, 1)

    def test_selecting_current_network_only_shows_details(self):
        ap = dict(ssid="Garden", active=True)
        with patch.object(garden, "details") as details, patch.object(garden, "nm") as nm:
            garden.connect("wlan0", ap)
        details.assert_called_once_with("wlan0")
        nm.assert_not_called()


if __name__ == "__main__":
    unittest.main()
