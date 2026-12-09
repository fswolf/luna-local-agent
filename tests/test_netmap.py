"""The network map (senses/netmap.py): looks recorded, new devices noticed,
the map read back, and find_device answering for what's off.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

import config  # noqa: E402
from senses import netmap  # noqa: E402
from tools import network  # noqa: E402

TOWER, TV, PLUG = "aa:00:00:00:00:01", "aa:00:00:00:00:02", "aa:00:00:00:00:03"


def look(*rows):
    return {ip: {"mac": mac, "name": name} for ip, mac, name in rows}


class Map(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [mock.patch.object(netmap, "DB_FILE", os.path.join(self.tmp.name, "netmap.db")),
                        mock.patch.object(config, "NETMAP_ENABLED", True, create=True),
                        mock.patch.object(netmap, "_remembered", lambda: {}),
                        mock.patch.object(netmap, "_tell", lambda new: self.told.extend(new))]
        self.told = []
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def scan(self, found):
        with mock.patch.object(network, "_scan", lambda fresh=False: found):
            return netmap.look()

    def test_first_map_is_the_baseline_then_new_devices_are_noticed(self):
        self.assertEqual(self.scan(look(("192.168.0.98", TOWER, "UnraidTower.local"),
                                        ("192.168.0.59", "", "mewnix (this computer)"))), [])
        new = self.scan(look(("192.168.0.98", TOWER, ""), ("192.168.0.77", PLUG, "")))
        self.assertEqual([d["mac"] for d in new], [PLUG])
        self.assertEqual(len(self.told), 1)
        self.assertIn("192.168.0.77", netmap.situation())
        self.assertIn("UnraidTower.local", netmap.describe())         # a name kept when a later look had none
        self.assertIn(PLUG, netmap.describe("new"))
        self.assertNotIn(TOWER, netmap.describe("new"))

    def test_offline_and_moved(self):
        now = time.time()
        netmap.record(look(("192.168.0.98", TOWER, "tower"), ("192.168.0.248", TV, "Samsung")), now - 7200)
        netmap.record(look(("192.168.0.99", TOWER, "tower")), now)    # DHCP moved it; the TV is off
        out = netmap.describe("offline")
        self.assertIn("192.168.0.248", out)
        self.assertIn("last seen 2 h ago", out)
        self.assertNotIn("tower", out)
        self.assertIn("192.168.0.99", netmap.describe("online"))

    def test_remembered_fact_names_a_device_and_quiets_the_notice(self):
        netmap.record(look(("192.168.0.98", TOWER, "")))
        netmap.record(look(("192.168.0.98", TOWER, ""), ("192.168.0.77", PLUG, "")))
        with mock.patch.object(netmap, "_remembered", lambda: {PLUG: "the kitchen plug has MAC " + PLUG}):
            self.assertIn("kitchen plug", netmap.describe())
            self.assertEqual(netmap.situation(), "")

    def test_find_device_answers_for_a_machine_that_is_off(self):
        now = time.time()
        netmap.record(look(("192.168.0.248", TV, "Samsung-TV")), now - 3 * 86400)
        netmap.record(look(("192.168.0.98", TOWER, "tower")), now)
        with mock.patch.object(network, "_scan", lambda fresh=False: {}), \
                mock.patch.object(network, "_resolve", lambda name: {}), \
                mock.patch.object(network, "_remembered", lambda words: []):
            out = network._find_device("samsung tv")
        self.assertIn("192.168.0.248", out)
        self.assertIn("3 days ago", out)

    def test_forgotten_after_keep_days(self):
        with mock.patch.object(config, "NETMAP_KEEP_DAYS", 30, create=True):
            netmap.record(look(("192.168.0.5", TV, "old")), time.time() - 40 * 86400)
            netmap.record(look(("192.168.0.98", TOWER, "tower")))
        self.assertNotIn("old", netmap.describe())

    def test_due_waits_for_quiet_unless_long_overdue(self):
        with mock.patch.object(config, "NETMAP_EVERY", 60, create=True), \
                mock.patch.object(config, "NETMAP_IDLE_MINUTES", 10, create=True), \
                mock.patch("mind.reflect.idle_seconds", return_value=30):
            netmap._state["last"] = time.time() - 2 * 3600
            self.assertFalse(netmap._due())                          # due, but he's talking
            netmap._state["last"] = time.time() - 5 * 3600
            self.assertTrue(netmap._due())                           # four looks overdue: go anyway
        with mock.patch("mind.reflect.idle_seconds", return_value=3600):
            netmap._state["last"] = time.time() - 2 * 3600
            self.assertTrue(netmap._due())

    def test_off_means_no_tool_and_no_situation(self):
        netmap.record(look(("192.168.0.98", TOWER, "")))
        with mock.patch.object(config, "NETMAP_ENABLED", False, create=True):
            self.assertEqual(netmap.situation(), "")


class OtherSubnets(unittest.TestCase):
    """Pass two: subnets past the router, SNMP, the hunt."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.told = []
        self.patches = [mock.patch.object(netmap, "DB_FILE", os.path.join(self.tmp.name, "netmap.db")),
                        mock.patch.object(netmap, "CREDENTIALS_FILE", os.path.join(self.tmp.name, "netmap.json")),
                        mock.patch.object(config, "NETMAP_ENABLED", True, create=True),
                        mock.patch.object(config, "NETMAP_SUBNETS", ["10.0.20.0/29"], create=True),
                        mock.patch.object(config, "NETMAP_SWEEP_PER_LOOK", 4, create=True),
                        mock.patch.object(netmap, "_remembered", lambda: {}),
                        mock.patch.object(netmap, "_routed", lambda: []),
                        mock.patch.object(network, "_local_nets", lambda mine="": []),
                        mock.patch.object(network, "_scan", lambda fresh=False: {}),
                        mock.patch.object(netmap, "_tell", lambda new: self.told.extend(new))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_local_nets_use_the_real_netmask_and_skip_bridges(self):
        out = ("2: enp5s0    inet 192.168.0.59/23 brd 192.168.1.255 scope global enp5s0\n"
               "3: docker0    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0\n"
               "4: wlan0    inet 10.1.0.5/8 brd 10.255.255.255 scope global wlan0\n")
        self.patches[7].stop()
        try:
            with mock.patch.object(network.sys, "platform", "linux"), \
                    mock.patch.object(network, "_run", return_value=out):
                nets = [str(n) for _, n in network._local_nets("192.168.0.59")]
        finally:
            self.patches[7].start()
        self.assertEqual(nets, ["192.168.0.0/23", "10.1.0.0/20"])        # docker skipped, /8 narrowed to a /20

    def test_sweep_walks_in_stretches_and_new_ones_count_after_a_full_pass(self):
        answering = {"10.0.20.2": [80], "10.0.20.5": []}
        def sweep(ips, ports=None, stop=None):
            return {ip: answering[ip] for ip in ips if ip in answering}
        with mock.patch("senses.netprobe.sweep", sweep), \
                mock.patch("senses.netprobe.identify", lambda ip, ports: "Mitel 6869i" if ports else ""):
            netmap.look()                     # .1-.4
            netmap.look()                     # .5, .6, then wraps: the subnet's baseline is done
            self.assertEqual(self.told, [])
            answering["10.0.20.3"] = [22]
            netmap.look()                     # .1-.4 again: .3 is new
        self.assertEqual([d["ip"] for d in self.told], ["10.0.20.3"])
        out = netmap.describe(subnet="10.0.20.0/24")
        self.assertIn("10.0.20.2", out)
        self.assertIn("says: Mitel 6869i", out)
        self.assertIn("ports 80", out)
        self.assertNotIn("ip:", out)
        self.assertIn("Mitel", netmap.describe(query="mitel"))

    def test_snmp_gives_a_swept_machine_its_mac(self):
        netmap.record_answers({"10.0.20.2": {"ports": [80], "said": "Camera"}}, alert=False, subnet="10.0.20.0/29")
        with open(netmap.CREDENTIALS_FILE, "w") as f:
            f.write('{"snmp": [{"host": "10.0.0.1", "community": "s3cret"}]}')
        with mock.patch("senses.netprobe.snmp_arp", return_value={"10.0.20.2": "AA:BB:CC:00:11:22"}) as walk, \
                mock.patch.object(netmap, "_sweep_step", lambda now: []):
            netmap.look()
        walk.assert_called_once_with("10.0.0.1", "s3cret")
        out = netmap.describe()
        self.assertIn("aa:bb:cc:00:11:22", out)
        self.assertIn("Camera", out)
        self.assertEqual(out.count("10.0.20.2"), 1)


class Probe(unittest.TestCase):
    def test_open_refused_and_silent(self):
        import socket
        import threading
        from senses import netprobe
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(5)
        open_port = srv.getsockname()[1]
        closed = socket.socket()
        closed.bind(("127.0.0.1", 0))
        closed_port = closed.getsockname()[1]
        closed.close()
        threading.Thread(target=lambda: srv.accept()[0].close(), daemon=True).start()
        got = netprobe.probe([("127.0.0.1", open_port), ("127.0.0.1", closed_port)])
        srv.close()
        self.assertEqual(got[("127.0.0.1", open_port)], "open")
        self.assertEqual(got[("127.0.0.1", closed_port)], "refused")

    def test_identify_reads_a_web_page_title(self):
        import http.server
        import threading
        from senses import netprobe

        class H(http.server.BaseHTTPRequestHandler):
            server_version, sys_version = "lighttpd", ""

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"<html><title>Door Controller 3000</title></html>")

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        try:
            with mock.patch.object(netprobe, "_sip", lambda ip: ""):
                said = netprobe._http("127.0.0.1", port, False)
        finally:
            srv.shutdown()
        self.assertEqual(said, "Door Controller 3000 / lighttpd")

    def test_snmp_walk_against_a_stand_in_agent(self):
        import socket
        import threading
        from senses import netprobe
        table = {(192, 168, 5, 10): bytes.fromhex("001122334455"), (192, 168, 5, 11): bytes.fromhex("66778899aabb")}
        agent = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        agent.bind(("127.0.0.1", 0))
        port = agent.getsockname()[1]
        rows = sorted(table)

        def answer():
            T, L = netprobe._tlv, netprobe._int
            for _ in range(len(rows) + 1):
                data, addr = agent.recvfrom(65535)
                _t, msg, _ = netprobe._read(data, 0)
                i = 0
                _t, _v, i = netprobe._read(msg, i)
                _t, community, i = netprobe._read(msg, i)
                _t, pdu, _ = netprobe._read(msg, i)
                j = 0
                _t, rid, j = netprobe._read(pdu, j)
                _t, _e, j = netprobe._read(pdu, j)
                _t, _x, j = netprobe._read(pdu, j)
                _t, binds, _ = netprobe._read(pdu, j)
                _t, bind, _ = netprobe._read(binds, 0)
                _t, oid, _ = netprobe._read(bind, 0)
                asked = netprobe._parse_oid(oid)
                after = [r for r in rows if netprobe.ARP_OID + (2,) + r > asked]
                if community != b"pub" or not after:
                    value_oid, value = (1, 3, 6, 1, 2, 1, 4, 23), T(0x04, b"x")     # past the table
                else:
                    value_oid, value = netprobe.ARP_OID + (2,) + after[0], T(0x04, table[after[0]])
                vb = T(0x30, T(0x30, netprobe._oid(value_oid) + value))
                resp = T(0xA2, T(0x02, rid) + L(0) + L(0) + vb)
                agent.sendto(T(0x30, L(1) + T(0x04, community) + resp), addr)

        threading.Thread(target=answer, daemon=True).start()
        got = netprobe.snmp_arp("127.0.0.1", "pub", port=port)
        agent.close()
        self.assertEqual(got, {"192.168.5.10": "00:11:22:33:44:55", "192.168.5.11": "66:77:88:99:aa:bb"})

    def test_only_private_and_not_too_wide(self):
        from senses import netprobe
        self.assertIsNotNone(netprobe.private_net("10.0.20.0/24"))
        self.assertIsNone(netprobe.private_net("8.8.8.0/24"))
        self.assertIsNone(netprobe.private_net("10.0.0.0/8"))

    def test_hunt_reports_what_answered(self):
        from senses import netprobe
        import ipaddress
        net = ipaddress.ip_network("10.0.30.0/29")
        with mock.patch.object(netprobe, "probe", lambda targets, stop=None: {("10.0.30.3", 554): "open",
                                                                              ("10.0.30.4", 554): "refused"}), \
                mock.patch.object(netprobe, "identify", lambda ip, ports: "IP Camera"):
            rows = netprobe.hunt([net], "camera")
        self.assertEqual(rows, [("10.0.30.3", [554], "IP Camera")])


if __name__ == "__main__":
    unittest.main()
