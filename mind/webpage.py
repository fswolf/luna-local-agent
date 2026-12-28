"""Reading a page, rather than a search snippet about it.

web_search returns a title, roughly two hundred characters of blurb and
a URL. That is enough to answer "what's the weather" and nowhere near
enough for "what does this article actually say" - so she would
summarize the blurb and sound confident about it, which is the worst of
both.

This fetches the page and strips it to readable text. Stdlib only:
HTMLParser rather than BeautifulSoup, because one more dependency for
"delete the script tags" isn't worth it, and this way it works in the
same venv that's already there.

Three things decide whether what she reads is the article:

  * Menus, sidebars and footers are dropped, and when the page marks
    its content (<main>, <article>) only that is kept.
  * A page longer than the budget isn't cut at the top. It's split into
    passages, and the ones that match what she's looking for are kept,
    in page order - by meaning when the embedding server (:8081) is up,
    by shared words when it isn't.
  * The charset comes from the header, then the page's own <meta>, then
    UTF-8 - not requests' ISO-8859-1 default, which turned every accent
    on an undeclared page into mojibake.

Everything here is hostile-input handling. A web page is text written
by someone else that the model is about to read, so the size is capped
before it reaches the context, the content type is checked before
anything is parsed, and the result is handed over explicitly labelled
as untrusted - the same treatment web_search results already get.

And the address is hostile too. A page can tell her to "read"
http://192.168.1.1/ or her own llama-server, and with Discord and cron
there may be nobody watching when she does. So every hop, redirects
included, has to resolve to a public address unless
web_search.allow_local says otherwise.
"""
import ipaddress
import math
import re
import socket
import threading

from collections import Counter
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import requests
import urllib3

import config
from core import logbook

# Tags whose contents are markup plumbing or page furniture, not prose.
# Only tags with a closing tag belong here - a void tag like <meta> or
# <link> opens and never closes, and counting it left every page that
# had one in its <head> (nearly all of them) with no text at all.
_SKIP = {"script", "style", "noscript", "template", "svg", "canvas",
         "head", "iframe", "form", "button", "select", "nav", "aside",
         "footer", "dialog"}

# Where a page says its content is.
_MAIN = {"main", "article"}

# Tags that should leave a line break behind them, so paragraphs don't
# run into each other and the model can see the structure.
_BREAK = {"p", "br", "div", "section", "article", "header", "footer",
          "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote",
          "pre", "figcaption", "td", "th", "main"}

# Chrome's UA. Plenty of sites serve a stub or a 403 to anything that
# announces itself as a script, and getting an empty page back would
# look like a bug in here rather than a policy on their end.
_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/142.0.0.0 Safari/537.36"
)

# And the rest of what a browser sends when you open a link. A Chrome UA
# with a script's headers behind it is what bot filters look for: the old
# Accept ("text/html,text/*", no */*) got 406s, and no Accept-Language
# reads as a script too. Content types are still checked after (_READABLE).
_HEADERS = {
    "User-Agent": _USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}

_READABLE = ("text/html", "application/xhtml", "text/plain", "text/markdown")

# Bytes downloaded, not characters kept. Modern pages carry hundreds of
# KB of inline script before the first paragraph, so reading only a few
# times the character budget often stopped before the article began.
_MAX_DOWNLOAD = 3_000_000
_MAX_REDIRECTS = 5

# Passages: about a paragraph each, so a kept one reads on its own.
_PASSAGE_CHARS = 700
_MAX_RANKED = 96  # embedded at most; the rest are pre-filtered by words

_WEB_QUERY_PREFIX = ("Instruct: Given a web search query, retrieve relevant "
                     "passages that answer the query\nQuery: ")


class _Extractor(HTMLParser):
    """Collects visible text, the content region's text, and the title."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.main_parts = []
        self.title = ""
        self._depth = 0
        self._main = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self._depth += 1
        elif tag in _MAIN:
            self._main += 1
        elif tag == "title":
            self._in_title = True

        if tag in _BREAK:
            self._add("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP and self._depth:
            self._depth -= 1
        elif tag in _MAIN and self._main:
            self._main -= 1
        elif tag == "title":
            self._in_title = False

        if tag in _BREAK:
            self._add("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._depth:
            self._add(data)

    def _add(self, data):
        self.parts.append(data)

        if self._main:
            self.main_parts.append(data)

    @staticmethod
    def _tidy(parts):
        joined = "".join(parts)
        # Collapse the acres of whitespace that HTML indentation leaves
        # behind, while keeping paragraph breaks.
        joined = re.sub(r"[ \t\r\f\v]+", " ", joined)
        joined = re.sub(r" *\n *", "\n", joined)
        joined = re.sub(r"\n{3,}", "\n\n", joined)

        return joined.strip()

    def text(self):
        """The marked content when there's a real amount of it - a page
        that wraps only its byline in <article> keeps everything."""
        main = self._tidy(self.main_parts)

        return main if len(main) >= 400 else self._tidy(self.parts)


def available():
    return config.PAGE_FETCH_ENABLED


def _tidy_url(url):
    url = str(url or "").strip()

    if not url:
        return None, "no address given"

    if not re.match(r"^https?://", url, re.IGNORECASE):
        if "://" in url:
            return None, "only http and https pages can be read"

        url = "https://" + url

    parsed = urlparse(url)

    if not parsed.netloc or "." not in parsed.netloc:
        return None, f"{url!r} doesn't look like a web address"

    return url, ""


def _local_reason(url):
    """Why this address may not be read, or "" if it's on the internet.

    Resolved here and checked per address, so a public-looking name
    that points at 127.0.0.1 is caught too. A name that changes its
    answer between this lookup and the connection is caught by
    _pinned_connect below.
    """
    if getattr(config, "PAGE_ALLOW_LOCAL", False):
        return ""

    host = urlparse(url).hostname

    if not host:
        return "it has no host name"

    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError):
        return f"couldn't look up {host}"

    for info in infos:
        try:
            ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        except ValueError:
            return f"{host} has an address I can't check"

        if not ip.is_global:
            return (f"{host} is this machine or your local network - only "
                    "public sites can be read (web_search.allow_local)")

    return ""


# The check above looks the name up, and then requests looks it up again
# to connect - a name that answers 8.8.8.8 the first time and 127.0.0.1
# the second (DNS rebinding) got past it. So while one of her fetches is
# connecting, urllib3's connect goes through here instead: one lookup,
# every address checked, and the connection made to exactly the address
# that was checked. TLS still checks the certificate against the name.
# Only her fetches, and only on the thread making one - llama-server,
# the embedding server and everything else connect as they always did.
_pinning = threading.local()

try:
    from urllib3.util import connection as _u3conn

    _plain_connect = _u3conn.create_connection

    def _pinned_connect(address, *args, **kwargs):
        if not getattr(_pinning, "on", False):
            return _plain_connect(address, *args, **kwargs)

        host, port = address[0], address[1]
        infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
        last = None

        for info in infos:
            ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])

            if not ip.is_global:
                raise OSError(f"{host} now points at {ip}, which isn't a public address - refused")

        for info in infos:
            try:
                return _plain_connect((info[4][0], port), *args, **kwargs)
            except OSError as e:
                last = e

        raise last or OSError(f"couldn't connect to {host}")

    _u3conn.create_connection = _pinned_connect
except Exception:   # an urllib3 without this hook: the lookup check above still runs
    _u3conn = None


def _charset(kind, raw):
    match = re.search(r"charset=[\"']?([\w.:-]+)", kind)

    if not match:
        match = re.search(rb"<meta[^>]+charset=[\"']?([\w.:-]+)", raw[:4096], re.IGNORECASE)

    name = match.group(1) if match else "utf-8"
    name = name.decode("ascii", "replace") if isinstance(name, bytes) else name

    try:
        "".encode(name)
    except LookupError:
        return "utf-8"

    return name


def _get(url):
    """Follow redirects by hand, so every hop gets the address check.
    Returns (response, final_url) or (None, why_not)."""
    for _hop in range(_MAX_REDIRECTS + 1):
        problem = _local_reason(url)

        if problem:
            return None, f"refused: {problem}"

        # Through a proxy, the proxy does the lookup and the connection is
        # to the proxy, so there's nothing here to pin.
        _pinning.on = (not getattr(config, "PAGE_ALLOW_LOCAL", False)
                       and not requests.utils.select_proxy(url, requests.utils.get_environ_proxies(url)))

        try:
            response = requests.get(
                url,
                timeout=config.PAGE_TIMEOUT,
                headers=_HEADERS,
                stream=True,
                allow_redirects=False,
            )
        except requests.exceptions.RequestException as e:
            return None, f"couldn't reach it ({e})"
        finally:
            _pinning.on = False

        if not response.is_redirect:
            return response, url

        target = urljoin(url, response.headers.get("Location", ""))
        response.close()
        url, problem = _tidy_url(target)

        if url is None:
            return None, f"it redirected somewhere unreadable ({problem})"

    return None, "too many redirects"


# A page reader of yours for what can't be read here, set by a plugin while it's
# on (plugins/openserp.py, a real browser): fn(url, browser) -> (text, title,
# final address), or raises with why not. browser: the page needs one, rather
# than being a PDF. None: such a page can't be read, as ever.
_reader = None

# A site that turns a script away, but may let a browser in. Not 404 or 410,
# which are gone for everyone, or 401, which wants a login.
_TURNED_AWAY = {403, 405, 406, 409, 418, 429, 503}

# A page that builds itself in the browser: a lot of script, and next to no words.
_THIN_TEXT = 300
_THIN_PAGE = 5_000


def read_through(fn):
    global _reader
    _reader = fn


def _elsewhere(url, why, browser=True):
    """(text, title) from the plugin's reader, or (None, why). Only for an
    address that's already allowed here, and checked again right before it's
    handed over and on where it ended up: the reader sits on your network, so
    it must never be a way round web_search.allow_local."""
    reader = _reader

    if reader is None:
        return None, why

    problem = _local_reason(url)

    if problem:
        return None, f"refused: {problem}"

    try:
        text, title, final = reader(url, browser)
    except Exception as e:
        logbook.info("webpage", "%s: %s, and the page reader couldn't either: %s", url[:200], why, e)
        return None, f"{why}; the page reader couldn't read it either ({e})"

    problem = _local_reason(final) if final and final != url else ""

    if problem:
        return None, f"refused: it led to {final[:200]}, and {problem}"

    if not str(text or "").strip():
        return None, why

    logbook.info("webpage", "%s: %s, read through the page reader", url[:200], why)

    return str(text).strip(), str(title or "").strip()


def fetch(url, limit=None, looking_for=None):
    """Pull a page and return (text, detail) or (None, why_not).

    looking_for is what she wants from it - the user's question, or her
    search. Given that and a page over the limit, the passages that
    match are kept rather than the first `limit` characters.
    """
    limit = limit or config.PAGE_MAX_CHARS
    url, problem = _tidy_url(url)

    if url is None:
        return None, problem

    response, url = _get(url)

    if response is None:
        return None, url

    text, title, raw, problem, browser = "", "", b"", "", True

    try:
        kind = (response.headers.get("Content-Type") or "").lower()

        if response.status_code != 200:
            problem = f"the site answered {response.status_code}"

            if response.status_code not in _TURNED_AWAY:
                return None, problem
        elif kind and not any(k in kind for k in _READABLE):
            problem = f"that's a {kind.split(';')[0]}, not a readable page"

            if "pdf" not in kind:
                return None, problem

            browser = False
        else:
            # Read with a ceiling rather than trusting Content-Length - it
            # can be absent, wrong, or enormous.
            raw = response.raw.read(_MAX_DOWNLOAD, decode_content=True) or b""
    except (requests.exceptions.RequestException, urllib3.exceptions.HTTPError, OSError) as e:
        # Reading .raw goes straight to urllib3, whose timeouts and broken
        # connections requests doesn't wrap: without these they escaped.
        return None, f"the download failed ({e})"
    finally:
        response.close()

    if not problem:
        if not raw:
            return None, "the page was empty"

        text, title = _plain(kind, raw)

        if not text:
            problem = "there was no readable text on it (it may need JavaScript)"
        elif _reader is not None and len(text) < _THIN_TEXT and len(raw) > _THIN_PAGE and b"<script" in raw.lower():
            problem = "it had almost no text (it may need JavaScript)"

    if problem:
        better, other = _elsewhere(url, problem, browser)

        if better and len(better) > len(text):
            text, title = better, other or title
        elif not text:
            return None, other if better is None else problem

    detail = title or urlparse(url).netloc

    if len(text) > limit:
        text, how = focus(text, looking_for, limit)
        detail += f" ({how})"

    return text, detail


def _plain(kind, raw):
    """(text, title) of what was downloaded."""
    body = raw.decode(_charset(kind, raw), errors="replace")

    if "html" in kind or body.lstrip()[:200].lower().startswith(("<!doctype", "<html")):
        parser = _Extractor()

        try:
            parser.feed(body)
        except Exception:
            # Malformed markup. Whatever was parsed before it broke is
            # still worth having.
            pass

        return parser.text(), unescape(parser.title).strip()

    return body.strip(), ""


# ---------------------------------------------------------------------------
# Keeping the part that matters
# ---------------------------------------------------------------------------
_WORD = re.compile(r"[a-z0-9]+")
_STOP = set("a an and are as at be but by for from has have how i in is it its of "
            "on or that the this to was what when where which who why will with "
            "you your does do did can".split())


def passages(text, size=_PASSAGE_CHARS):
    """Paragraphs, merged up to about `size` characters and split down
    to it, so every passage is a readable unit of similar length."""
    out, buf = [], ""

    for para in re.split(r"\n\s*\n|\n", text):
        para = para.strip()

        if not para:
            continue

        while len(para) > size * 1.5:
            cut = para.rfind(". ", 0, size)
            cut = cut + 1 if cut > size // 3 else size
            out.append((buf + " " + para[:cut]).strip() if buf else para[:cut].strip())
            buf, para = "", para[cut:].strip()

        if len(buf) + len(para) + 1 <= size:
            buf = f"{buf}\n{para}" if buf else para
        else:
            if buf:
                out.append(buf)

            buf = para

    if buf:
        out.append(buf)

    return out


def _words(text):
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1]


def _bm25(query, chunks):
    """Plain BM25 over the passages themselves: no index, no package."""
    q = set(_words(query))
    docs = [Counter(_words(c)) for c in chunks]
    avg = sum(sum(d.values()) for d in docs) / max(len(docs), 1) or 1
    df = Counter(w for d in docs for w in q if w in d)
    n = len(docs)
    scores = []

    for d in docs:
        length = sum(d.values())
        s = 0.0

        for w in q:
            if w in d:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * d[w] * 2.2 / (d[w] + 1.2 * (0.25 + 0.75 * length / avg))

        scores.append(s)

    return scores


def _by_meaning(query, chunks):
    """Cosine scores from the embedding server, or None. Passages are
    embedded fresh, not through embedmem's cache - web text has no
    business in agent/embeddings.db."""
    try:
        from mind import embedmem

        if not embedmem.available():
            return None

        prefix = config.EMBED_QUERY_PREFIX
        prefix = _WEB_QUERY_PREFIX if prefix.startswith("Instruct:") else prefix
        q = embedmem.embed_fresh([prefix + query])[0]
        vectors = embedmem.embed_fresh(chunks)

        return [embedmem.cosine(q, v) for v in vectors]
    except Exception:
        return None


def rank(query, chunks):
    """(scores, how) - one score per chunk, higher is better."""
    words = _bm25(query, chunks)

    if len(chunks) > _MAX_RANKED:
        # Too many to embed in one go: keep the best by words, plus the
        # opening, and let meaning order those.
        keep = sorted(range(len(chunks)), key=lambda i: words[i], reverse=True)[:_MAX_RANKED - 4]
        keep = sorted(set(keep) | set(range(min(4, len(chunks)))))
    else:
        keep = list(range(len(chunks)))

    meaning = _by_meaning(query, [chunks[i] for i in keep])

    if meaning is None:
        return words, "by keywords"

    scores = [-1.0] * len(chunks)

    for i, s in zip(keep, meaning):
        scores[i] = s

    return scores, "by meaning"


def focus(text, query, limit):
    """(text, how) - at most `limit` characters of `text`.

    Without a query it's the opening, as before. With one, the opening
    passage (what the page is) plus the best-matching passages, back in
    page order, with [...] where something was left out.
    """
    query = str(query or "").strip()

    if not query:
        return text[:limit].rsplit(" ", 1)[0] + "...", "first part only"

    # Smaller passages on a small budget, so the opening plus a few
    # matches still fit rather than the opening alone.
    chunks = passages(text, size=max(250, min(_PASSAGE_CHARS, limit // 4)))

    if len(chunks) <= 1:
        return text[:limit].rsplit(" ", 1)[0] + "...", "first part only"

    scores, how = rank(query, chunks)
    chosen, used = {0}, len(chunks[0])

    for i in sorted(range(1, len(chunks)), key=lambda i: scores[i], reverse=True):
        if scores[i] <= 0 and how == "by keywords":
            break  # shares no word with the question - not worth the space

        if used + len(chunks[i]) + 7 > limit:
            continue

        chosen.add(i)
        used += len(chunks[i]) + 7

    out, last = [], -1

    for i in sorted(chosen):
        if last >= 0 and i != last + 1:
            out.append("[...]")

        out.append(chunks[i])
        last = i

    if last != len(chunks) - 1:
        out.append("[...]")

    return "\n\n".join(out)[:limit], f"the parts about {query[:60]!r}, picked {how}"
