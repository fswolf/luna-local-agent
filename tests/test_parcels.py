"""The parcel plugin (plugins/parcels.py), against small Ship24 and 17TRACK
stand-ins on this machine: no real tracking service is asked."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402  (first: no real servers)

from plugins import parcels as pc  # noqa: E402


class Service:
    """Answers like Ship24 and 17TRACK, from self.status: number -> milestone."""

    def __init__(self):
        self.status, self.asked, self.created = {}, [], 0
        self.refuse_key = False
        svc = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _body(self):
                n = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(n) or b"null")

            def _send(self, code, data):
                body = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                svc.asked.append(("GET", self.path, dict(self.headers)))
                if svc.refuse_key:
                    return self._send(401, {"message": "Unauthorized"})
                number = self.path.split("/trackers/")[1].split("/")[0].replace("tr-", "")
                self._send(200, {"data": {"trackings": [svc.ship24(number)]}})

            def do_POST(self):
                body = self._body()
                svc.asked.append(("POST", self.path, dict(self.headers), body))
                if svc.refuse_key:
                    return self._send(401, {"message": "Unauthorized"})
                if self.path.endswith("/trackers/track"):
                    svc.created += 1
                    return self._send(201, {"data": {"trackings": [svc.ship24(body["trackingNumber"])]}})
                if self.path.endswith("/register"):
                    if body[0]["number"] == "BADNUMBER1":
                        return self._send(200, {"code": 0, "data": {"accepted": [], "rejected": [
                            {"number": "BADNUMBER1", "error": {"code": -18019903, "message": "Carrier cannot be detected."}}]}})
                    rejected = [{"number": b["number"], "error": {"code": -18019901, "message": "already registered"}}
                                for b in body if b["number"] in svc.status]
                    for b in body:
                        svc.status.setdefault(b["number"], "InfoReceived")
                    return self._send(200, {"code": 0, "data": {"accepted": [], "rejected": rejected}})
                if self.path.endswith("/gettrackinfo"):
                    return self._send(200, {"code": 0, "data": {"accepted": [svc.track17(b["number"]) for b in body],
                                                                "rejected": []}})
                if self.path.endswith("/stoptrack"):
                    return self._send(200, {"code": 0, "data": {"accepted": body, "rejected": []}})
                self._send(404, {})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        FAKE.append(self.url)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def ship24(self, number):
        milestone = self.status.setdefault(number, "info_received")
        return {"tracker": {"trackerId": f"tr-{number}", "trackingNumber": number},
                "shipment": {"statusMilestone": milestone, "delivery": {"estimatedDeliveryDate": "2027-01-04T00:00:00Z"}},
                "events": [{"status": "Older event", "occurrenceDatetime": "2027-01-01T08:00:00", "location": "Calgary",
                            "courierCode": "canada-post"},
                           {"status": f"Now {milestone}", "occurrenceDatetime": "2027-01-02T09:14:00",
                            "location": "Red Deer", "courierCode": "canada-post"}]}

    def track17(self, number):
        return {"number": number, "track_info": {
            "latest_status": {"status": self.status.get(number, "NotFound")},
            "latest_event": {"description": f"Now {self.status.get(number)}", "location": "Lacombe",
                             "time_iso": "2027-01-02T09:14:00-07:00"},
            "time_metrics": {"estimated_delivery_date": {"from": "2027-01-04T00:00:00-07:00"}},
            "tracking": {"providers": [{"provider": {"name": "Canada Post"}}]}}}

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        FAKE.remove(self.url)


class Base(unittest.TestCase):
    service = "ship24"

    def setUp(self):
        self.svc = Service()
        self.dir = tempfile.mkdtemp()
        self.told = []
        self.patches = [
            mock.patch.object(pc, "SHIP24", self.svc.url + "/public/v1"),
            mock.patch.object(pc, "TRACK17", self.svc.url + "/track/v2.2"),
            mock.patch.object(pc.config, "AGENT_DIR", self.dir),
            mock.patch.object(pc, "keys", lambda: {self.service: "KEY"}),
            mock.patch.object(pc, "settings", lambda: {"service": "", "every": 30, "quiet_days": 5, "keep_days": 3}),
            mock.patch.object(pc, "_tell", lambda what, text: self.told.append((what, text))),
        ]
        for p in self.patches:
            p.start()
        pc._parcels, pc._loaded = [], False

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.svc.close()
        pc._parcels, pc._loaded = [], False


class Ship24(Base):
    def test_track_and_hear_it_arrive(self):
        text = pc.track_parcel("1z 999 aa1 0123456784", "the toner for accounting")
        self.assertIn("Now tracking the toner for accounting (1Z999AA10123456784)", text)
        self.assertIn("label made, not picked up yet", text)
        self.assertIn("If the number was said aloud, say it back", text)
        post = self.svc.asked[0]
        self.assertEqual(post[2]["Authorization"], "Bearer KEY")
        self.assertEqual(post[3], {"trackingNumber": "1Z999AA10123456784"})      # the label stays here

        pc.check()
        self.assertEqual(self.told, [])
        self.svc.status["1Z999AA10123456784"] = "out_for_delivery"
        pc.check()
        self.assertEqual(self.told, [("out_for_delivery", "the toner for accounting (1Z999AA10123456784) is out for "
                                                          "delivery: Now out_for_delivery, Red Deer.")])
        self.assertIn("Parcels: the toner for accounting (1Z999AA10123456784) is out for delivery.", pc.prompt_line())
        pc.check()
        self.assertEqual(len(self.told), 1)                  # said once
        self.svc.status["1Z999AA10123456784"] = "delivered"
        pc.check()
        self.assertEqual(self.told[-1][0], "delivered")
        self.assertEqual(pc.prompt_line(), "")
        asked = len(self.svc.asked)
        pc.check()
        self.assertEqual(len(self.svc.asked), asked)         # delivered: not asked about again
        self.assertEqual(self.svc.created, 1)                # polled by its tracker, never added twice

    def test_kept_between_runs(self):
        pc.track_parcel("CA123456789CA")
        pc._parcels, pc._loaded = [], False
        self.assertIn("CA123456789CA", pc.list_parcels())

    def test_adding_twice_and_relabelling(self):
        pc.track_parcel("CA123456789CA")
        text = pc.track_parcel("ca 1234 56789 ca", "lab reagents")
        self.assertIn("Already tracking it. lab reagents (CA123456789CA)", text)
        self.assertEqual(self.svc.created, 1)

    def test_numbers(self):
        self.assertEqual(pc.clean_number(" jjd-0001 2345 "), "JJD-00012345")
        for bad in ("", "abc", "1Z99*AA", "x" * 60):
            self.assertEqual(pc.clean_number(bad), "", bad)
        self.assertIn("isn't a tracking number", pc.track_parcel("12"))

    def test_a_refused_key(self):
        self.svc.refuse_key = True
        self.assertIn("refused the key", pc.track_parcel("CA123456789CA"))
        self.assertEqual(pc._parcels, [])

    def test_stuck_said_once_and_news_clears_it(self):
        pc.track_parcel("CA123456789CA")
        p = pc._parcels[0]
        p["changed"] -= 6 * 86400
        pc.check()
        self.assertEqual([w for w, _ in self.told], ["quiet"])
        self.assertIn("No news on CA123456789CA for 6 days: it may be stuck", self.told[0][1])
        pc.check()
        self.assertEqual(len(self.told), 1)
        self.svc.status["CA123456789CA"] = "in_transit"
        pc.check()
        self.assertFalse(p["quiet_said"])

    def test_no_key(self):
        with mock.patch.object(pc, "keys", lambda: {}):
            self.assertIn("No tracking service key", pc.track_parcel("CA123456789CA"))

    def test_stop_and_which(self):
        pc.track_parcel("CA111111111CA", "toner")
        pc.track_parcel("CA222222222CA", "toner refill")
        self.assertIn("More than one matches", pc.stop_tracking_parcel("toner"))
        self.assertIn("Stopped tracking toner refill", pc.stop_tracking_parcel("refill"))
        self.assertEqual([p["number"] for p in pc._parcels], ["CA111111111CA"])
        self.assertIn("No parcel matches", pc.stop_tracking_parcel("nothing"))


    def test_news_that_comes_back_round_is_said_again(self):
        pc.track_parcel("CA123456789CA")
        p = pc._parcels[0]
        for status in ("out_for_delivery", "in_transit", "out_for_delivery", "exception", "in_transit", "exception"):
            self.svc.status["CA123456789CA"] = status
            pc.check()
        self.assertEqual([w for w, _ in self.told],
                         ["out_for_delivery", "out_for_delivery", "exception", "exception"])
        p["said_day"] = "2000-01-01"                     # out for delivery again the next day, nothing in between
        self.svc.status["CA123456789CA"] = "out_for_delivery"
        pc.check()
        self.told.clear()
        p["said_day"], p["event"] = "2000-01-01", "old"
        pc.check()
        self.assertEqual([w for w, _ in self.told], ["out_for_delivery"])

    def test_an_old_out_for_delivery_leaves_the_situation_line(self):
        pc.track_parcel("CA123456789CA")
        self.svc.status["CA123456789CA"] = "out_for_delivery"
        pc.check()
        self.assertTrue(pc.prompt_line())
        pc._parcels[0]["changed"] -= 2 * 86400
        self.assertEqual(pc.prompt_line(), "")

    def test_a_list_from_before_new_fields(self):
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, "parcels.json"), "w") as f:
            json.dump([{"number": "CA123456789CA", "label": "", "service": "ship24", "tracker": "tr-CA123456789CA",
                        "status": "in_transit", "said": "", "added": time.time(), "changed": time.time()}], f)
        pc.check()
        self.assertEqual(pc._parcels[0]["said_day"], "")


class Track17(Base):
    service = "17track"

    def test_track_and_hear_a_problem(self):
        text = pc.track_parcel("RR123456789CN", "samples")
        self.assertIn("Now tracking samples (RR123456789CN)", text)
        register = self.svc.asked[0]
        self.assertEqual((register[1], register[2]["17token"], register[3]),
                         ("/track/v2.2/register", "KEY", [{"number": "RR123456789CN"}]))
        self.assertIn("Carrier: Canada Post", pc.list_parcels("samples"))
        self.svc.status["RR123456789CN"] = "Exception"
        pc.check()
        self.assertEqual(self.told, [("exception", "samples (RR123456789CN) has a problem: Now Exception, Lacombe.")])

    def test_already_on_the_account_is_fine(self):
        self.svc.status["RR123456789CN"] = "InTransit"
        self.assertIn("on its way", pc.track_parcel("RR123456789CN"))

    def test_a_number_it_cant_place(self):
        self.assertIn("Carrier cannot be detected", pc.track_parcel("BADNUMBER1"))

    def test_batches_of_forty(self):
        for i in range(45):
            pc._parcels.append(pc._new(f"RR{i:09d}CN", "", "17track"))
        pc._loaded = True
        pc.check()
        sizes = [len(a[3]) for a in self.svc.asked if a[1].endswith("gettrackinfo")]
        self.assertEqual(sizes, [40, 5])

    def test_stopping_tells_17track(self):
        pc.track_parcel("RR123456789CN")
        pc.stop_tracking_parcel("RR123456789CN")
        self.assertTrue(self.svc.asked[-1][1].endswith("/stoptrack"))


class Words(Base):
    def test_a_long_list_is_summed_up(self):
        statuses = ["in_transit"] * 9 + ["out_for_delivery", "exception", "delivered"]
        for i, s in enumerate(statuses):
            p = pc._new(f"CA{i:09d}CA", f"box {i}", "ship24")
            p["status"] = s
            pc._parcels.append(p)
        pc._loaded = True
        text = pc.list_parcels()
        self.assertTrue(text.startswith("12 parcels: 9 on the way, 1 out for delivery, 1 with a problem, 1 delivered."))
        self.assertIn("box 9 (CA000000009CA): out for delivery.", text)
        self.assertNotIn("box 0 ", text)

    def test_old_deliveries_drop_off(self):
        p = pc._new("CA123456789CA", "", "ship24")
        p["status"], p["done_at"] = "delivered", time.time() - 4 * 86400
        pc._parcels.append(p)
        pc._loaded = True
        pc.check()
        self.assertEqual(pc._parcels, [])

    def test_the_words_she_reads(self):
        import tools
        spec = tools._REGISTRY["track_parcel"]["spec"]["function"]
        self.assertEqual(spec["description"],
                         "Start tracking a parcel by its tracking number, from any carrier. Its news (out for delivery, "
                         "delivered, a problem) is then said as it happens. If the number was said aloud rather than "
                         "typed, read it back and wait for a yes before calling this.")
        self.assertEqual(spec["parameters"]["required"], ["number"])
        self.assertIn("list_parcels", tools._REGISTRY)
        self.assertIn("stop_tracking_parcel", tools._REGISTRY)

    def test_stream_chat_cant_reach_it(self):
        from core import chatroom
        for name in ("track_parcel", "list_parcels", "stop_tracking_parcel"):
            self.assertNotIn(name, chatroom.TOOL_CEILING)


class Keys(unittest.TestCase):
    def test_file_and_environment(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "parcels.json")
        with mock.patch.object(pc, "CREDENTIALS_FILE", path), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SHIP24_API_KEY", None)
            os.environ.pop("SEVENTEENTRACK_API_KEY", None)
            self.assertEqual(pc.keys(), {})
            with open(path, "w") as f:
                json.dump({"ship24": "your key", "17track": "abc"}, f)
            self.assertEqual(pc.keys(), {"17track": "abc"})
            with open(path, "w") as f:
                f.write("{broken")
            with self.assertRaises(ValueError):
                pc.keys()


if __name__ == "__main__":
    unittest.main()
