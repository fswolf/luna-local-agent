"""The speed test plugin (plugins/speedtest.py): the connection to Cloudflare
is a fake, so nothing goes out to the internet."""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from plugins import speedtest  # noqa: E402


class FakeResponse:
    def __init__(self, size, headers):
        self.left, self.headers = size, headers

    def read(self, n=None):
        n = self.left if n is None else min(n, self.left)
        self.left -= n
        return b"x" * n

    def getheader(self, name):
        return self.headers.get(name)


class FakeConnection:
    seen = []

    def __init__(self, host, timeout=None):
        self.host, self.last = host, None

    def request(self, method, path, body=None, headers=None):
        FakeConnection.seen.append((self.host, method, path.split("?")[0], len(body or b"")))
        size = int(path.split("bytes=")[1]) if "bytes=" in path else 0
        self.last = FakeResponse(size, {"cf-meta-city": "Calgary", "cf-meta-colo": "YYC"})

    def getresponse(self):
        return self.last

    def close(self):
        pass


class Measuring(unittest.TestCase):
    def setUp(self):
        FakeConnection.seen = []
        for p in (mock.patch.object(speedtest.http.client, "HTTPSConnection", FakeConnection),
                  mock.patch.object(speedtest, "SECONDS", 0.2),
                  mock.patch.object(speedtest, "STREAMS", 2),
                  mock.patch.object(speedtest, "CHUNK", 300_000),
                  mock.patch.object(speedtest, "UP_CHUNK", 1 << 20)):
            p.start()
            self.addCleanup(p.stop)

    def test_a_whole_test_through_the_fake_server(self):
        got = speedtest.measure()
        self.assertEqual(got["where"], "Calgary")
        self.assertGreater(got["down"], 0)
        self.assertGreater(got["up"], 0)
        hosts = {s[0] for s in FakeConnection.seen}
        self.assertEqual(hosts, {"speed.cloudflare.com"})
        kinds = {(s[1], s[2]) for s in FakeConnection.seen}
        self.assertEqual(kinds, {("GET", "/__down"), ("POST", "/__up")})
        pings = [s for s in FakeConnection.seen if s[1] == "GET"][:speedtest.PINGS + 1]
        self.assertTrue(all(s[3] == 0 for s in pings))

    def test_an_unreachable_server(self):
        class Down(FakeConnection):
            def request(self, *a, **k):
                raise OSError("Name or service not known")
        with mock.patch.object(speedtest.http.client, "HTTPSConnection", Down):
            self.assertEqual(speedtest._speed_test(),
                             "Couldn't reach the speed test server (speed.cloudflare.com): Name or service not known.")

    def test_one_half_failing_still_reports_the_other(self):
        def rate(stream):
            if stream is speedtest._upload_stream:
                raise OSError("reset")
            return 250.0
        with mock.patch.object(speedtest, "_rate", rate):
            got = speedtest.measure()
        self.assertEqual((got["down"], got["up"]), (250.0, None))
        self.assertIn("Download 250 Mbps, upload didn't work", speedtest.say(got, []))


class OneDropping(unittest.TestCase):
    def test_one_connection_dropping_doesnt_lose_the_rest(self):
        calls = []

        def stream(deadline, total):
            calls.append(1)
            if len(calls) == 1:
                raise OSError("reset by peer")
            total.add(1_000_000)
        with mock.patch.object(speedtest, "STREAMS", 4):
            self.assertGreater(speedtest._rate(stream), 0)

    def test_all_of_them_dropping_is_a_failure(self):
        def stream(deadline, total):
            raise OSError("reset by peer")
        with self.assertRaises(OSError):
            speedtest._rate(stream)


class Saying(unittest.TestCase):
    RESULT = {"at": "2026-12-31 22:00", "down": 312.4, "up": 41.2, "ping": 14.3, "jitter": 2.1, "where": "Calgary"}

    def test_the_line(self):
        self.assertEqual(speedtest.say(self.RESULT, []),
                         "Download 312 Mbps, upload 41 Mbps, ping 14 ms (jitter 2 ms), through Cloudflare's server in Calgary.")
        slow = dict(self.RESULT, down=4.27, up=0.83, where="")
        self.assertEqual(speedtest.say(slow, []), "Download 4.3 Mbps, upload 0.8 Mbps, ping 14 ms (jitter 2 ms).")

    def test_against_the_usual(self):
        past = [{"down": d} for d in (290, 300, 310)]
        self.assertEqual(speedtest.against_usual(300, past[:2]), "")                   # too few to say
        self.assertEqual(speedtest.against_usual(295, past), " (usually about 300 down: this is normal)")
        self.assertEqual(speedtest.against_usual(80, past), " (usually about 300 down: this is well below it)")
        self.assertEqual(speedtest.against_usual(500, past), " (usually about 300 down: this is well above it)")


class Keeping(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        p = mock.patch("config.AGENT_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)

    def test_results_are_kept_and_compared(self):
        results = iter([{"at": f"t{i}", "down": d, "up": 40.0, "ping": 15.0, "jitter": 1.0, "where": "Calgary"}
                        for i, d in enumerate((300, 305, 295, 90))])
        with mock.patch.object(speedtest, "measure", lambda: next(results)):
            for _ in range(3):
                speedtest._speed_test()
            got = speedtest._speed_test()
        self.assertTrue(got.endswith("(usually about 300 down: this is well below it)"), got)
        with open(os.path.join(self.dir, "speedtests.json")) as f:
            self.assertEqual([r["down"] for r in json.load(f)], [300, 305, 295, 90])
        self.assertIn("down 90 Mbps, up 40 Mbps, ping 15.0 ms  (Calgary)", speedtest.status())

    def test_only_the_last_fifty_are_kept(self):
        with open(os.path.join(self.dir, "speedtests.json"), "w") as f:
            json.dump([{"down": 100.0} for _ in range(60)], f)
        with mock.patch.object(speedtest, "measure", lambda: {"at": "now", "down": 1.0, "up": 1.0, "ping": 1.0,
                                                             "jitter": 0.0, "where": ""}):
            speedtest._speed_test()
        self.assertEqual(len(speedtest.history()), 50)
        self.assertEqual(speedtest.history()[-1]["down"], 1.0)

    def test_a_broken_history_file_is_no_history(self):
        with open(os.path.join(self.dir, "speedtests.json"), "w") as f:
            f.write("{not json")
        self.assertEqual(speedtest.history(), [])

    def test_one_at_a_time(self):
        inside, release = threading.Event(), threading.Event()

        def slow():
            inside.set()
            release.wait(5)
            return {"at": "now", "down": 1.0, "up": 1.0, "ping": 1.0, "jitter": 0.0, "where": ""}
        with mock.patch.object(speedtest, "measure", slow):
            t = threading.Thread(target=speedtest._speed_test)
            t.start()
            inside.wait(5)
            self.assertEqual(speedtest._speed_test(), "A speed test is already running. Wait for that one.")
            release.set()
            t.join(5)


class Tool(unittest.TestCase):
    def test_the_words_she_reads(self):
        import tools

        fn = tools._REGISTRY["speed_test"]["spec"]["function"]
        self.assertEqual(fn["description"],
                         "Test the internet connection's speed: download, upload and ping. It takes about 20 seconds "
                         "and uses up to about 500 MB of data, less on a slower line.")

    def test_a_fast_line_stops_at_the_cap(self):
        FakeConnection.seen = []
        with mock.patch.object(speedtest.http.client, "HTTPSConnection", FakeConnection), \
                mock.patch.object(speedtest, "MOST", 1_000_000), mock.patch.object(speedtest, "SECONDS", 5), \
                mock.patch.object(speedtest, "CHUNK", 300_000):
            started = speedtest.time.perf_counter()
            speedtest._rate(speedtest._download_stream)
            self.assertLess(speedtest.time.perf_counter() - started, 2)         # stopped by the cap, not the 5 s
            self.assertLess(sum(1 for s in FakeConnection.seen if s[2] == "/__down"), 12)

    def test_stream_chat_cant_reach_it(self):
        from core import chatroom
        self.assertNotIn("speed_test", chatroom.TOOL_CEILING)


if __name__ == "__main__":
    unittest.main()
