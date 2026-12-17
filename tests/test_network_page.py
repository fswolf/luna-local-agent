"""The network map page (web/network_web.py): grouped by subnet, look now."""
import ipaddress
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from tests.offline import FAKE  # noqa: F401
import config
from senses import netmap
from tools import network
from web import network_web


class NetworkPage(unittest.TestCase):
    def setUp(self):
        network_web._nets_cache.update(at=0.0, nets=[])
        self.addCleanup(lambda: network_web._nets_cache.update(at=0.0, nets=[]))
        self.dir = tempfile.mkdtemp()
        p = [mock.patch.object(netmap, "DB_FILE", os.path.join(self.dir, "netmap.db")),
             mock.patch.object(network, "_local_nets", lambda mine="": [("192.168.0.59", ipaddress.ip_network("192.168.0.0/24"))]),
             mock.patch.object(network, "_my_ip", lambda: "192.168.0.59"),
             mock.patch.object(netmap, "_sweep_nets", lambda: [ipaddress.ip_network("10.20.0.0/24")]),
             mock.patch.object(netmap, "_remembered", lambda: {}),
             mock.patch.object(config, "NETMAP_ENABLED", True, create=True)]
        for x in p:
            x.start()
            self.addCleanup(x.stop)

    def test_nothing_yet(self):
        out = network_web.listing()
        self.assertEqual(out["devices"], [])
        self.assertTrue(out["enabled"])

    def test_grouped_by_subnet(self):
        netmap.record({"192.168.0.2": {"mac": "aa:bb:cc:dd:ee:02", "name": "tv"}}, now=time.time() - 60)
        netmap.record({"192.168.0.2": {"mac": "aa:bb:cc:dd:ee:02", "name": "tv"},
                       "192.168.0.3": {"mac": "aa:bb:cc:dd:ee:03", "name": ""}})
        netmap.record_answers({"10.20.0.9": {"ports": [5060], "said": "Mitel"}}, alert=False, subnet="10.20.0.0/24")
        out = network_web.listing()
        nets = {s["net"]: s for s in out["subnets"]}
        self.assertEqual(nets["192.168.0.0/24"]["count"], 2)
        self.assertEqual(nets["192.168.0.0/24"]["label"], "your network")
        self.assertEqual(nets["10.20.0.0/24"]["count"], 1)
        phone = next(d for d in out["devices"] if d["ip"] == "10.20.0.9")
        self.assertEqual(phone["mac"], "")
        self.assertEqual(phone["ports"], [{"port": 5060, "name": "sip"}])
        self.assertTrue(next(d for d in out["devices"] if d["ip"] == "192.168.0.3")["new"])

    def test_look_needs_the_key_and_the_map(self):
        code, _k, body = network_web.handle("POST", "/api", json.dumps({"do": "look"}).encode())
        self.assertEqual(code, 403)
        with mock.patch.object(config, "NETMAP_ENABLED", False):
            ok, msg = network_web._act({"do": "look"})
        self.assertFalse(ok)
        with mock.patch.object(netmap, "look", lambda: []):
            ok, _msg = network_web._act({"do": "look"})
        self.assertTrue(ok)



class Watching(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        p = mock.patch.object(netmap, "DB_FILE", os.path.join(self.dir, "netmap.db"))
        p.start()
        self.addCleanup(p.stop)
        netmap.record({"192.168.0.98": {"mac": "aa:bb:cc:dd:ee:98", "name": "UnraidTower"}})
        self.told = []
        t = mock.patch.object(netmap, "_tell_watch", lambda w, how, now: self.told.append((w["mac"], how)))
        t.start()
        self.addCleanup(t.stop)

    def check(self, alive):
        with mock.patch.object(netmap, "_alive", return_value=alive):
            return netmap.check_watched()

    def test_down_after_two_misses_then_back(self):
        netmap.watch("aa:bb:cc:dd:ee:98", "the NAS")
        self.check(True)
        self.assertEqual(netmap.watched()[0]["up"], 1)
        self.check(False)
        self.assertEqual(self.told, [])                     # one miss isn't down
        self.check(False)
        self.assertEqual(self.told, [("aa:bb:cc:dd:ee:98", "down")])
        self.check(False)
        self.assertEqual(len(self.told), 1)                 # said once
        self.check(True)
        self.assertEqual(self.told[-1], ("aa:bb:cc:dd:ee:98", "up"))
        self.assertIn("the NAS", netmap._what(netmap.watched()[0]))

    def test_down_from_the_start_isnt_news(self):
        netmap.watch("aa:bb:cc:dd:ee:98")
        self.check(False)
        self.check(False)
        self.assertEqual(self.told, [])                     # never seen up: no "went down"
        self.assertEqual(netmap.watched()[0]["up"], 0)

    def test_the_tool_finds_watches_and_stops(self):
        from tools import network as nw
        with mock.patch.object(config, "NETMAP_WATCH_EVERY", 5, create=True):
            out = nw._watch_device("unraid", label="the NAS")
        self.assertIn("Watching the NAS", out)
        self.assertIn("the NAS", nw._watch_device())
        self.assertIn("Stopped", nw._watch_device("192.168.0.98", stop=True))
        self.assertIn("Nothing is watched", nw._watch_device())
        self.assertIn("Nothing on the network map", nw._watch_device("toaster"))

    def test_the_page_watches_by_key(self):
        later = mock.patch.object(netmap, "check_watched")
        later.start()
        self.addCleanup(later.stop)
        ok, _m = network_web._act({"do": "watch", "key_of": "aa:bb:cc:dd:ee:98"})
        self.assertTrue(ok)
        self.assertEqual(len(netmap.watched()), 1)
        ok, _m = network_web._act({"do": "watch", "key_of": "nope"})
        self.assertFalse(ok)
        network_web._act({"do": "unwatch", "key_of": "aa:bb:cc:dd:ee:98"})
        self.assertEqual(netmap.watched(), [])

    def test_the_page_forgets_a_device_and_its_watch(self):
        later = mock.patch.object(netmap, "check_watched")
        later.start()
        self.addCleanup(later.stop)
        network_web._act({"do": "watch", "key_of": "aa:bb:cc:dd:ee:98"})
        ok, message = network_web._act({"do": "forget", "key_of": "aa:bb:cc:dd:ee:98"})
        self.assertTrue(ok, message)
        self.assertNotIn("aa:bb:cc:dd:ee:98", [d["mac"] for d in netmap.devices()[0]])
        self.assertEqual(netmap.watched(), [])
        self.assertFalse(network_web._act({"do": "forget", "key_of": "aa:bb:cc:dd:ee:98"})[0])


if __name__ == "__main__":
    unittest.main()
