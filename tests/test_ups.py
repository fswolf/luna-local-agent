"""The UPS plugin (plugins/ups.py), against small apcupsd and NUT servers
on this machine: nothing else on the network is touched."""
import os
import socket
import struct
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from plugins import ups  # noqa: E402

# what Ryan's Unraid apcupsd said, 2026-12-31 (trimmed)
APC = """APC      : 001,036,0886
HOSTNAME : UnraidTower
UPSNAME  : UnraidTower
CABLE    : USB Cable
MODEL    : Back-UPS XS 1000M
STATUS   : {status}
LINEV    : 120.0 Volts
LOADPCT  : 67.0 Percent
BCHARGE  : {charge} Percent
TIMELEFT : {left} Minutes
MBATTCHG : 40 Percent
MINTIMEL : 10 Minutes
NOMPOWER : 600 Watts
END APC  : 2026-12-31 22:05:28 -0800
"""


class Server:
    """A listening socket on 127.0.0.1 answering like apcupsd or a NUT server."""

    def __init__(self, handle):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.handle = handle
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                try:
                    self.handle(conn)
                except Exception:          # a port check connects and hangs up: keep serving
                    pass

    def close(self):
        self.sock.close()


def apcupsd(status="ONLINE", charge="100.0", left="6.1"):
    def handle(conn):
        size = struct.unpack(">H", conn.recv(2))[0]
        assert conn.recv(size) == b"status"
        for line in APC.format(status=status, charge=charge, left=left).splitlines(keepends=True):
            data = line.encode()
            conn.sendall(struct.pack(">H", len(data)) + data)
        conn.sendall(struct.pack(">H", 0))
    return handle


NUT_VARS = {
    "rack": {"ups.status": "OL CHRG", "battery.charge": "97", "battery.runtime": "1260", "ups.load": "23",
             "device.mfr": "CyberPower", "device.model": "CP1500", "ups.realpower.nominal": "900",
             "battery.runtime.low": "300"},
    "desk": {"ups.status": "OB DISCHRG LB", "battery.charge": "18", "battery.runtime": "95", "ups.load": "40",
             "ups.model": "Eaton 5E"},
}


def nut(vars_=None, stale=()):
    vars_ = vars_ or NUT_VARS

    def handle(conn):
        f = conn.makefile("rwb")
        for raw in f:
            line = raw.decode().strip()
            if line == "LIST UPS":
                body = "".join(f'UPS {n} "a UPS"\n' for n in vars_)
                f.write(f"BEGIN LIST UPS\n{body}END LIST UPS\n".encode())
            elif line.startswith("LIST VAR "):
                name = line.split()[2]
                if name in stale:
                    f.write(b"ERR DATA-STALE\n")
                elif name not in vars_:
                    f.write(b"ERR UNKNOWN-UPS\n")
                else:
                    body = "".join(f'VAR {name} {k} "{v}"\n' for k, v in vars_[name].items())
                    f.write(f"BEGIN LIST VAR {name}\n{body}END LIST VAR {name}\n".encode())
            elif line == "LOGOUT":
                f.write(b"OK Goodbye\n")
                f.flush()
                return
            f.flush()
    return handle


class Reading(unittest.TestCase):
    def serve(self, handle):
        s = Server(handle)
        self.addCleanup(s.close)
        return s.port

    def test_apcupsd_as_unraid_answers(self):
        r = ups.read_server("apcupsd", "127.0.0.1", self.serve(apcupsd()))[0]
        self.assertEqual((r["name"], r["model"], r["power"], r["charge"], r["minutes"], r["load"], r["watts"]),
                         ("UnraidTower", "Back-UPS XS 1000M", "mains", 100.0, 6.1, 67.0, 600.0))
        self.assertEqual((r["stop_minutes"], r["stop_charge"]), (10.0, 40.0))
        self.assertEqual(ups.describe(r),
                         "UnraidTower, Back-UPS XS 1000M (at 127.0.0.1): on mains, battery 100%, load 67% "
                         "(about 402 W of 600 W), about 6 minutes on battery. Its shutdown is set for when 10 "
                         "minutes are left, more than this battery holds at this load: a power cut would start "
                         "a shutdown straight away.")

    def test_apcupsd_on_battery_and_low(self):
        r = ups.read_server("apcupsd", "127.0.0.1", self.serve(apcupsd("ONBATT LOWBATT", "21.0", "1.4")))[0]
        self.assertEqual((r["power"], r["low"], r["charge"]), ("battery", True, 21.0))

    def test_nut_every_ups_and_one(self):
        port = self.serve(nut())
        got = {r["name"]: r for r in ups.read_server("nut", "127.0.0.1", port)}
        self.assertEqual(set(got), {"rack", "desk"})
        rack, desk = got["rack"], got["desk"]
        self.assertEqual((rack["power"], rack["charge"], rack["minutes"], rack["model"], rack["stop_minutes"]),
                         ("mains", 97.0, 21.0, "CyberPower CP1500", 5.0))
        self.assertEqual((desk["power"], desk["low"], desk["model"]), ("battery", True, "Eaton 5E"))
        only = ups.read_server("nut", "127.0.0.1", port, "RACK")
        self.assertEqual([r["name"] for r in only], ["rack"])
        with self.assertRaises(ups.Cant):
            ups.read_server("nut", "127.0.0.1", port, "garage")

    def test_nut_with_a_ups_its_lost_touch_with(self):
        got = {r["name"]: r for r in ups.read_server("nut", "127.0.0.1", self.serve(nut(stale={"desk"})))}
        self.assertTrue(got["desk"]["cut_off"])
        self.assertFalse(got["rack"]["cut_off"])

    def test_nothing_listening(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))                           # a port that's free and not listening
        port = s.getsockname()[1]
        s.close()
        with self.assertRaises(OSError):
            ups.read_server("apcupsd", "127.0.0.1", port)


class Servers(unittest.TestCase):
    def test_the_ways_to_name_one(self):
        self.assertEqual(ups.parse_server("192.168.0.98"),
                         [("apcupsd", "192.168.0.98", 3551, ""), ("nut", "192.168.0.98", 3493, "")])
        self.assertEqual(ups.parse_server("apcupsd://nas.local"), [("apcupsd", "nas.local", 3551, "")])
        self.assertEqual(ups.parse_server("nut://10.0.0.5:3494/rack"), [("nut", "10.0.0.5", 3494, "rack")])
        self.assertEqual(ups.parse_server("nut://10.0.0.5"), [("nut", "10.0.0.5", 3493, "")])
        for bad in ("ftp://x", "nut://", "host:port"):
            self.assertEqual(ups.parse_server(bad), [], bad)


def reading(**kw):
    base = {"kind": "apcupsd", "host": "10.0.0.2", "name": "UnraidTower", "model": "", "power": "mains",
            "low": False, "replace": False, "overload": False, "shutdown": False, "cut_off": False,
            "charge": 100.0, "minutes": 6.0, "load": 67.0, "watts": 600.0, "stop_minutes": None, "stop_charge": None}
    return dict(base, **kw)


class Changes(unittest.TestCase):
    def setUp(self):
        ups._since.clear()

    def test_a_power_cut_and_back(self):
        out = ups.changes(reading(), reading(power="battery", charge=94.0, minutes=5.6), now=1000)
        self.assertEqual(out, [("out", "Power cut: UnraidTower's UPS is on battery, at 94% with about 6 minutes left.")])
        back = ups.changes(reading(power="battery"), reading(), now=1000 + 135)
        self.assertEqual(back, [("back", "Power's back: UnraidTower's UPS is on mains again after 2 minutes.")])

    def test_everything_else_it_says(self):
        said = dict(ups.changes(reading(), reading(power="battery", low=True, shutdown=True, replace=True,
                                                   overload=True, cut_off=True, charge=12.0, minutes=0.5, load=104.0)))
        self.assertEqual(said["low"], "UnraidTower's UPS battery is low: 12%, under a minute left. "
                                      "Its machines will shut down soon.")
        self.assertEqual(said["shutdown"], "UnraidTower's UPS monitor has started shutting its machines down.")
        self.assertEqual(said["replace"], "UnraidTower's UPS says its battery needs replacing.")
        self.assertEqual(said["overload"], "UnraidTower's UPS is overloaded: 104% load. Unplug something from it.")
        self.assertIn("lost its connection to the UPS itself", said["cut_off"])

    def test_nothing_new_nothing_said(self):
        self.assertEqual(ups.changes(reading(power="battery"), reading(power="battery")), [])
        self.assertEqual(ups.changes(None, reading()), [])


class Watching(unittest.TestCase):
    def setUp(self):
        self.told = []
        self.port = None
        self.handle = apcupsd()
        self.server = Server(lambda conn: self.handle(conn))
        self.addCleanup(self.server.close)
        for p in (mock.patch.object(ups, "_tell", lambda what, text: self.told.append((what, text))),
                  mock.patch.object(ups, "_servers", [("apcupsd", "127.0.0.1", self.server.port, "")])):
            p.start()
            self.addCleanup(p.stop)
        ups._state.clear()
        ups._misses.clear()
        ups._since.clear()

    def test_a_cut_seen_by_the_watcher_and_the_situation_line(self):
        ups.look()
        self.assertEqual(self.told, [])
        self.assertEqual(ups.prompt_line(), "")
        self.handle = apcupsd("ONBATT", "88.0", "4.9")
        ups.look()
        self.assertEqual(self.told[-1][0], "out")
        self.assertEqual(ups.prompt_line(), "Power: cut. UnraidTower's UPS is on battery: 88%, about 5 minutes left.\n")
        self.handle = apcupsd()
        ups.look()
        self.assertEqual(self.told[-1][0], "back")
        self.assertEqual(ups.prompt_line(), "")

    def test_losing_touch_on_battery_and_coming_back(self):
        self.handle = apcupsd("ONBATT", "30.0", "2.0")
        ups.look()

        def broken(conn):
            raise OSError("gone")
        self.handle = broken
        for _ in range(ups.LOST_AFTER):
            ups.look()
        self.assertEqual(self.told[-1], ("lost", "Lost touch with UnraidTower's UPS monitor at 127.0.0.1: "
                                                 "it was on battery, so it has probably shut down."))
        ups.look()
        self.assertEqual(sum(1 for w, _ in self.told if w == "lost"), 1)                  # said once
        self.handle = apcupsd()
        ups.look()
        self.assertIn(("found", "Back in touch with UnraidTower's UPS monitor."), self.told)
        self.assertEqual(self.told[-1][0], "back")

    def test_the_tool(self):
        self.assertIn("UnraidTower, Back-UPS XS 1000M (at 127.0.0.1): on mains", ups._ups_status())
        with mock.patch.object(ups, "_servers", []):
            self.assertIn("No UPS monitor found", ups._ups_status())

    def test_starting_on_battery_says_so(self):
        self.handle = apcupsd("ONBATT", "70.0", "4.0")
        with mock.patch.object(ups, "_servers_now", lambda: [("apcupsd", "127.0.0.1", self.server.port, "")]), \
                mock.patch.object(ups, "_loop", lambda: None):
            ok, said = ups.start()
        self.addCleanup(ups.stop)
        self.assertTrue(ok)
        self.assertEqual(said, "watching UnraidTower (found on the network: set plugins.ups.servers to keep it fixed)")
        self.assertEqual([w for w, _ in self.told], ["out"])


class Finding(unittest.TestCase):
    def test_monitors_on_the_map_are_found_and_other_open_ports_arent(self):
        real = Server(apcupsd())
        other = Server(lambda conn: conn.sendall(b"SSH-2.0-OpenSSH\r\n"))                # open, but not a monitor
        self.addCleanup(real.close)
        self.addCleanup(other.close)

        class Map:
            @staticmethod
            def devices():
                return [{"ip": "127.0.0.1"}], 0

        with mock.patch.dict(ups.PORTS, {"apcupsd": real.port, "nut": other.port}), \
                mock.patch.dict(sys.modules, {"senses.netmap": Map}):
            import senses
            with mock.patch.object(senses, "netmap", Map, create=True):
                found = ups.discover()
        self.assertEqual(found, [("apcupsd", "127.0.0.1", real.port, "")])


class Tool(unittest.TestCase):
    def test_the_words_she_reads(self):
        import tools

        fn = tools._REGISTRY["ups_status"]["spec"]["function"]
        self.assertEqual(fn["description"],
                         "The UPS (battery backup) for the user's machines: on mains or battery, charge, load and "
                         "minutes left. For \"how's the UPS?\" or \"is the power back?\".")

    def test_stream_chat_cant_reach_it(self):
        from core import chatroom
        self.assertNotIn("ups_status", chatroom.TOOL_CEILING)


if __name__ == "__main__":
    unittest.main()
