"""Writing to your calendars: adding, changing and deleting events.

Three kinds of calendar can be written to:

    google    Google Calendar through its API. calendar.google_api holds a
              Google Cloud OAuth client ("Desktop app" type): client_id and
              client_secret. /calendar connect signs in once in the browser
              and saves the refresh_token it gets back. calendar_id picks a
              calendar other than your main one.
    caldav    any CalDAV calendar: Nextcloud, Radicale, iCloud, Fastmail,
              Proton... calendar.caldav holds the calendar's own URL, a user
              name and a password (an app password, where the service has them).
    calcurse  calcurse on this PC: added with calcurse --import, deleted by
              the item's hash (calcurse --purge), changed by importing the
              changed item and purging the old one.

Changing or deleting one time of a repeating event leaves that time out of
the series (EXDATE) and, for a change, adds it back as an event of its own.
Google does this itself (each time has its own id).

A connected Google or CalDAV calendar is also read through that connection
(senses/calendars.py), so an event shows as soon as it's written; Google's
secret iCal link can lag by hours.

calendar.write: ask (each change pops the approval window, the default),
allow, or off. calendar.write_to: which calendar new events go in when
there's more than one (google, caldav, calcurse; empty: the first connected).

The tool is calendar_change (tools/calendars.py).
"""
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, urlencode, urljoin, urlparse

import config
from core import logbook

API = "https://www.googleapis.com/calendar/v3"
AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/calendar.events"
TIMEOUT = 20
READ_BACK = 60          # days before today a connected calendar is read from
READ_AHEAD = 400        # ...and after
REPEATS = {"daily": "FREQ=DAILY", "weekly": "FREQ=WEEKLY", "monthly": "FREQ=MONTHLY", "yearly": "FREQ=YEARLY",
           "weekdays": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", "fortnightly": "FREQ=WEEKLY;INTERVAL=2"}
NAMES = {"google": "Google Calendar", "caldav": "CalDAV", "calcurse": "calcurse"}

_lock = threading.Lock()
_token = {"value": "", "until": 0.0}


class Failed(Exception):
    """A change that couldn't be made; the message goes to the model."""


def _get(path, default=""):
    value = config.current(path)
    return default if value in (None, "") else value


# ---------------------------------------------------------------------------
# Which calendars can be written to
# ---------------------------------------------------------------------------
def google_ready():
    return all(str(_get(f"calendar.google_api.{k}")).strip() for k in ("client_id", "client_secret", "refresh_token"))


def caldav_ready():
    return bool(str(_get("calendar.caldav.url")).strip())


def calcurse_ready():
    return bool(config.current("calendar.calcurse")) and bool(shutil.which("calcurse"))


def writable():
    """The kinds connected for writing, in order: google, caldav, calcurse."""
    return [k for k, ok in (("google", google_ready()), ("caldav", caldav_ready()),
                            ("calcurse", calcurse_ready())) if ok]


def mode():
    value = str(_get("calendar.write", "ask")).strip().lower()
    return value if value in ("ask", "allow", "off") else "ask"


def target(name=""):
    """The kind a new event goes in."""
    have = writable()
    want = str(name or _get("calendar.write_to") or "").strip().lower()
    want = {"google calendar": "google", "gcal": "google"}.get(want, want)
    if want:
        if want not in have:
            raise Failed(f"{want} isn't connected for writing - connected: {', '.join(have) or 'none'}")
        return want
    if not have:
        raise Failed("no calendar is connected for writing: calendar.google_api (then /calendar connect), "
                     "calendar.caldav, or calendar.calcurse (see docs/calendar.md)")
    return have[0]


# ---------------------------------------------------------------------------
# Time
# ---------------------------------------------------------------------------
def zone_name():
    """This PC's IANA time zone ('America/Edmonton'), or ''."""
    name = os.environ.get("TZ", "").lstrip(":")
    if not name:
        try:
            link = os.path.realpath("/etc/localtime")
            if "zoneinfo/" in link:
                name = link.split("zoneinfo/", 1)[1]
        except OSError:
            pass
    try:
        from zoneinfo import ZoneInfo

        ZoneInfo(name)
        return name
    except Exception:
        return ""


def _zone():
    """The local zone as a tzinfo: the IANA one when known (so a weekly event
    keeps its hour across daylight saving), else the fixed offset now."""
    name = zone_name()
    if name:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    return datetime.now().astimezone().tzinfo


def _aware(moment):
    return moment if moment.tzinfo else moment.replace(tzinfo=_zone())


def repeat_rule(repeat):
    """'weekly' -> 'FREQ=WEEKLY'; an RRULE as written stays; '' -> ''."""
    words = str(repeat or "").strip()
    if not words or words.lower() in ("no", "none", "never", "once"):
        return ""
    if words.lower() in REPEATS:
        return REPEATS[words.lower()]
    rule = re.sub(r"(?i)^RRULE:", "", words).upper()
    if re.fullmatch(r"FREQ=(DAILY|WEEKLY|MONTHLY|YEARLY)(;[A-Z]+=[A-Z0-9,+-]+)*", rule):
        return rule
    raise Failed(f"{repeat!r} isn't a repeat I know: daily, weekly, fortnightly, weekdays, monthly, yearly, "
                 "or an RRULE like FREQ=WEEKLY;BYDAY=MO,WE")


# ---------------------------------------------------------------------------
# An event, as written: {"title", "start", "end", "where", "notes", "repeat", "alarm"}
# start/end: a date (all day; end is the day after the last) or a naive local datetime.
# ---------------------------------------------------------------------------
def vcalendar(ev, uid, floating=False):
    """One event as iCal text. floating: local times with no zone (calcurse)."""
    import icalendar

    cal = icalendar.Calendar()
    cal.add("prodid", "-//Luna//calendar//EN")
    cal.add("version", "2.0")
    e = icalendar.Event()
    e.add("uid", uid)
    e.add("dtstamp", datetime.now(timezone.utc))
    e.add("summary", ev["title"])
    zone = None
    for key in ("start", "end"):
        value = ev[key]
        if isinstance(value, datetime) and not floating:
            zone = _zone()
            value = value.replace(tzinfo=zone) if value.tzinfo is None else value
        e.add("dtstart" if key == "start" else "dtend", value)
    if ev.get("where"):
        e.add("location", ev["where"])
    if ev.get("notes"):
        e.add("description", ev["notes"])
    if ev.get("repeat"):
        e.add("rrule", icalendar.vRecur.from_ical(ev["repeat"]))
    if ev.get("alarm") is not None:
        a = icalendar.Alarm()
        a.add("action", "DISPLAY")
        a.add("description", ev["title"])
        a.add("trigger", timedelta(minutes=-int(ev["alarm"])))
        e.add_component(a)
    if zone is not None and getattr(zone, "key", None):
        try:                      # icalendar 6: a VTIMEZONE, so any client reads the TZID
            cal.add_component(icalendar.Timezone.from_tzinfo(zone))
        except Exception:
            pass
    cal.add_component(e)
    return cal.to_ical().decode("utf-8")


def apply(e, changes, floating=False):
    """changes made to an icalendar VEVENT. A repeating one keeps its first
    date: a new start moves the time of day and the length of every time."""
    import icalendar

    for key, prop in (("title", "summary"), ("where", "location"), ("notes", "description")):
        if key in changes:
            e.pop(prop, None)
            if changes[key]:
                e.add(prop, changes[key])
    if "start" in changes:
        start, end = changes["start"], changes["end"]
        first = e.get("DTSTART").dt if e.get("DTSTART") is not None else None
        if e.get("RRULE") and isinstance(start, datetime) and isinstance(first, datetime):
            day = first.astimezone(_zone()).date() if first.tzinfo else first.date()
            start, end = datetime.combine(day, start.time()), datetime.combine(day, start.time()) + (end - start)
        for prop in ("dtstart", "dtend", "duration"):
            e.pop(prop, None)
        fix = (lambda t: t) if floating else (lambda t: _aware(t) if isinstance(t, datetime) else t)
        e.add("dtstart", fix(start))
        e.add("dtend", fix(end))
    if "alarm" in changes:
        e.subcomponents[:] = [c for c in e.subcomponents if c.name != "VALARM"]
        if changes["alarm"] is not None:
            a = icalendar.Alarm()
            a.add("action", "DISPLAY")
            a.add("description", changes.get("title") or str(e.get("summary") or ""))
            a.add("trigger", timedelta(minutes=-int(changes["alarm"])))
            e.add_component(a)
    e.pop("dtstamp", None)
    e.add("dtstamp", datetime.now(timezone.utc))
    seq = int(e.get("sequence", 0) or 0) + 1
    e.pop("sequence", None)
    e.add("sequence", seq)


def _same_time(a, b):
    """Two DTSTART / RECURRENCE-ID values for the same moment, zones or not."""
    def local(t):
        return t.astimezone(_zone()).replace(tzinfo=None) if isinstance(t, datetime) and t.tzinfo else t
    return local(a) == local(b)


def skip(e, occurrence, floating=False, cal=None):
    """One time of a repeating VEVENT left out: an EXDATE in the event's own zone.
    With cal, an override of that time (a client moved just that one) goes too."""
    if cal is not None:
        cal.subcomponents[:] = [c for c in cal.subcomponents if not (
            c.name == "VEVENT" and c.get("RECURRENCE-ID") is not None
            and _same_time(c.get("RECURRENCE-ID").dt, occurrence))]
    first = e.get("DTSTART").dt if e.get("DTSTART") is not None else None
    if isinstance(occurrence, datetime):
        if isinstance(first, datetime) and first.tzinfo and not floating:
            occurrence = _aware(occurrence).astimezone(first.tzinfo)
        elif not floating:
            occurrence = _aware(occurrence)
    e.add("exdate", occurrence)


# ---------------------------------------------------------------------------
# Google Calendar API
# ---------------------------------------------------------------------------
def _access():
    import requests

    with _lock:
        if _token["value"] and time.time() < _token["until"]:
            return _token["value"]
    try:
        r = requests.post(TOKEN, timeout=TIMEOUT, data={
            "client_id": _get("calendar.google_api.client_id"), "client_secret": _get("calendar.google_api.client_secret"),
            "refresh_token": _get("calendar.google_api.refresh_token"), "grant_type": "refresh_token"})
    except requests.RequestException as e:
        raise Failed(f"couldn't reach Google ({type(e).__name__})")
    got = _json(r)
    if r.status_code != 200 or not got.get("access_token"):
        why = got.get("error_description") or got.get("error") or r.status_code
        raise Failed(f"Google didn't accept the saved sign-in ({why}): run /calendar connect again")
    with _lock:
        _token.update(value=got["access_token"], until=time.time() + int(got.get("expires_in", 3600)) - 60)
    return got["access_token"]


def _json(r):
    """A reply's JSON object, or {} when it isn't one (an HTML error page)."""
    try:
        got = r.json()
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def _google(method, path, retry=True, **kw):
    import requests

    try:
        r = requests.request(method, API + path, timeout=TIMEOUT,
                             headers={"Authorization": f"Bearer {_access()}"}, **kw)
    except requests.RequestException as e:
        raise Failed(f"couldn't reach Google Calendar ({type(e).__name__})")
    if r.status_code == 401 and retry:
        with _lock:
            _token["value"] = ""
        return _google(method, path, retry=False, **kw)
    if r.status_code >= 400:
        why = (_json(r).get("error") or {}).get("message") if isinstance(_json(r).get("error"), dict) else ""
        raise Failed(f"Google Calendar said {r.status_code}: {why or r.reason}")
    return _json(r)


def _calendar_path():
    return "/calendars/" + quote(str(_get("calendar.google_api.calendar_id") or "primary"), safe="")


_google_zone = {"name": ""}     # the calendar's own zone, from Google: a PC whose zone isn't known (Windows)


def _google_time(value):
    if isinstance(value, datetime):
        out = {"dateTime": _aware(value).isoformat()}
        zone = zone_name() or _google_zone["name"]
        if not zone:
            try:
                _google_zone["name"] = zone = _google("GET", _calendar_path()).get("timeZone", "")
            except Failed:
                zone = ""
        if zone:
            out["timeZone"] = zone      # a repeating event needs it
        return out
    return {"date": value.isoformat()}


def _google_body(ev):
    body = {}
    if "title" in ev:
        body["summary"] = ev["title"]
    if "where" in ev:
        body["location"] = ev["where"] or ""
    if "notes" in ev:
        body["description"] = ev["notes"] or ""
    if "start" in ev:
        body["start"], body["end"] = _google_time(ev["start"]), _google_time(ev["end"])
    if ev.get("repeat"):
        body["recurrence"] = ["RRULE:" + ev["repeat"]]
    if "alarm" in ev:
        body["reminders"] = ({"useDefault": False, "overrides": [{"method": "popup", "minutes": int(ev["alarm"])}]}
                             if ev["alarm"] is not None else {"useDefault": True})
    return body


def _rfc3339(moment):
    return _aware(moment).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_google(t):
    if "dateTime" in t:
        return datetime.fromisoformat(t["dateTime"].replace("Z", "+00:00"))
    return date.fromisoformat(t["date"])


def google_read(start=None, end=None):
    """The Google calendar's events from READ_BACK days ago to READ_AHEAD ahead,
    as an icalendar Calendar (repeats already expanded by Google), each with
    X-LUNA-REF: where to change it."""
    import icalendar

    today = datetime.combine(date.today(), datetime.min.time())
    start, end = start or today - timedelta(days=READ_BACK), end or today + timedelta(days=READ_AHEAD)
    cal = icalendar.Calendar()
    cal.add("prodid", "-//Luna//google//EN")
    cal.add("version", "2.0")
    try:
        info = _google("GET", _calendar_path())
        cal.add("x-wr-calname", info.get("summary") or "Google Calendar")
        _google_zone["name"] = info.get("timeZone", "") or _google_zone["name"]
    except Failed:
        raise
    except Exception:
        pass
    page = ""
    for _ in range(20):
        params = {"singleEvents": "true", "timeMin": _rfc3339(start), "timeMax": _rfc3339(end),
                  "maxResults": 2500, "orderBy": "startTime"}
        if page:
            params["pageToken"] = page
        got = _google("GET", _calendar_path() + "/events", params=params)
        for item in got.get("items", []):
            declined = any(a.get("self") and a.get("responseStatus") == "declined" for a in item.get("attendees", []))
            if item.get("status") == "cancelled" or "start" not in item or declined \
                    or item.get("eventType") == "workingLocation":
                continue
            e = icalendar.Event()
            e.add("uid", item.get("iCalUID") or item["id"])
            e.add("summary", item.get("summary") or "(no title)")
            if item.get("location"):
                e.add("location", item["location"])
            e.add("dtstart", _parse_google(item["start"]))
            e.add("dtend", _parse_google(item.get("end") or item["start"]))
            e.add("x-luna-ref", json.dumps({"kind": "google", "id": item["id"],
                                            "series": item.get("recurringEventId", "")}))
            reminders = item.get("reminders") or {}
            if reminders.get("useDefault") or reminders.get("overrides"):
                a = icalendar.Alarm()
                a.add("action", "DISPLAY")
                a.add("trigger", timedelta(minutes=-10))
                e.add_component(a)
            cal.add_component(e)
        page = got.get("nextPageToken", "")
        if not page:
            break
    return cal


def google_add(ev):
    got = _google("POST", _calendar_path() + "/events", json=_google_body(ev))
    return got.get("id", "")


def google_change(ref, changes, every=False):
    """changes: the event's keys to set. every: a repeating event's whole series."""
    eid = ref["series"] if every and ref.get("series") else ref["id"]
    if every and ref.get("series") and "start" in changes:
        # the series keeps its first date; only the time of day and length move
        series = _google("GET", f"{_calendar_path()}/events/{quote(eid, safe='')}")
        first = _parse_google(series["start"])
        changes = dict(changes)
        if isinstance(changes["start"], datetime) and isinstance(first, datetime):
            day = first.astimezone(_zone()).date() if first.tzinfo else first.date()
            length = changes["end"] - changes["start"]
            changes["start"] = datetime.combine(day, changes["start"].time())
            changes["end"] = changes["start"] + length
    _google("PATCH", f"{_calendar_path()}/events/{quote(eid, safe='')}", json=_google_body(changes))


def google_delete(ref, every=False):
    eid = ref["series"] if every and ref.get("series") else ref["id"]
    _google("DELETE", f"{_calendar_path()}/events/{quote(eid, safe='')}")


def connect_url(port, verifier, state):
    """The Google sign-in page for /calendar connect."""
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return AUTH + "?" + urlencode({
        "client_id": _get("calendar.google_api.client_id"), "redirect_uri": f"http://127.0.0.1:{port}",
        "response_type": "code", "scope": SCOPE, "access_type": "offline", "prompt": "consent",
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state})


def connect_google(say, wait=300):
    """/calendar connect: sign in to Google in the browser and keep the refresh
    token. say: shows a line to the user. Returns True when connected."""
    import http.server
    import webbrowser

    import requests

    if not (str(_get("calendar.google_api.client_id")).strip() and str(_get("calendar.google_api.client_secret")).strip()):
        say("Put the OAuth client's ID and secret in calendar.google_api.client_id and client_secret first "
            "(docs/calendar.md, Writing: Google).")
        return False
    verifier, state, got = secrets.token_urlsafe(48), secrets.token_urlsafe(16), {}

    class Back(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            from urllib.parse import parse_qs

            q = parse_qs(urlparse(self.path).query)
            if (q.get("state") or [""])[0] == state:
                got["code"], got["error"] = (q.get("code") or [""])[0], (q.get("error") or [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Done - you can close this tab." if got.get("code") else b"That didn't work - see Luna.")

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Back)
    server.timeout = 1
    url = connect_url(server.server_port, verifier, state)
    say("Opening Google's sign-in in your browser. If it doesn't open, go to:\n" + url)
    try:
        webbrowser.open(url)
    except Exception:
        pass
    end = time.monotonic() + wait
    try:
        while not got and time.monotonic() < end:
            server.handle_request()
    finally:
        server.server_close()
    if not got.get("code"):
        say("Google sign-in " + (f"failed: {got['error']}" if got.get("error") else "timed out") + ".")
        return False
    r = requests.post(TOKEN, timeout=TIMEOUT, data={
        "client_id": _get("calendar.google_api.client_id"), "client_secret": _get("calendar.google_api.client_secret"),
        "code": got["code"], "code_verifier": verifier, "grant_type": "authorization_code",
        "redirect_uri": f"http://127.0.0.1:{server.server_port}"})
    token = r.json().get("refresh_token") if r.status_code == 200 else ""
    if not token:
        say(f"Google didn't hand back a sign-in token ({r.status_code}).")
        return False
    config.save_any("calendar.google_api.refresh_token", token)
    with _lock:
        _token.update(value=r.json().get("access_token", ""), until=time.time() + int(r.json().get("expires_in", 0)) - 60)
    say("Google Calendar connected: events can be added, changed and deleted (calendar.write decides if it asks).")
    return True


# ---------------------------------------------------------------------------
# CalDAV
# ---------------------------------------------------------------------------
DAV, CALDAV = "DAV:", "urn:ietf:params:xml:ns:caldav"


def _collection():
    url = str(_get("calendar.caldav.url")).strip()
    return url if url.endswith("/") else url + "/"


def _dav(method, url, body=None, headers=None):
    import requests

    user = str(_get("calendar.caldav.username")).strip()
    try:
        r = requests.request(method, url, data=body.encode("utf-8") if isinstance(body, str) else body,
                             headers=headers or {}, timeout=TIMEOUT,
                             auth=(user, str(_get("calendar.caldav.password"))) if user else None)
    except requests.RequestException as e:
        raise Failed(f"couldn't reach the CalDAV server ({type(e).__name__})")
    if r.status_code == 412:
        raise Failed("the event changed on the server since it was read - read the calendar again and retry")
    if r.status_code >= 400:
        raise Failed(f"the CalDAV server said {r.status_code} {r.reason}")
    return r


def caldav_read(start=None, end=None):
    """The CalDAV calendar's events overlapping the read window (masters with
    their repeat rules: senses/calendars.py expands them), each with X-LUNA-REF."""
    import icalendar
    from xml.etree import ElementTree as ET

    today = datetime.combine(date.today(), datetime.min.time())
    start, end = start or today - timedelta(days=READ_BACK), end or today + timedelta(days=READ_AHEAD)
    z = lambda t: _aware(t).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")    # noqa: E731
    query = (f'<?xml version="1.0" encoding="utf-8"?><C:calendar-query xmlns:D="DAV:" xmlns:C="{CALDAV}">'
             "<D:prop><D:getetag/><C:calendar-data/></D:prop><C:filter><C:comp-filter name=\"VCALENDAR\">"
             f'<C:comp-filter name="VEVENT"><C:time-range start="{z(start)}" end="{z(end)}"/></C:comp-filter>'
             "</C:comp-filter></C:filter></C:calendar-query>")
    base = _collection()
    r = _dav("REPORT", base, query, {"Depth": "1", "Content-Type": "application/xml; charset=utf-8"})
    out = icalendar.Calendar()
    out.add("prodid", "-//Luna//caldav//EN")
    out.add("version", "2.0")
    out.add("x-wr-calname", urlparse(base).hostname or "CalDAV")
    zones = set()
    for resp in ET.fromstring(r.content).iter(f"{{{DAV}}}response"):
        href = resp.findtext(f"{{{DAV}}}href") or ""
        etag = resp.findtext(f".//{{{DAV}}}getetag") or ""
        data = resp.findtext(f".//{{{CALDAV}}}calendar-data") or ""
        if not data.strip():
            continue
        try:
            got = icalendar.Calendar.from_ical(data)
        except Exception as e:
            logbook.info("calendar", "a CalDAV event didn't parse: %s", e)
            continue
        ref = json.dumps({"kind": "caldav", "href": urljoin(base, href), "etag": etag})
        for comp in got.subcomponents:
            if comp.name == "VTIMEZONE" and str(comp.get("TZID")) not in zones:
                zones.add(str(comp.get("TZID")))
                out.add_component(comp)
            elif comp.name == "VEVENT":
                comp.add("x-luna-ref", ref)
                out.add_component(comp)
    return out


def caldav_add(ev):
    uid = str(uuid.uuid4())
    _dav("PUT", _collection() + uid + ".ics", vcalendar(ev, uid),
         {"Content-Type": "text/calendar; charset=utf-8", "If-None-Match": "*"})
    return uid


def _caldav_edit(ref, change):
    """GET the event's file, change(the master VEVENT), PUT it back if nobody changed it since."""
    import icalendar

    r = _dav("GET", ref["href"])
    cal = icalendar.Calendar.from_ical(r.content)
    master = next((c for c in cal.walk("VEVENT") if c.get("RECURRENCE-ID") is None), None)
    if master is None:
        raise Failed("couldn't find the event in its file on the server")
    change(master, cal)
    etag = r.headers.get("ETag") or ref.get("etag")
    _dav("PUT", ref["href"], cal.to_ical().decode("utf-8"),
         {"Content-Type": "text/calendar; charset=utf-8", **({"If-Match": etag} if etag else {})})


def caldav_change(ref, changes):
    _caldav_edit(ref, lambda e, cal: apply(e, changes))


def caldav_skip(ref, occurrence):
    """One time of a repeating event left out (EXDATE), and any override of it."""
    _caldav_edit(ref, lambda e, cal: skip(e, occurrence, cal=cal))


def caldav_delete(ref):
    etag = ref.get("etag")
    _dav("DELETE", ref["href"], headers={"If-Match": etag} if etag else {})


# ---------------------------------------------------------------------------
# calcurse
# ---------------------------------------------------------------------------
def _calcurse(*args):
    exe = shutil.which("calcurse")
    if not exe:
        raise Failed("calcurse isn't installed")
    r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=TIMEOUT,
                       stdin=subprocess.DEVNULL)
    if r.returncode:
        raise Failed("calcurse said: " + ((r.stderr or r.stdout).strip().splitlines() or [f"exit {r.returncode}"])[-1][:200])
    return r.stdout


def calcurse_add(ev):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "event.ics")
        with open(path, "w", encoding="utf-8") as f:
            f.write(vcalendar(ev, str(uuid.uuid4()), floating=True))
        _calcurse("-q", "-i", path)
    return ""


def calcurse_items():
    """[(hash, start text, title, repeats)] for every calcurse appointment and event."""
    out = []
    formats = (("--format-apt", "%(start:%Y-%m-%d %H:%M)", False), ("--format-recur-apt", "%(start:%Y-%m-%d %H:%M)", True),
               ("--format-event", "%(start:%Y-%m-%d)", False), ("--format-recur-event", "%(start:%Y-%m-%d)", True))
    args = ["-G"]
    for flag, when, repeats in formats:
        args.append(f"{flag}=%(hash)\x1f{when}\x1f{int(repeats)}\x1f%m\\n")
    for line in _calcurse(*args).splitlines():
        parts = line.split("\x1f")
        if len(parts) == 4:
            out.append((parts[0], parts[1], parts[3], parts[2] == "1"))
    return out


def calcurse_hash(event):
    """The calcurse item behind an event from the calendar read, by title and start."""
    s = event["start"]
    when = s.isoformat() if event["all_day"] else s.strftime("%Y-%m-%d %H:%M")
    items = calcurse_items()
    same = [h for h, start, title, rep in items if title == event["title"] and (start == when or rep)]
    exact = [h for h, start, title, rep in items if title == event["title"] and start == when]
    hits = exact or same
    if len(hits) != 1:
        raise Failed("couldn't pick out that event in calcurse" + (" - several have that title" if hits else ""))
    return next((h, start, rep) for h, start, _t, rep in items if h == hits[0])


def _calcurse_master(event, start):
    """The VEVENT calcurse exports for this item (title and first start), with a UID."""
    import icalendar

    from senses import calendars

    cal = icalendar.Calendar.from_ical(calendars._fetch_calcurse())
    for e in cal.walk("VEVENT"):
        dt = e.get("DTSTART").dt if e.get("DTSTART") is not None else None
        shown = dt.strftime("%Y-%m-%d %H:%M") if isinstance(dt, datetime) else (dt.isoformat() if dt else "")
        if " ".join(str(e.get("SUMMARY") or "").split()) == event["title"] and shown == start:
            if e.get("UID") is None:
                e.add("uid", str(uuid.uuid4()))
            return e
    raise Failed("couldn't find that item in calcurse's export")


def _calcurse_replace(found, component):
    """component imported as a new calcurse item, then the old one (found) purged:
    import first, so a failed import loses nothing."""
    import icalendar

    cal = icalendar.Calendar()
    cal.add("prodid", "-//Luna//calendar//EN")
    cal.add("version", "2.0")
    cal.add_component(component)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "event.ics")
        with open(path, "wb") as f:
            f.write(cal.to_ical())
        _calcurse("-q", "-i", path)
    _calcurse("-q", f"--filter-hash={found}", "-P")


def calcurse_change(event, changes, every=True):
    found, start, repeats = calcurse_hash(event)
    master = _calcurse_master(event, start)
    if repeats and not every:          # this time only: skip it in the series, and add it as its own event
        skip(master, _occurrence(event), floating=True)
        _calcurse_replace(found, master)
        calcurse_add(_one_off(event, changes))
        return
    apply(master, changes, floating=True)
    _calcurse_replace(found, master)


def calcurse_delete(event, every=True):
    found, start, repeats = calcurse_hash(event)
    if repeats and not every:
        master = _calcurse_master(event, start)
        skip(master, _occurrence(event), floating=True)
        _calcurse_replace(found, master)
        return
    _calcurse("-q", f"--filter-hash={found}", "-P")


def _occurrence(event):
    """Which time of its series an event is: its recurrence id (the time it was
    first set for, even if a calendar app has moved it), else its start."""
    return event.get("occurrence") or event["start"]


def _one_off(event, changes):
    """One time of a repeating event as a plain event, with changes made to it."""
    ev = {"title": event["title"], "where": event.get("where", ""), "notes": "", "repeat": "", "alarm": None,
          "start": event["start"], "end": event["end"]}
    ev.update({k: v for k, v in changes.items() if k in ev})
    return ev


# ---------------------------------------------------------------------------
# One entry point per action, for the tool
# ---------------------------------------------------------------------------
def add(ev, calendar=""):
    kind = target(calendar)
    {"google": google_add, "caldav": caldav_add, "calcurse": calcurse_add}[kind](ev)
    logbook.info("calendar", "added %r to %s", ev["title"], kind)
    _reread()
    return kind


def change(event, changes, every=False):
    """event: one from senses/calendars.events(), with its ref. every: all the
    times of a repeating event; otherwise only the one found."""
    kind = (event.get("ref") or {}).get("kind")
    one = event.get("repeats") and not every
    if kind == "google":
        google_change(event["ref"], changes, every)
    elif kind == "caldav":
        if one:            # this time only: skipped in the series, added as its own event
            caldav_skip(event["ref"], _occurrence(event))
            caldav_add(_one_off(event, changes))
        else:
            caldav_change(event["ref"], changes)
    elif kind == "calcurse":
        calcurse_change(event, changes, every=not one)
    else:
        raise Failed(f"{event.get('calendar') or 'that calendar'} is read-only here (an iCal link)")
    logbook.info("calendar", "changed %r in %s%s", event["title"], kind, " (that time only)" if one else "")
    _reread()
    return kind


def delete(event, every=False):
    kind = (event.get("ref") or {}).get("kind")
    one = event.get("repeats") and not every
    if kind == "google":
        google_delete(event["ref"], every)
    elif kind == "caldav":
        if one:
            caldav_skip(event["ref"], _occurrence(event))
        else:
            caldav_delete(event["ref"])
    elif kind == "calcurse":
        calcurse_delete(event, every=not one)
    else:
        raise Failed(f"{event.get('calendar') or 'that calendar'} is read-only here (an iCal link)")
    logbook.info("calendar", "deleted %r from %s%s", event["title"], kind, " (that time only)" if one else "")
    _reread()
    return kind


def _reread():
    """The calendars read again, so the change shows in the next answer."""
    from senses import calendars

    calendars.refresh(wait=True, since=time.time() - 0.001)
