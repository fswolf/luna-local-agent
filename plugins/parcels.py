"""Parcel tracking - give a tracking number once, hear when it's out for delivery.

    /parcels on     starts watching, and her parcel tools appear
    /parcels off    stops (the list is kept)
    /parcels        every parcel tracked, as it is now

Any carrier, anywhere, through a tracking service that works out the
carrier from the number. Either one, with your own key:

    Ship24     ship24.com, Tracking API. The free plan tracks 10 parcels a
               month. Take a per-shipment plan, not per-call: she checks
               every parcel every half hour
    17TRACK    17track.net, Tracking API. Sold as a yearly quota of parcels

The key goes outside the repo, in ~/.config/ai-voice/parcels.json:

    {"ship24": "your key"}      or     {"17track": "your key"}

(or SHIP24_API_KEY / SEVENTEENTRACK_API_KEY). With both, "service" says
which new parcels use; each parcel stays with the one it was added on.

    "parcels": {
        "enabled": false,
        "service": "",       # ship24 or 17track; empty: whichever has a key, Ship24 first
        "every": 30,         # minutes between checks (10 at least)
        "quiet_days": 5,     # no news for this long: said once, as possibly stuck
        "keep_days": 3       # delivered parcels stay on the list this long
    }

What she does with it:
    - out for delivery, delivered, a missed delivery, waiting at a pickup
      point, a problem (held, returned, refused): said in the chat and to
      Discord's owners, and spoken; no news for quiet_days, or the service
      giving up on it: said, not spoken
    - while one is out for delivery or waiting for pickup, a line in her
      situation
    - track_parcel, list_parcels, stop_tracking_parcel; scheduled jobs can use them

Every number added goes to the tracking service, which then knows where
that parcel is going.
"""
import json
import os
import re
import threading
import time
from datetime import datetime

import requests

import config
from core import logbook

NAME = "parcels"
SUMMARY = "track parcels from any carrier (Ship24 or 17TRACK): out for delivery, delivered, problems, said as they happen"
TITLE = "Parcels"

CREDENTIALS_FILE = os.path.expanduser("~/.config/ai-voice/parcels.json")
STORE = "parcels.json"                  # in config.AGENT_DIR
SERVICES = ("ship24", "17track")
TIMEOUT = 20
BATCH = 40                              # 17TRACK's most numbers per request
LIST_IN_FULL = 8                        # more than this: list_parcels sums up

# Where a parcel is, the same words whichever service it came from.
STATUS_WORDS = {
    "pending": "waiting for its first scan", "info_received": "label made, not picked up yet",
    "in_transit": "on its way", "out_for_delivery": "out for delivery", "failed_attempt": "delivery missed",
    "available_for_pickup": "waiting at a pickup point", "exception": "has a problem",
    "delivered": "delivered", "expired": "no longer tracked by the carrier",
}
COUNTED = {"pending": "waiting for a first scan", "info_received": "label made", "in_transit": "on the way",
           "out_for_delivery": "out for delivery", "failed_attempt": "delivery missed",
           "available_for_pickup": "at a pickup point", "exception": "with a problem", "delivered": "delivered",
           "expired": "no longer tracked"}
NOW_FOR = 36 * 3600                     # the situation line drops a parcel whose "out for delivery" is older than this
DONE = {"delivered", "expired"}
TOLD = {"out_for_delivery", "failed_attempt", "available_for_pickup", "exception", "delivered", "expired"}
SPOKEN = {"out_for_delivery", "failed_attempt", "available_for_pickup", "exception", "delivered"}
NOW_LINE = {"out_for_delivery", "available_for_pickup"}

_running = False
_stop = threading.Event()
_thread = None
_lock = threading.RLock()               # the list, and its file
_checking = threading.Lock()            # one round of checks at a time


class Cant(Exception):
    """A service that didn't answer, in words she can pass on."""


# ---------------------------------------------------------------------------
# Settings and keys
# ---------------------------------------------------------------------------
def settings():
    s = config.plugin_settings(NAME)

    def number(key, default, least):
        try:
            return max(least, float(s.get(key) if s.get(key) is not None else default))
        except (TypeError, ValueError):
            return float(default)

    service = str(s.get("service") or "").strip().lower().replace(" ", "")
    return {"service": service if service in SERVICES else "",
            "every": number("every", 30, 10), "quiet_days": number("quiet_days", 5, 1),
            "keep_days": number("keep_days", 3, 0)}


def keys():
    """{service: key} from the credentials file and the environment. A broken file
    raises ValueError naming what's wrong."""
    data = {}
    if os.path.exists(CREDENTIALS_FILE):
        try:
            with open(CREDENTIALS_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            raise ValueError(f"couldn't read {CREDENTIALS_FILE} ({e})") from None
        if not isinstance(data, dict):
            raise ValueError(f'{CREDENTIALS_FILE} should be one {{"ship24": "your key"}} object')
    found = {"ship24": str(data.get("ship24") or "").strip() or os.environ.get("SHIP24_API_KEY", "").strip(),
             "17track": str(data.get("17track") or "").strip() or os.environ.get("SEVENTEENTRACK_API_KEY", "").strip()}
    return {k: v for k, v in found.items() if v and not v.lower().startswith(("your", "paste", "put"))}


def service_for_new():
    """Which service a new parcel goes to, or "" with no key."""
    have = keys()
    wanted = settings()["service"]
    if wanted:
        return wanted if wanted in have else ""
    return next((s for s in SERVICES if s in have), "")


# ---------------------------------------------------------------------------
# The list, kept in her folder
# ---------------------------------------------------------------------------
_parcels = []                           # [parcel dict], see _new
_loaded = False


def _path():
    return os.path.join(config.AGENT_DIR, STORE)


def _load():
    global _parcels, _loaded
    with _lock:
        if _loaded:
            return
        try:
            with open(_path(), encoding="utf-8") as f:
                got = json.load(f)
            _parcels = [{**_new("", "", ""), **p} for p in got if isinstance(p, dict) and p.get("number")] \
                if isinstance(got, list) else []                 # fields added since are filled in
        except FileNotFoundError:
            _parcels = []
        except (OSError, ValueError) as e:
            logbook.warn(NAME, "couldn't read %s (%s): starting an empty list", _path(), e)
            _parcels = []
        _loaded = True


def _save():
    with _lock:
        os.makedirs(config.AGENT_DIR, exist_ok=True)
        part = _path() + ".part"
        with open(part, "w", encoding="utf-8") as f:
            json.dump(_parcels, f, indent=1)
        os.replace(part, _path())


def _new(number, label, service):
    now = time.time()
    return {"number": number, "label": label, "service": service, "tracker": "", "added": now,
            "status": "pending", "said": "", "said_day": "", "event": "", "where": "", "when": "", "carrier": "",
            "eta": "", "changed": now, "quiet_said": False, "done_at": 0}


def _today():
    return datetime.now().strftime("%Y-%m-%d")


def clean_number(text):
    """What was typed or heard, as the number: spaces out, capitals. Dashes stay:
    17TRACK takes them as part of a number."""
    number = re.sub(r"\s+", "", str(text or "")).upper().strip("-")
    return number if re.fullmatch(r"[A-Z0-9][A-Z0-9-]{3,48}[A-Z0-9]", number) else ""


def _name(p):
    return f"{p['label']} ({p['number']})" if p["label"] else p["number"]


def find(which):
    """Parcels whose number or label matches what was said."""
    want = str(which or "").strip().lower()
    number = clean_number(which)
    with _lock:
        return [p for p in _parcels if (number and p["number"] == number)
                or (want and (want in p["label"].lower() or want in p["number"].lower()))]


# ---------------------------------------------------------------------------
# The services
# ---------------------------------------------------------------------------
def _call(method, url, key_header, key, body=None):
    try:
        r = requests.request(method, url, headers={key_header: key, "Content-Type": "application/json"},
                             json=body, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise Cant(f"couldn't reach {url.split('/')[2]} ({str(e)[:80]})") from e
    if r.status_code in (401, 403):
        raise Cant(f"{url.split('/')[2]} refused the key (in {CREDENTIALS_FILE})")
    if r.status_code == 429:
        raise Cant(f"{url.split('/')[2]} says too many requests for now: tried again at the next check")
    try:
        data = r.json()
    except ValueError:
        raise Cant(f"{url.split('/')[2]} answered {r.status_code}, not in JSON") from None
    if r.status_code >= 400:
        errors = data.get("errors") if isinstance(data, dict) else None
        why = (errors[0].get("message") if errors and isinstance(errors[0], dict) else "") or \
              (data.get("message") if isinstance(data, dict) else "") or f"error {r.status_code}"
        raise Cant(f"{url.split('/')[2]}: {why}")
    return data


def _local(stamp):
    """An event's time as local words ('today 14:32'), or ""."""
    if not stamp:
        return ""
    try:
        moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if moment.tzinfo:
        moment = moment.astimezone().replace(tzinfo=None)
    from core import timeutil
    return timeutil.friendly(moment)


def _day(stamp):
    """YYYY-MM-DD from an estimate, whatever form it came in."""
    text = str(stamp or "")
    return text[:10] if re.match(r"\d{4}-\d{2}-\d{2}", text) else ""


# Ship24 ------------------------------------------------------------------
SHIP24 = "https://api.ship24.com/public/v1"


def _ship24_reading(tracking):
    shipment = tracking.get("shipment") or {}
    events = [e for e in tracking.get("events") or [] if isinstance(e, dict)]
    latest = max(events, key=lambda e: str(e.get("occurrenceDatetime") or e.get("datetime") or ""),
                 default={})                             # the newest, whatever order they came in
    delivery = shipment.get("delivery") or {}
    eta = delivery.get("estimatedDeliveryDate") or (delivery.get("courierEstimatedDeliveryDate") or {}).get("from")
    status = shipment.get("statusMilestone") or "pending"
    return {"status": status if status in STATUS_WORDS else "in_transit" if latest else "pending",
            "event": str(latest.get("status") or ""), "where": str(latest.get("location") or ""),
            "when": str(latest.get("occurrenceDatetime") or latest.get("datetime") or ""),
            "carrier": str(latest.get("courierCode") or ""), "eta": _day(eta)}


def ship24_add(p, key):
    data = _call("POST", f"{SHIP24}/trackers/track", "Authorization", f"Bearer {key}",
                 {"trackingNumber": p["number"]})       # the number only: the label ("lab reagents for ...") stays here
    tracking = ((data.get("data") or {}).get("trackings") or [{}])[0]
    p["tracker"] = str((tracking.get("tracker") or {}).get("trackerId") or "")
    if not p["tracker"]:
        raise Cant("Ship24 didn't give the parcel a tracker")
    return _ship24_reading(tracking)


def ship24_check(parcels, key):
    out = {}
    for p in parcels:
        try:
            data = _call("GET", f"{SHIP24}/trackers/{p['tracker']}/results", "Authorization", f"Bearer {key}")
            trackings = (data.get("data") or {}).get("trackings") or []
            out[p["number"]] = _ship24_reading(trackings[0]) if trackings else None
        except Cant as e:
            out[p["number"]] = str(e)
            if "refused the key" in str(e) or "too many requests" in str(e):
                for q in parcels:
                    out.setdefault(q["number"], str(e))
                break
    return out


# 17TRACK -----------------------------------------------------------------
TRACK17 = "https://api.17track.net/track/v2.2"
_17STATUS = {"NotFound": "pending", "InfoReceived": "info_received", "InTransit": "in_transit",
             "Expired": "expired", "AvailableForPickup": "available_for_pickup",
             "OutForDelivery": "out_for_delivery", "DeliveryFailure": "failed_attempt",
             "Delivered": "delivered", "Exception": "exception"}


def _17_reading(item):
    info = item.get("track_info") or {}
    latest = info.get("latest_event") or {}
    providers = ((info.get("tracking") or {}).get("providers")) or []
    carrier = ((providers[0].get("provider") or {}).get("name") if providers else "") or ""
    eta = ((info.get("time_metrics") or {}).get("estimated_delivery_date") or {}).get("from")
    status = _17STATUS.get((info.get("latest_status") or {}).get("status"), "pending")
    return {"status": status, "event": str(latest.get("description") or ""), "where": str(latest.get("location") or ""),
            "when": str(latest.get("time_iso") or ""), "carrier": str(carrier), "eta": _day(eta)}


ALREADY = -18019901                     # 17TRACK: that number is already registered on this account


def _17_call(path, key, body):
    data = _call("POST", f"{TRACK17}/{path}", "17token", key, body)
    if not isinstance(data, dict):
        raise Cant("17TRACK answered something unexpected")
    if data.get("code") not in (0, None):                # the whole request refused: a bad key, no quota
        errors = (data.get("data") or {}).get("errors") or []
        why = errors[0].get("message") if errors and isinstance(errors[0], dict) else f"error {data.get('code')}"
        raise Cant(f"17TRACK: {why}")
    return data


def _17_rejected(data):
    """{number: (code, message)} for the numbers it turned down."""
    out = {}
    for r in (data.get("data") or {}).get("rejected") or []:
        if isinstance(r, dict):
            error = r.get("error") or {}
            out[r.get("number")] = (error.get("code"), str(error.get("message") or "refused"))
    return out


def track17_add(p, key):
    data = _17_call("register", key, [{"number": p["number"]}])
    code, why = _17_rejected(data).get(p["number"], (None, ""))
    if why and code != ALREADY and "already" not in why.lower():   # one already on the account can simply be read
        raise Cant(f"17TRACK: {why}")
    got = track17_check([p], key).get(p["number"])
    return got if isinstance(got, dict) else {"status": "pending"}


def track17_check(parcels, key):
    out = {}
    for i in range(0, len(parcels), BATCH):
        batch = parcels[i:i + BATCH]
        try:
            data = _17_call("gettrackinfo", key, [{"number": p["number"]} for p in batch])
        except Cant as e:
            out.update({p["number"]: str(e) for p in parcels if p["number"] not in out})
            break
        for item in (data.get("data") or {}).get("accepted") or []:
            out[item.get("number")] = _17_reading(item)
        for number, (_code, why) in _17_rejected(data).items():
            out[number] = f"17TRACK: {why}"
    return out


def track17_stop(p, key):
    try:
        _17_call("stoptrack", key, [{"number": p["number"]}])
    except Cant as e:
        logbook.info(NAME, "17TRACK didn't stop %s: %s", p["number"], e)


ADD = {"ship24": ship24_add, "17track": track17_add}
CHECK = {"ship24": ship24_check, "17track": track17_check}


# ---------------------------------------------------------------------------
# What changed, in words
# ---------------------------------------------------------------------------
def _said(p, status):
    words = {"out_for_delivery": f"{_name(p)} is out for delivery",
             "delivered": f"{_name(p)} was delivered",
             "failed_attempt": f"Delivery of {_name(p)} was missed",
             "available_for_pickup": f"{_name(p)} is waiting at a pickup point",
             "exception": f"{_name(p)} has a problem",
             "expired": f"{_name(p)} is no longer tracked: the carrier stopped updating it"}[status]
    detail = p["event"] + (f", {p['where']}" if p["where"] and p["where"] not in p["event"] else "")
    if detail and status not in ("expired",):
        words += f": {detail}"
    return words + "."


def apply(p, reading, now=None):
    """Take a fresh reading into p. [(what, text)] worth saying."""
    now = now or time.time()
    moved = any(reading.get(k) and reading.get(k) != p[k] for k in ("status", "event", "when"))
    for k in ("status", "event", "where", "when", "carrier"):
        if reading.get(k):
            p[k] = reading[k]
    p["eta"] = reading.get("eta") or ""                  # an estimate the service withdrew is gone
    if moved:
        p["changed"], p["quiet_said"] = now, False
    if p["status"] in DONE and not p["done_at"]:
        p["done_at"] = now
    if p["status"] not in TOLD:
        p["said"] = ""                                   # moved on: the same news later is news again
        return []
    again = (p["status"] == "out_for_delivery" and moved and p.get("said_day") != _today())   # a second day's try
    if p["said"] != p["status"] or again:
        p["said"], p["said_day"] = p["status"], _today()
        return [(p["status"], _said(p, p["status"]))]
    return []


def quiet(p, now=None):
    """[("quiet", text)] once, when a parcel on its way has had no news for quiet_days."""
    now = now or time.time()
    gap = settings()["quiet_days"] * 86400
    if p["status"] in DONE or p["quiet_said"] or now - p["changed"] < gap:
        return []
    p["quiet_said"] = True
    days = round((now - p["changed"]) / 86400)
    return [("quiet", f"No news on {_name(p)} for {days} days: it may be stuck"
                      + (f" (last: {p['event']})." if p["event"] else "."))]


def _tell(what, text):
    logbook.info(NAME, text)
    try:
        import ui
        ui.add_message("system", text)
    except Exception:
        pass
    try:
        from plugins import discord
        discord.tell_owners(text)
    except Exception:
        pass
    if what in SPOKEN:
        try:
            from voice.speech import speak
            speak(text)
        except Exception:
            pass


def check(tell=True):
    """One round: every parcel still moving, asked about. {number: reason} for any not answered."""
    with _checking:
        return _check(tell)


def _check(tell):
    _load()
    try:
        have = keys()
    except ValueError as e:
        logbook.warn(NAME, "not checked: %s", e)
        return {"*": str(e)}
    now = time.time()
    keep = settings()["keep_days"] * 86400
    with _lock:
        _parcels[:] = [p for p in _parcels if not (p["done_at"] and now - p["done_at"] > keep)]
        moving = [dict(p) for p in _parcels if p["status"] not in DONE]
    failed, said = {}, []
    for service in SERVICES:
        mine = [p for p in moving if p["service"] == service and (p["tracker"] or service != "ship24")]
        if not mine:
            continue
        if service not in have:
            failed.update({p["number"]: f"no {service} key any more (in {CREDENTIALS_FILE})" for p in mine})
            continue
        got = CHECK[service](mine, have[service])
        with _lock:
            for p in _parcels:
                reading = got.get(p["number"]) if p["service"] == service else None
                if isinstance(reading, str):
                    failed[p["number"]] = reading
                elif reading:
                    said += apply(p, reading, now)
    with _lock:
        for p in _parcels:                               # not for one the service didn't answer about
            if p["number"] not in failed:
                said += quiet(p, now)
        _save()
    if tell:
        for what, text in said:
            _tell(what, text)
    if failed:
        logbook.warn(NAME, "not checked: %s", "; ".join(f"{k}: {v}" for k, v in failed.items()))
    return failed


# ---------------------------------------------------------------------------
# Her tools
# ---------------------------------------------------------------------------
def _describe(p, detail=False):
    text = f"{_name(p)}: {STATUS_WORDS.get(p['status'], p['status'])}"
    if p["status"] not in DONE and p["eta"]:
        text += f", expected {_eta_words(p['eta'])}"
    if detail or p["status"] not in ("in_transit", "pending", "info_received"):
        last = ", ".join(x for x in (p["event"], p["where"], _local(p["when"])) if x)
        if last:
            text += f" (last: {last})"
    if detail and p["carrier"]:
        text += f". Carrier: {p['carrier']}"
    return text + "."


def _eta_words(day):
    try:
        moment = datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        return day
    from core import timeutil
    return timeutil.friendly(moment).rsplit(" ", 1)[0]       # the day, without a made-up 00:00


def track_parcel(number="", label=""):
    _load()
    clean = clean_number(number)
    if not clean:
        return (f"{number!r} isn't a tracking number (5 to 50 letters and digits). Ask for it again, "
                "typed or pasted if you can.")
    label = " ".join(str(label or "").split())[:60]
    with _lock:
        known = next((p for p in _parcels if p["number"] == clean), None)
        if known:
            if label and label != known["label"]:
                known["label"] = label
                _save()
            return f"Already tracking it. {_describe(known, detail=True)}"
    try:
        service = service_for_new()
    except ValueError as e:
        return f"Can't track parcels: {e}. Tell the user."
    if not service:
        return (f"No tracking service key is set up, so parcels can't be tracked. Tell the user: "
                f"a Ship24 or 17TRACK key goes in {CREDENTIALS_FILE}.")
    p = _new(clean, label, service)
    try:
        reading = ADD[service](p, keys()[service])
    except Cant as e:
        return f"Couldn't add {clean}: {e}. Tell the user."
    with _lock:
        if any(q["number"] == clean for q in _parcels):  # added by another turn while this one asked
            return f"Already tracking {clean}."
        _parcels.append(p)
        apply(p, reading)
        p["said"] = p["status"] if p["status"] in TOLD else ""   # where it is now is in this answer, not a notice
        p["said_day"] = _today()
        _save()
    return (f"Now tracking {_name(p)}. {_describe(p, detail=True)} "
            "If the number was said aloud, say it back so they can check it was heard right.")


def list_parcels(which=""):
    _load()
    if which:
        found = find(which)
        if not found:
            return f"No parcel matches {which!r}."
        return "\n".join(_describe(p, detail=True) for p in found)
    with _lock:
        parcels = list(_parcels)
    if not parcels:
        return "No parcels are being tracked."
    if len(parcels) <= LIST_IN_FULL:
        return "\n".join(_describe(p) for p in parcels)
    counts = {}
    for p in parcels:
        counts[p["status"]] = counts.get(p["status"], 0) + 1
    due = [p for p in parcels if p["eta"] == _today() and p["status"] not in DONE]
    worth = [p for p in parcels if p["status"] in ("out_for_delivery", "failed_attempt", "available_for_pickup",
                                                   "exception") or p["quiet_said"] or p in due]
    lines = [f"{len(parcels)} parcels: " + ", ".join(f"{n} {COUNTED.get(s, s)}" for s, n in sorted(
        counts.items(), key=lambda kv: -kv[1])) + "."]
    if due:
        lines.append(f"Expected today: {len(due)}.")
    lines += [_describe(p) for p in worth[:LIST_IN_FULL]]
    if len(worth) > LIST_IN_FULL:
        lines.append(f"...and {len(worth) - LIST_IN_FULL} more worth a look: ask about one by name or number.")
    return "\n".join(lines)


def stop_tracking_parcel(which=""):
    _load()
    found = find(which)
    if not found:
        return f"No parcel matches {which!r}."
    if len(found) > 1:
        return "More than one matches - ask which: " + "; ".join(_name(p) for p in found)
    p = found[0]
    if p["service"] == "17track" and p["status"] not in DONE:
        try:
            key = keys().get("17track")
        except ValueError:
            key = ""                                     # still taken off her list; 17TRACK stops on its own in time
        if key:
            track17_stop(p, key)
    with _lock:
        _parcels[:] = [q for q in _parcels if q["number"] != p["number"]]
        _save()
    return f"Stopped tracking {_name(p)}."


def prompt_line(private=True):
    """While a parcel is out for delivery or waiting to be picked up."""
    moment = time.time()
    with _lock:
        now = [p for p in _parcels if p["status"] in NOW_LINE and moment - p["changed"] < NOW_FOR]
    if not now:
        return ""
    return "Parcels: " + " ".join(f"{_name(p)} is {STATUS_WORDS[p['status']]}." for p in now) + "\n"


def _register_tools():
    import tools

    tools.register_external(
        "track_parcel",
        "Start tracking a parcel by its tracking number, from any carrier. Its news (out for delivery, "
        "delivered, a problem) is then said as it happens. If the number was said aloud rather than typed, "
        "read it back and wait for a yes before calling this.",
        {"number": {"type": "string", "description": "The tracking number, as given."},
         "label": {"type": "string", "description": "What it is or who it's for, in a few words, if they said."}},
        required=("number",), run=track_parcel, group="Parcels",
        available=running, why=lambda: "parcel tracking is off - /parcels on",
    )
    tools.register_external(
        "list_parcels",
        "The parcels being tracked and where each one is. Name one (by what it is or its number) for its details.",
        {"which": {"type": "string", "description": "One parcel, by label or number. Leave out for all."}},
        run=list_parcels, group="Parcels",
        available=running, why=lambda: "parcel tracking is off - /parcels on",
    )
    tools.register_external(
        "stop_tracking_parcel",
        "Stop tracking a parcel, by what it is or its number.",
        {"which": {"type": "string", "description": "The parcel, by label or number."}},
        required=("which",), run=stop_tracking_parcel, group="Parcels",
        available=running, why=lambda: "parcel tracking is off - /parcels on",
    )


# ---------------------------------------------------------------------------
# Plugin interface
# ---------------------------------------------------------------------------
def available():
    return True


def why_unavailable():
    try:
        have = keys()
    except ValueError as e:
        return str(e)
    if not have:
        return f"no tracking service key: a Ship24 or 17TRACK key goes in {CREDENTIALS_FILE}"
    wanted = settings()["service"]
    if wanted and wanted not in have:
        return f"plugins.parcels.service is {wanted}, but there's no {wanted} key in {CREDENTIALS_FILE}"
    return ""


def running():
    return _running


def _loop():
    while not _stop.wait(settings()["every"] * 60):
        try:
            check()
        except Exception:
            logbook.exception(NAME, "checking the parcels failed")


def start(model=None):
    global _running, _thread
    problem = why_unavailable()
    if problem:
        return False, problem
    _load()
    _stop.clear()
    _running = True
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, daemon=True, name="parcels-watch")
        _thread.start()
    threading.Thread(target=check, daemon=True, name="parcels-first").start()
    with _lock:
        n = sum(1 for p in _parcels if p["status"] not in DONE)
    return True, f"parcel tracking is on ({service_for_new()}): {n} on their way"


def stop():
    global _running
    _running = False
    _stop.set()
    return True, "parcel tracking is off (the list is kept)"


def status():
    _load()
    lines = [f"parcels: {'on' if _running else 'off'}"]
    with _lock:
        lines += [f"  {_describe(p)} [{p['service']}]" for p in _parcels]
    if len(lines) == 1:
        lines.append("  none tracked")
    return "\n".join(lines)


_register_tools()
