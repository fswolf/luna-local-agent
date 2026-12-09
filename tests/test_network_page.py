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


if __name__ == "__main__":
    unittest.main()
