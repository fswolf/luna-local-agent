"""The Wake-on-LAN plugin (plugins/wol.py): the socket, the network map and
the ping are fakes, so nothing is sent."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from core import turnctx  # noqa: E402
from plugins import wol  # noqa: E402

TOWER = {"mac": "00:11:22:33:44:01", "ip": "192.168.0.20", "name": "unraid-tower"}
LAPTOP = {"mac": "00:11:22:33:44:02", "ip": "192.168.0.31", "name": "tower-laptop"}
PHONE = {"mac": "da:bb:cc:dd:ee:03", "ip": "192.168.0.44", "name": "pixel"}      # private Wi-Fi address
VM = {"mac": "52:54:00:96:ed:65", "ip": "192.168.0.186", "name": "model-server"}    # QEMU/KVM


class FakeMap:
    def __init__(self, rows):
        self.rows, self.facts = rows, {}

    def devices(self):
        return list(self.rows), 0.0

    def find(self, q):
        q = q.lower()
        exact = [r for r in self.rows if q in (r["ip"], r["mac"])]
        return exact or [r for r in self.rows if all(w in r["name"].lower() for w in q.split())]

    def _remembered(self):
        return self.facts


class Waking(unittest.TestCase):
    def setUp(self):
        self.map = FakeMap([TOWER, LAPTOP, PHONE, VM])
        self.sent, self.up_after, self.checks = [], None, 0
        self.own = {}
        self.real_send = wol.send

        def up(ip):
            self.checks += 1
            return self.up_after is not None and self.checks > self.up_after

        for p in (mock.patch.object(wol, "_map", lambda: ([r for r in self.map.rows if r.get("mac")], self.map)),
                  mock.patch.object(wol, "send", lambda mac, ip="": self.sent.append((mac, ip))),
                  mock.patch.object(wol, "_up", up),
                  mock.patch.object(wol, "settings", lambda: {"devices": dict(self.own)}),
                  mock.patch.object(wol.time, "sleep", lambda s: None),
                  mock.patch("config.USER_NAME", "Ryan")):
            p.start()
            self.addCleanup(p.stop)

    def wake(self, what, **turn):
        with turnctx.begin(**({"source": "typed"} | turn)):
            return wol._wake_device(what)

    def test_the_magic_packet(self):
        p = wol.packet("AA-BB-CC-DD-EE-01")
        self.assertEqual(len(p), 102)
        self.assertEqual(p[:6], b"\xff" * 6)
        self.assertEqual(p[6:12], bytes.fromhex("aabbccddee01"))
        self.assertEqual(p[6:], bytes.fromhex("aabbccddee01") * 16)

    def test_where_it_goes(self):
        self.assertEqual(wol._broadcasts("192.168.0.20"), ["255.255.255.255", "192.168.0.255"])
        self.assertEqual(wol._broadcasts(""), ["255.255.255.255"])
        self.assertEqual(wol._broadcasts("8.8.8.8"), ["255.255.255.255"])             # never a public address

    def test_by_name_from_the_map_and_it_comes_up(self):
        self.up_after = 2                                                          # off, then up on the 3rd check
        got = self.wake("unraid")
        self.assertEqual(self.sent, [("00:11:22:33:44:01", "192.168.0.20")])
        self.assertRegex(got, r"^Sent the wake-up to unraid-tower \(00:11:22:33:44:01\)\. "
                              r"It's up: answering at 192\.168\.0\.20 after \d+ s\.$")

    def test_it_doesnt_come_up(self):
        self.assertEqual(self.wake("192.168.0.20"),
                         "Sent the wake-up to unraid-tower (00:11:22:33:44:01). It hasn't answered in 30 s: "
                         "it may still be starting up, or Wake-on-LAN may be off on it.")

    def test_already_on_sends_nothing_and_says_so_in_the_log(self):
        self.up_after = 0
        logged = []
        with mock.patch.object(wol.logbook, "info", lambda where, msg, *a: logged.append(msg % a)):
            self.assertEqual(self.wake("unraid"), "unraid-tower is already on: it's answering at 192.168.0.20.")
        self.assertIn("unraid-tower is already on at 192.168.0.20: nothing sent", logged)
        self.assertEqual(self.sent, [])

    def test_a_virtual_machine_isnt_sent_anything(self):
        self.assertEqual(self.wake("model-server"),
                         "model-server is a virtual machine: Wake-on-LAN can't start it. "
                         "Start it from the machine it runs on (Unraid's VMs page, or virsh start).")
        self.assertEqual(self.sent, [])
        self.assertIn("  model-server  52:54:00:96:ed:65  last at 192.168.0.186  (a virtual machine: can't be woken)",
                      wol.status())

    def test_a_mac_typed_in(self):
        self.assertIn("Sent the wake-up to 11:22:33:44:55:66", self.wake("wake 11-22-33-44-55-66 please"))
        self.assertIn("I don't know its address", self.wake("11:22:33:44:55:66"))
        self.assertIn("Sent the wake-up to 00:11:22:33:44:01", self.wake("00:11:22:33:44:01"))     # known: watched

    def test_own_names_come_first(self):
        self.own = {"NAS": "00:11:22:33:44:01"}
        self.assertIn("Sent the wake-up to NAS (00:11:22:33:44:01)", self.wake("nas"))
        self.assertEqual(self.sent[-1], ("00:11:22:33:44:01", "192.168.0.20"))    # its address from the map

    def test_a_name_that_fits_two(self):
        self.assertEqual(self.wake("tower"),
                         '"tower" could be more than one device: unraid-tower, tower-laptop. Say which.')
        self.assertEqual(self.sent, [])

    def test_words_said_around_a_name(self):
        self.assertIn("Sent the wake-up to unraid-tower", self.wake("the unraid box"))

    def test_an_address_it_has_no_mac_for(self):
        self.assertEqual(self.wake("192.168.0.99"),
                         "I don't know the MAC address of 192.168.0.99. A machine that's switched off can't be found "
                         "by searching the network, so don't search for it: ask Ryan for its MAC address, or to add it "
                         "to plugins.wol.devices.")

    def test_one_address_failing_doesnt_stop_the_other(self):
        tried = []

        class Sock:
            def __init__(self, *a): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def setsockopt(self, *a): pass

            def sendto(self, data, where):
                tried.append(where[0])
                if where[0] == "255.255.255.255":
                    raise OSError("Network is unreachable")
        with mock.patch.object(wol.socket, "socket", Sock):
            send = self.real_send
            send("00:11:22:33:44:01", "192.168.0.20")                  # no error: the subnet's one went
            self.assertEqual(tried, ["255.255.255.255", "192.168.0.255"])
            with self.assertRaises(OSError):
                send("00:11:22:33:44:01", "")                          # nothing took it

    def test_unknown(self):
        self.assertEqual(self.wake("toaster"),
                         'No device called "toaster" that I know the MAC address of. A machine that\'s switched off '
                         "can't be found by searching the network, so don't search for it: ask Ryan for its MAC "
                         "address, or to add it to plugins.wol.devices.")

    def test_a_fact_that_names_it(self):
        self.map.facts = {"00:11:22:33:44:01": "Ryan's NAS in the basement has MAC 00:11:22:33:44:01"}
        self.assertIn("Sent the wake-up to unraid-tower", self.wake("basement nas"))

    def test_a_phone_on_wifi_is_warned_about(self):
        self.assertIn("(a private Wi-Fi address: Wake-on-LAN almost never works over Wi-Fi)", self.wake("pixel"))

    def test_discord_and_jobs_just_send(self):
        self.assertIn("Sent", self.wake("unraid", source="discord", remote="discord"))
        self.assertIn("Sent", self.wake("unraid", source="job:backup", job="backup", private=False))
        self.assertEqual(len(self.sent), 2)

    def test_stream_chat_cant_reach_it(self):
        from core import chatroom
        self.assertNotIn("wake_device", chatroom.TOOL_CEILING)

    def test_scheduled_jobs_have_it(self):
        from plugins import cron
        self.assertIn("wake_device", cron.DEFAULT_TOOLS)

    def test_status(self):
        self.own = {"NAS": "00:11:22:33:44:09"}
        text = wol.status()
        self.assertIn("  NAS  00:11:22:33:44:09  (plugins.wol.devices)", text)
        self.assertIn("  unraid-tower  00:11:22:33:44:01  last at 192.168.0.20", text)


class Setting(unittest.TestCase):
    def test_bad_macs_in_the_setting_are_left_out(self):
        with mock.patch("config.plugin_settings", lambda n: {"devices": {"nas": "AA-BB-CC-DD-EE-01", "x": "nope"}}):
            self.assertEqual(wol.settings(), {"devices": {"nas": "aa:bb:cc:dd:ee:01"}})


class Tool(unittest.TestCase):
    def test_the_words_she_reads(self):
        import tools

        fn = tools._REGISTRY["wake_device"]["spec"]["function"]
        self.assertEqual(fn["description"],
                         "Wake a computer on the home network (Wake-on-LAN), by its name, IP or MAC address. "
                         "It has to be plugged in, with Wake-on-LAN turned on in its own settings.")


if __name__ == "__main__":
    unittest.main()
