"""OpenSERP - your own search server behind her web search.

    /openserp on           use it (saved)
    /openserp off          back to the usual engines
    /openserp              status: the server, its engines, how it's doing
    /openserp <words>      search it yourself, results shown here
    /openserp read <url>   read one page through it

OpenSERP (github.com/karust/openserp) is a small server you run: it searches
Google, Bing, Yandex, Baidu, DuckDuckGo and Ecosia in a real browser, and can
open a page the same way and give back its text. Nothing here is a new tool
for her. While it's on, the ones she has work through it:

    web_search, research   ask it first. When it's down or finds nothing,
                           they go to the usual engines (web_search.engines)
    read_page, research    still read pages themselves, and hand it only the
                           ones they can't: a page that needs JavaScript, one
                           that turns scripts away, a PDF

Setup:
    1. Run it, on this PC or a server of yours, with Docker:
           docker run -d --restart unless-stopped --init -p 7000:7000 \\
               karust/openserp serve -a 0.0.0.0 -p 7000
       Anyone who can reach that port can use it, so keep it on your own
       network (-p 127.0.0.1:7000:7000 for this PC only).
    2. Set the address and /openserp on:

    "openserp": {
        "enabled": false,
        "url": "http://localhost:7000",    # where it answers
        "engines": "",                       # "google, bing, baidu"; empty = all it has
        "timeout": 30                        # seconds to wait for a search or a page
    }

Pages on your own network stay closed to her here too: the address is checked
before it's handed over and again where it ended up (web_search.allow_local),
and OpenSERP has a block of its own (allow_private_networks, leave it off).
"""
import re
import threading
import time

import config
from core import logbook

NAME = "openserp"
TITLE = "OpenSERP"
SUMMARY = "your own search server behind web search: Google, Bing, Baidu and more, and pages that need a browser"

DEFAULTS = {"url": "http://localhost:7000", "engines": "", "timeout": 30}
CONNECT_TIMEOUT = 4            # seconds to find out it isn't there
DOWN_FOR = 60                  # seconds it's left alone after that, so each search doesn't wait again
MAX_REPLY = 8 * 1024 * 1024    # bytes of one answer
MAX_PAGE = 1_000_000           # characters of a page looked through for the part she wants
_ADS = {"ad", "ads", "sponsored"}
_SHORT = {"duck": "duckduckgo", "ddg": "duckduckgo"}

class NotIt(RuntimeError):
    """Something answers there, and it isn't OpenSERP."""


_running = False
_lock = threading.Lock()
_down_until = 0.0
_told = False                  # you've been told it's down, this time round
_last = ""                     # how the last search went, for the status


def settings():
    s = config.plugin_settings(NAME)
    names = s.get("engines") or []
    names = names if isinstance(names, (list, tuple)) else str(names).split(",")
    names = [str(n).strip().lower() for n in names if str(n).strip()]
    names = [_SHORT.get(n, n) for n in names if n not in ("auto", "all")]
    try:
        timeout = max(5.0, min(float(s.get("timeout", DEFAULTS["timeout"])), 180.0))
    except (TypeError, ValueError):
        timeout = float(DEFAULTS["timeout"])
    url = str(s.get("url") or DEFAULTS["url"]).strip().rstrip("/")
    if url and "://" not in url:
        url = "http://" + url
    return {"url": url, "engines": list(dict.fromkeys(names)), "timeout": timeout}


def _get(path, params=None, timeout=None):
    import requests

    return requests.get(settings()["url"] + path, params=params, stream=True,
                        timeout=(CONNECT_TIMEOUT, timeout or settings()["timeout"]))


def _why(status, data):
    """An error answer in a few words, however it's wrapped."""
    said = data
    for _ in range(3):
        if not isinstance(said, dict):
            break
        said = said.get("error") or said.get("message") or said.get("reason") or said.get("detail") or ""
    said = " ".join(str(said or "").split())[:200]
    return f"OpenSERP answered {status}" + (f": {said}" if said else "")


def _ask(path, params=None, timeout=None):
    """One question to the server: its JSON, or raise with why not. Not
    reachable at all: it's left alone for a minute, and you're told once."""
    global _down_until, _told
    import json

    import requests

    if time.monotonic() < _down_until:
        raise RuntimeError("OpenSERP wasn't answering a moment ago")
    try:
        r = _get(path, params, timeout)
        try:
            raw = r.raw.read(MAX_REPLY + 1, decode_content=True) or b""
        finally:
            r.close()
    except requests.exceptions.ReadTimeout:
        raise RuntimeError(f"OpenSERP took longer than {timeout or settings()['timeout']:.0f} seconds") from None
    except requests.exceptions.RequestException as e:
        with _lock:
            _down_until = time.monotonic() + DOWN_FOR
            tell, _told = _running and not _told, True
        if tell:
            logbook.tell(f"OpenSERP isn't answering at {settings()['url']}. Searching the usual way until it does.")
        raise RuntimeError(f"couldn't reach OpenSERP at {settings()['url']} ({type(e).__name__})") from None
    except Exception as e:                              # urllib3's own, reading the body
        raise RuntimeError(f"OpenSERP's answer broke off ({type(e).__name__})") from None
    with _lock:
        _told = False
    if len(raw) > MAX_REPLY:
        raise RuntimeError("OpenSERP's answer was too long")
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        data = None
    if data is None and r.status_code < 500:       # over that it's in trouble, or a proxy with it still starting
        raise NotIt(f"what answers at {settings()['url']} isn't OpenSERP")
    if r.status_code != 200:
        raise RuntimeError(_why(r.status_code, data))
    return data


def _names(found):
    """Engine names out of a list of names, or of {"name": ...}."""
    out = [str((e.get("name") or e.get("engine") or "") if isinstance(e, dict) else e).strip().lower()
           for e in found or () if e]
    return [n for n in dict.fromkeys(out) if n]


def engines():
    """What the server can search, [] when it doesn't say."""
    data = _ask("/mega/engines", timeout=10)
    found = data.get("engines") if isinstance(data, dict) else data
    if isinstance(found, dict):
        found = list(found)
    return _names(found if isinstance(found, list) else [])


def _dict(x):
    return x if isinstance(x, dict) else {}


def _dicts(x):
    return [e for e in x if isinstance(e, dict)] if isinstance(x, list) else []


def _same(url):
    return str(url or "").strip().split("#", 1)[0].rstrip("/")


def search(query, max_results):
    """Results the way websearch has them, best first, each with the engines
    that returned it. Raises when it can't be asked."""
    global _last
    s = settings()
    # a few more than wanted: ads and doubles go, and up to ten is one page to it either way
    params = {"text": str(query), "limit": max(10, min(int(max_results), 100)), "mode": "balanced"}
    if s["engines"]:
        params["engines"] = ",".join(s["engines"])
    try:
        data = _ask("/mega/search", params)
    except Exception as e:
        _last = f"failed: {e}"
        raise
    if not isinstance(data, dict):
        data = {"results": data}
    meta = _dict(data.get("meta"))
    failed = _names(meta.get("engines_failed"))
    asked = _names(_dict(data.get("query")).get("engines_requested")) or s["engines"]
    by = {}                                  # an address -> every engine that had it
    for c in _dicts(data.get("clusters")):
        by[_same(c.get("canonical_url"))] = _names(c.get("occurrences"))
    out, seen = [], {}
    for r in _dicts(data.get("results")):
        url = str(r.get("url") or "").strip()
        if not url.lower().startswith(("http://", "https://")) or str(r.get("type") or "").lower() in _ADS:
            continue
        names = by.get(_same(url)) or _names([r.get("engine")])
        if _same(url) in seen:
            have = seen[_same(url)]
            have += [n for n in names if n not in have]
            continue
        seen[_same(url)] = names
        out.append({"title": " ".join(str(r.get("title") or "").split()), "href": url,
                    "body": " ".join(str(r.get("snippet") or "").split()), "engines": names, "asked": asked})
    # who had nothing, from everything that came back: past the cut, an engine only looks as if it hadn't
    had = {n for names in seen.values() for n in names} | set(_names(meta.get("engines_responded")))
    for r in out:
        r["quiet"] = [n for n in asked if n in failed or n not in had]
    out = out[:max_results]
    _last = f"{len(out)} results" + (f", nothing from {', '.join(failed)}" if failed else "")
    if failed:
        logbook.info("openserp", "%s didn't answer (a captcha or a limit, usually)", ", ".join(failed))
    return out


# A page is someone else's text: these have to stay quick on ones made to be slow
# (a page of nothing but [ took 20 seconds), so what's in the square brackets is
# short and has none of its own.
# What's in a link's round ones: an address (with a pair of brackets of its own, as Wikipedia has), maybe a title
_TO = r"""\(\s*<?(?:[a-z][a-z0-9+.-]*:|/|\#|\?|\.{1,2}/)(?:[^()\s]|\([^()\s]*\))*(?:\s+["'][^"'\n]*["'])?\s*\)"""
_PICTURE = re.compile(r"!\[[^\[\]\n]{0,500}\]" + _TO, re.I)
_LINK = re.compile(r"\[([^\[\]\n]{0,500})\]" + _TO, re.I)
_CODE = re.compile(r"(^[ \t]*(```|~~~).*?^[ \t]*\2[^\n]*$|`[^`\n]+`)", re.M | re.S)


def _without_links(text):
    """Markdown with its pictures gone and its links as plain words: an
    address after every other word is most of what a page would cost.
    Code is left exactly as it is: handlers[name](event) is no link."""
    out, at = [], 0
    for m in _CODE.finditer(text):
        out += [_LINK.sub(r"\1", _PICTURE.sub("", text[at:m.start()])), m.group(0)]
        at = m.end()
    out.append(_LINK.sub(r"\1", _PICTURE.sub("", text[at:])))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in "".join(out).split("\n"))).strip()


def read(url, browser=True):
    """(text, title, where it ended up) of one page. Raises with why not."""
    data = _ask("/extract", {"url": url, "mode": "rendered" if browser else "auto"})
    page = data
    if isinstance(data, dict) and isinstance(data.get("extracted"), dict):
        page = dict(data, **data["extracted"])
    if not isinstance(page, dict):
        raise RuntimeError("OpenSERP gave an answer I can't read")
    if page.get("error"):
        raise RuntimeError(_why(200, page))
    text = _without_links(str(page.get("markdown") or page.get("content") or page.get("text") or "")[:MAX_PAGE])
    if not text:
        raise RuntimeError("there was no text on it in a browser either")
    return text, str(page.get("title") or "").strip(), str(page.get("url") or url)


# ---------------------------------------------------------------------------
# Plugin interface
# ---------------------------------------------------------------------------
def available():
    return bool(settings()["url"])


def why_unavailable():
    return "" if available() else "set plugins.openserp.url to your OpenSERP server"


def running():
    return _running


def start(model=None):
    """On, even when the server isn't up yet (a PC and a server that start
    together): searches go the usual way until it answers."""
    global _running, _down_until, _told
    from mind import webpage, websearch

    _down_until, there, found = 0.0, True, []
    try:
        found = engines()
    except NotIt as e:
        return False, f"{e}. Check plugins.openserp.url"
    except Exception as e:
        logbook.info("openserp", "not answering yet: %s", e)
        there = False
    with _lock:
        _running, _told = True, not there
    websearch.go_through(search)
    webpage.read_through(read)
    url = settings()["url"]
    logbook.info("openserp", "on at %s (%s)", url, ", ".join(found) or ("no engine list" if there else "not answering yet"))
    if not there:
        return True, (f"OpenSERP is on, but nothing answers at {url} yet. Searches go the usual way until it does; "
                      "check the address if it should be up.")
    return True, "OpenSERP is on: " + (", ".join(settings()["engines"] or found) or url)


def stop():
    global _running
    from mind import webpage, websearch

    with _lock:
        _running = False
    websearch.go_through(None)
    webpage.read_through(None)
    return True, "OpenSERP is off: searches go the usual way"


def _look_again():
    """You asked, so it's tried now, not in a minute."""
    global _down_until
    _down_until = 0.0


def status():
    s = settings()
    _look_again()
    lines = [f"openserp: {'on' if _running else 'off'}", f"  server       {s['url']}"]
    if _running:
        try:
            found = engines()
            lines.append(f"  it has       {', '.join(found) or 'no engine list'}")
        except Exception as e:
            lines.append(f"  now          {e}; searches go the usual way")
    lines.append(f"  asks         {', '.join(s['engines']) or 'every engine it has'}")
    if _last:
        lines.append(f"  last search  {_last}")
    return "\n".join(lines)


def command(text):
    from mind import webpage, websearch

    text = str(text or "").strip()
    if not text:
        return status()
    if not _running:
        return "openserp: off - /openserp on first"
    _look_again()
    try:
        if text.lower().startswith("read "):
            url, problem = webpage._tidy_url(text[5:])
            if url is None:
                return f"openserp: {problem}"
            page, title = webpage._elsewhere(url, "asked for")
            return f"openserp: {title}" if page is None else f"{title or url} ({len(page)} characters)\n\n{page[:1500]}"
        found = search(text, config.WEB_SEARCH_MAX_RESULTS)
    except Exception as e:
        return f"openserp: {e}"
    if not found:
        return f"openserp: nothing found ({_last})"
    return "\n".join(websearch.engines_note(found) + [websearch.result_line(i, r) for i, r in enumerate(found, 1)])
