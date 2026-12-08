"""Writing to calendars (senses/calendar_write.py, calendar_change in
tools/calendars.py): Google's API faked, CalDAV against a real Radicale and
calcurse on a data folder of its own when they're installed here.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

from tests.offline import FAKE  # noqa: F401  (first: no real servers)

try:
    import icalendar
    import recurring_ical_events  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False

import config  # noqa: E402
from senses import calendar_write as cw  # noqa: E402
from senses import calendars  # noqa: E402
from tools import calendars as tool  # noqa: E402

TODAY = date.today()


class Words(unittest.TestCase):
    def test_times(self):
        day = date(2026, 12, 10)
        self.assertEqual(tool._time("3pm", day), datetime(2026, 12, 10, 15, 0))
        self.assertEqual(tool._time("3:30 p.m.", day), datetime(2026, 12, 10, 15, 30))
        self.assertEqual(tool._time("12am", day), datetime(2026, 12, 10, 0, 0))
        self.assertEqual(tool._time("noon", day), datetime(2026, 12, 10, 12, 0))
        self.assertEqual(tool._time("0930", day), datetime(2026, 12, 10, 9, 30))
        self.assertIsNone(tool._time("all day", day))
        with self.assertRaises(ValueError):
            tool._time("25:00", day)

    def test_repeats(self):
        self.assertEqual(cw.repeat_rule("Weekly"), "FREQ=WEEKLY")
        self.assertEqual(cw.repeat_rule("weekdays"), "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR")
        self.assertEqual(cw.repeat_rule("RRULE:freq=monthly;bymonthday=1"), "FREQ=MONTHLY;BYMONTHDAY=1")
        self.assertEqual(cw.repeat_rule("never"), "")
        with self.assertRaises(cw.Failed):
            cw.repeat_rule("every other blue moon")

    def test_changes_keep_length_and_time(self):
        e = {"start": datetime(2026, 12, 10, 15, 0), "end": datetime(2026, 12, 10, 15, 45), "all_day": False}
        moved = tool._changes(e, "", "2026-12-11", "", None, "", None)
        self.assertEqual((moved["start"], moved["end"]), (datetime(2026, 12, 11, 15, 0), datetime(2026, 12, 11, 15, 45)))
        later = tool._changes(e, "Dentist", "", "4pm", None, "", 15)
        self.assertEqual((later["title"], later["start"], later["end"], later["alarm"]),
                         ("Dentist", datetime(2026, 12, 10, 16, 0), datetime(2026, 12, 10, 16, 45), 15))
        all_day = tool._changes(e, "", "", "all day", None, "", None)
        self.assertEqual((all_day["start"], all_day["end"]), (date(2026, 12, 10), date(2026, 12, 11)))


@unittest.skipUnless(HAVE, "icalendar and recurring-ical-events aren't installed")
class ICal(unittest.TestCase):
    def test_event_text(self):
        ev = {"title": "Dentist", "start": datetime(2026, 12, 10, 15), "end": datetime(2026, 12, 10, 16),
              "where": "Main St", "notes": "", "repeat": "FREQ=WEEKLY", "alarm": 30}
        cal = icalendar.Calendar.from_ical(cw.vcalendar(ev, "u1"))
        e = next(iter(cal.walk("VEVENT")))
        self.assertEqual((str(e["SUMMARY"]), str(e["UID"]), str(e["LOCATION"])), ("Dentist", "u1", "Main St"))
        self.assertEqual(e["DTSTART"].dt.replace(tzinfo=None), datetime(2026, 12, 10, 15))
        self.assertIsNotNone(e["DTSTART"].dt.tzinfo)
        self.assertEqual(e["RRULE"]["FREQ"], ["WEEKLY"])
        self.assertEqual(next(iter(e.walk("VALARM")))["TRIGGER"].dt, timedelta(minutes=-30))
        floating = next(iter(icalendar.Calendar.from_ical(cw.vcalendar(ev, "u2", floating=True)).walk("VEVENT")))
        self.assertIsNone(floating["DTSTART"].dt.tzinfo)

    def test_apply_keeps_a_series_first_date(self):
        e = next(iter(icalendar.Calendar.from_ical(cw.vcalendar(
            {"title": "Gym", "start": datetime(2026, 12, 9, 18), "end": datetime(2026, 12, 9, 19), "where": "",
             "notes": "", "repeat": "FREQ=DAILY", "alarm": None}, "g", floating=True)).walk("VEVENT")))
        cw.apply(e, {"start": datetime(2026, 12, 12, 7), "end": datetime(2026, 12, 12, 8, 30), "title": "Run"},
                 floating=True)
        self.assertEqual((e["DTSTART"].dt, e["DTEND"].dt, str(e["SUMMARY"])),
                         (datetime(2026, 12, 9, 7), datetime(2026, 12, 9, 8, 30), "Run"))
        cw.skip(e, datetime(2026, 12, 11, 7), floating=True)
        self.assertEqual(e["EXDATE"].dts[0].dt, datetime(2026, 12, 11, 7))

    def test_same_time_across_zones(self):
        from zoneinfo import ZoneInfo

        local = datetime(2026, 12, 10, 15)
        self.assertTrue(cw._same_time(local, cw._aware(local).astimezone(ZoneInfo("UTC"))))
        self.assertFalse(cw._same_time(local, datetime(2026, 12, 10, 16)))
        self.assertTrue(cw._same_time(date(2026, 12, 10), date(2026, 12, 10)))

    def test_repeats_are_known_after_expanding(self):
        cal = icalendar.Calendar.from_ical(
            "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nSUMMARY:Gym\nDTSTART:%sT180000\nRRULE:FREQ=DAILY\nEND:VEVENT\n"
            "BEGIN:VEVENT\nUID:o\nSUMMARY:Once\nDTSTART:%sT090000\nEND:VEVENT\nEND:VCALENDAR\n"
            % (TODAY.strftime("%Y%m%d"), TODAY.strftime("%Y%m%d")))
        with mock.patch.object(calendars, "_cache", {"k": {"cal": cal, "name": "c", "kind": "calcurse"}}), \
                mock.patch.object(calendars, "_fresh", lambda wait: None):
            start = datetime.combine(TODAY, datetime.min.time())
            found = calendars.events(start, start + timedelta(days=2))
        self.assertEqual({(e["title"], e["repeats"]) for e in found}, {("Gym", True), ("Once", False)})
        self.assertEqual({e["ref"]["kind"] for e in found}, {"calcurse"})


class Google(unittest.TestCase):
    """The API faked: the requests that go out, and what comes back."""

    def setUp(self):
        self.vals = {"calendar.google_api.client_id": "id", "calendar.google_api.client_secret": "sec",
                     "calendar.google_api.refresh_token": "ref", "calendar.write": "allow"}
        real = config.current
        p = mock.patch.object(config, "current", side_effect=lambda k: self.vals.get(k, real(k)))
        p.start()
        self.addCleanup(p.stop)
        cw._token.update(value="tok", until=time.time() + 600)
        self.calls = []

    def fake(self, replies):
        def run(method, path, retry=True, **kw):
            self.calls.append((method, path, kw))
            return replies.pop(0) if replies else {}
        return mock.patch.object(cw, "_google", side_effect=run)

    def test_add_body(self):
        with self.fake([{"id": "e1"}]), mock.patch.object(cw, "zone_name", return_value="America/Edmonton"):
            cw.google_add({"title": "Call", "start": datetime(2026, 12, 10, 15), "end": datetime(2026, 12, 10, 16),
                           "where": "", "notes": "x", "repeat": "FREQ=WEEKLY", "alarm": 10})
        method, path, kw = self.calls[0]
        body = kw["json"]
        self.assertEqual((method, path), ("POST", "/calendars/primary/events"))
        self.assertEqual(body["start"]["timeZone"], "America/Edmonton")
        self.assertTrue(body["start"]["dateTime"].startswith("2026-12-10T15:00:00"))
        self.assertEqual(body["recurrence"], ["RRULE:FREQ=WEEKLY"])
        self.assertEqual(body["reminders"], {"useDefault": False, "overrides": [{"method": "popup", "minutes": 10}]})
        with self.fake([{}]):
            cw.google_add({"title": "Off", "start": date(2026, 12, 24), "end": date(2026, 12, 25), "where": "",
                           "notes": "", "repeat": "", "alarm": None})
        self.assertEqual(self.calls[1][2]["json"]["start"], {"date": "2026-12-24"})

    @unittest.skipUnless(HAVE, "icalendar isn't installed")
    def test_read_and_series(self):
        items = {"items": [
            {"id": "a_1", "recurringEventId": "a", "iCalUID": "a@google", "summary": "Gym", "status": "confirmed",
             "start": {"dateTime": "2026-12-10T18:00:00-07:00"}, "end": {"dateTime": "2026-12-10T19:00:00-07:00"},
             "reminders": {"useDefault": True}},
            {"id": "b", "summary": "Gone", "status": "cancelled", "start": {"date": "2026-12-11"}},
            {"id": "c", "summary": "Holiday", "start": {"date": "2026-12-25"}, "end": {"date": "2026-12-26"},
             "reminders": {"useDefault": False}}]}
        with self.fake([{"summary": "Ryan"}, items]):
            cal = cw.google_read(datetime(2026, 12, 1), datetime(2027, 1, 1))
        events = list(cal.walk("VEVENT"))
        self.assertEqual([str(e["SUMMARY"]) for e in events], ["Gym", "Holiday"])
        self.assertEqual(json.loads(str(events[0]["X-LUNA-REF"])), {"kind": "google", "id": "a_1", "series": "a"})
        self.assertTrue(events[0].walk("VALARM"))
        self.assertFalse(events[1].walk("VALARM"))
        self.assertEqual(str(cal["X-WR-CALNAME"]), "Ryan")
        with self.fake([{"start": {"dateTime": "2026-12-01T18:00:00-07:00"}}, {}]):
            cw.google_change({"id": "a_1", "series": "a"}, {"start": datetime(2026, 12, 10, 7),
                                                             "end": datetime(2026, 12, 10, 8)}, every=True)
        patch = self.calls[-1]
        self.assertEqual((patch[0], patch[1]), ("PATCH", "/calendars/primary/events/a"))
        self.assertTrue(patch[2]["json"]["start"]["dateTime"].startswith("2026-12-01T07:00"))
        with self.fake([{}]):
            cw.google_delete({"id": "a_1", "series": "a"})
        self.assertEqual(self.calls[-1][:2], ("DELETE", "/calendars/primary/events/a_1"))

    @unittest.skipUnless(HAVE, "icalendar isn't installed")
    def test_skips_declined_and_working_location_and_learns_the_zone(self):
        items = {"items": [
            {"id": "d", "summary": "Declined", "start": {"date": "2026-12-11"}, "end": {"date": "2026-12-12"},
             "attendees": [{"self": True, "responseStatus": "declined"}]},
            {"id": "w", "summary": "Home", "eventType": "workingLocation", "start": {"date": "2026-12-11"}},
            {"id": "k", "summary": "Kept", "start": {"date": "2026-12-11"}, "end": {"date": "2026-12-12"},
             "attendees": [{"self": True, "responseStatus": "accepted"}]}]}
        cw._google_zone["name"] = ""
        self.addCleanup(cw._google_zone.update, name="")
        with self.fake([{"summary": "R", "timeZone": "America/Edmonton"}, items]):
            cal = cw.google_read(datetime(2026, 12, 1), datetime(2027, 1, 1))
        self.assertEqual([str(e["SUMMARY"]) for e in cal.walk("VEVENT")], ["Kept"])
        with mock.patch.object(cw, "zone_name", return_value=""):
            self.assertEqual(cw._google_time(datetime(2026, 12, 10, 15))["timeZone"], "America/Edmonton")

    def test_network_trouble_is_a_plain_failure(self):
        import requests

        cw._token.update(value="", until=0)
        with mock.patch("requests.post", side_effect=requests.ConnectionError("down")):
            with self.assertRaises(cw.Failed):
                cw._access()

    def test_sign_in_link(self):
        url = cw.connect_url(5555, "v" * 50, "st")
        self.assertIn("redirect_uri=http%3A%2F%2F127.0.0.1%3A5555", url)
        self.assertIn("code_challenge_method=S256", url)
        self.assertIn("access_type=offline", url)
        self.assertIn("calendar.events", url)


@unittest.skipUnless(HAVE, "icalendar and recurring-ical-events aren't installed")
class Tool(unittest.TestCase):
    def setUp(self):
        for target, name, value in ((tool, "_yours", lambda: ""), (cw, "mode", lambda: "allow")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_add_needs_title_and_day(self):
        self.assertIn("title and its day", tool._calendar_change(action="add", title="Dentist"))

    def test_add_goes_to_the_backend(self):
        with mock.patch.object(cw, "target", return_value="caldav"), mock.patch.object(cw, "add") as add:
            out = tool._calendar_change(action="add", title="Dentist", day="2026-12-10", time="3pm", alarm=30)
        ev = add.call_args[0][0]
        self.assertEqual((ev["start"], ev["end"], ev["alarm"]), (datetime(2026, 12, 10, 15), datetime(2026, 12, 10, 16), 30))
        self.assertIn("Added to CalDAV", out)

    def test_asks_and_a_no_writes_nothing(self):
        with mock.patch.object(cw, "mode", return_value="ask"), mock.patch.object(cw, "target", return_value="caldav"), \
                mock.patch("ui.ask_approval", return_value=False), mock.patch.object(cw, "add") as add:
            out = tool._calendar_change(action="add", title="Dentist", day="2026-12-10")
        add.assert_not_called()
        self.assertIn("said no", out)

    def test_finding_one(self):
        e = {"title": "Dentist", "where": "", "start": datetime(2026, 12, 10, 15), "end": datetime(2026, 12, 10, 16),
             "all_day": False, "calendar": "c", "ref": {"kind": "caldav"}, "repeats": False}
        link = dict(e, ref={}, calendar="Holidays")
        with mock.patch.object(calendars, "events", return_value=[link]):
            self.assertIn("can't be changed", tool._calendar_change(action="delete", find="dentist"))
        with mock.patch.object(calendars, "events", return_value=[e, dict(e, start=datetime(2026, 12, 17, 15))]):
            self.assertIn("Several events match", tool._calendar_change(action="delete", find="dentist"))
        with mock.patch.object(calendars, "events", return_value=[e]), mock.patch.object(cw, "delete") as gone:
            self.assertIn("Deleted", tool._calendar_change(action="delete", find="dentist"))
        gone.assert_called_once_with(e, False)
        with mock.patch.object(calendars, "events", return_value=[e]), mock.patch.object(cw, "change") as changed:
            out = tool._calendar_change(action="change", find="dentist", new_time="4pm")
        self.assertIn("16:00-17:00", out)
        self.assertEqual(changed.call_args[0][1]["start"], datetime(2026, 12, 10, 16))


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


try:
    import radicale  # noqa: F401
    RADICALE = True
except ImportError:
    RADICALE = False


@unittest.skipUnless(HAVE and RADICALE and shutil.which("calcurse"), "needs radicale and calcurse installed here")
class RealServers(unittest.TestCase):
    """A real Radicale and a real calcurse: add, change one time, change all, delete."""

    def setUp(self):
        import requests

        from tests import offline

        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        port = _free_port()
        conf = os.path.join(self.dir, "radicale.conf")
        with open(conf, "w") as f:
            f.write(f"[server]\nhosts = 127.0.0.1:{port}\n[auth]\ntype = none\n[storage]\n"
                    f"filesystem_folder = {self.dir}/rad\n[logging]\nlevel = warning\n")
        server = subprocess.Popen([sys.executable, "-m", "radicale", "--config", conf],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        patches = [mock.patch.object(requests.sessions.Session, "request", offline._real_request),
                   mock.patch.dict(os.environ, {"HOME": self.dir, "XDG_DATA_HOME": f"{self.dir}/data",
                                                "XDG_CONFIG_HOME": f"{self.dir}/config"}),
                   mock.patch.object(tool, "_yours", lambda: ""),
                   mock.patch.object(calendars, "_cache", {}),
                   mock.patch.object(calendars, "_reading", {"busy": False, "at": 0.0, "started": 0.0})]
        base = f"http://127.0.0.1:{port}"
        self.vals = {"calendar.enabled": True, "calendar.caldav.url": f"{base}/ryan/cal/", "calendar.calcurse": True,
                     "calendar.write": "allow"}
        real = config.current
        patches.append(mock.patch.object(config, "current", side_effect=lambda k: self.vals.get(k, real(k))))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        for _ in range(50):
            try:
                requests.request("MKCOL", f"{base}/ryan/", timeout=1)
                break
            except requests.ConnectionError:
                time.sleep(0.1)
        requests.request("MKCALENDAR", f"{base}/ryan/cal/", timeout=5)

    def agenda(self):
        start = datetime.combine(TODAY, datetime.min.time())
        return [(e["title"], e["start"]) for e in calendars.events(start, start + timedelta(days=6), wait=True)]

    def test_a_time_another_app_moved(self):
        import requests

        day = TODAY + timedelta(days=1)
        d = day.strftime("%Y%m%d")
        moved = (day + timedelta(days=1)).strftime("%Y%m%d")
        ics = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//t//EN\r\n"
               f"BEGIN:VEVENT\r\nUID:walk\r\nDTSTAMP:20261201T000000Z\r\nDTSTART:{d}T080000Z\r\n"
               f"DTEND:{d}T090000Z\r\nRRULE:FREQ=DAILY;COUNT=4\r\nSUMMARY:Walk\r\nEND:VEVENT\r\n"
               f"BEGIN:VEVENT\r\nUID:walk\r\nDTSTAMP:20261201T000000Z\r\nRECURRENCE-ID:{moved}T080000Z\r\n"
               f"DTSTART:{moved}T120000Z\r\nDTEND:{moved}T130000Z\r\nSUMMARY:Walk\r\nEND:VEVENT\r\n"
               "END:VCALENDAR\r\n")
        requests.put(self.vals["calendar.caldav.url"] + "walk.ics", data=ics,
                     headers={"Content-Type": "text/calendar"}, timeout=5)
        calendars.refresh(wait=True)
        self.assertEqual(len([t for t, _ in self.agenda() if t == "Walk"]), 4)
        out = tool._calendar_change(action="delete", find="walk", day=(day + timedelta(days=1)).isoformat())
        self.assertIn("this time only", out)
        self.assertEqual(len([t for t, _ in self.agenda() if t == "Walk"]), 3)      # the moved one went, the rest stayed

    def test_both_kinds(self):
        day = TODAY + timedelta(days=1)
        for kind in ("caldav", "calcurse"):
            with self.subTest(kind=kind):
                run = tool._calendar_change
                self.assertIn("Added", run(action="add", title="Gym", day=day.isoformat(), time="18:00",
                                           repeat="daily", calendar=kind))
                self.assertIn("this time only", run(action="delete", find="gym", day=(day + timedelta(days=1)).isoformat()))
                self.assertIn("Changed", run(action="change", find="gym", day=(day + timedelta(days=2)).isoformat(),
                                             new_time="7am"))
                self.assertIn("Changed", run(action="change", find="gym", day=(day + timedelta(days=3)).isoformat(),
                                             new_minutes=90, all_repeats=True))
                got = self.agenda()
                at = lambda n, h, m=0: datetime.combine(day + timedelta(days=n), datetime.min.time()).replace(hour=h, minute=m)  # noqa: E731
                self.assertIn(("Gym", at(0, 18)), got)
                self.assertNotIn(("Gym", at(1, 18)), got)
                self.assertIn(("Gym", at(2, 7)), got)
                self.assertNotIn(("Gym", at(2, 18)), got)
                self.assertIn(("Gym", at(3, 18)), got)
                self.assertIn("every time", run(action="delete", find="gym", day=(day + timedelta(days=3)).isoformat(),
                                                all_repeats=True))
                run(action="delete", find="gym")
                self.assertEqual(self.agenda(), [])


if __name__ == "__main__":
    unittest.main()
