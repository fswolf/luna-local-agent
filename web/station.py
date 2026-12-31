"""Relay stations: talk to Luna from another room on an old phone or tablet.

A station is a web page Luna serves to your home network. Open it on a
phone or tablet, tap the button and talk: the recording comes here, she
answers like any spoken turn (the same memory, mood, people and tools),
and her voice plays on the tablet. Nothing to install on it.

    station.enabled   on/off (the settings page; off by default)
    station.port      HTTPS for the stations; port + 1 is the setup page

Browsers only let a page use the microphone over HTTPS, so Luna makes her
own: a small private certificate authority, made once, and a certificate
for this PC's address signed by it (needs the stations extra:
installer --extras stations). Each tablet trusts that authority once,
from the setup page, and is then paired with a one-time code from the
settings page's QR code. Nothing here needs a domain, an account or the
internet.

What keeps it safe:
  - off until you switch it on, and then only answering home-network
    addresses (private, link-local, loopback), never the internet
  - a device needs a pairing code that you made on this PC (single use,
    15 minutes), and keeps a token after that (stored hashed; removable)
  - her permission questions (writing a file, running a command) are
    asked on the station that asked, never answered for you

Cameras: a device with a camera can send pictures. Whether it does is the
device's own setting (the phone app's, per mode; a Stack-chan with
ENABLE_CAMERA): a picture that arrives is used, and a device that answers a
request with nothing has its camera off.
  - presence ("who's here"): one picture when someone starts talking to
    it (POST /look). The face check matches it against the face prints
    (senses/facecheck.py match_jpeg) and the picture is dropped; the match
    counts for who's talking on that device's next turn (people.decide).
    It never reaches the model.
  - on request: look_at_camera on a turn from that device, or naming it,
    sends {"t": "camera", "id": ...} down the device's portrait stream; the
    device answers with POST /look?for=<id>, and that picture goes to the
    model like the desk camera's. An empty POST /look?for=<id> means its
    camera is off: the request ends at once, and the device isn't offered
    to look_at_camera again until it sends a picture.

Chat sync: a paired device can read the owner's conversation as the PC
shows it (core/chatlog.py): GET /chat for messages, GET /chat/events for
new ones as they're written. Whether it does is the app's setting (phone
mode shows the conversation; station mode needn't).

Her portrait is here too, at /portrait/, for paired devices only: the same
page the PC shows (web/portrait_serve.py), read-only (no pose studio
saves, cards or touches from here), fed by a cut-down stream with only
what the portrait acts on - never what you said or her thinking.
"""
import datetime
import hashlib
import io
import ipaddress
import json
import os
import queue
import secrets
import socket
import ssl
import sys
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

import config
from core import logbook, safe

FOLDER = os.path.expanduser("~/.config/ai-voice/station")
DEVICES_FILE = os.path.join(FOLDER, "devices.json")
COOKIE = "luna_station"
COOKIE_LIFE = 10 * 365 * 24 * 3600   # a paired device stays paired: renewed on every visit, until you unpair it
KEEP_KEY = "luna_station"          # the page's own copy of the token (localStorage), for a browser that drops cookies
PAIR_MINUTES = 15
MAX_AUDIO = 6 * 1024 * 1024        # about 3 minutes of 16 kHz mono
MAX_TYPED = 2000                   # characters typed in the station's box
MAX_BODY = 11 * 1024 * 1024        # the biggest request: a 10 MB picture and its words
API_VERSION = 5                    # GET /info: 2 attachments (core/attachments.py), 3 cameras (POST /look), 4 chat sync,
                                   # 5 no switches on the PC: the device decides (an empty POST /look?for= declines)
TURN_KEEP = 300                    # finished turns are forgotten after this
MAX_PICTURE = 4 * 1024 * 1024      # one camera picture (JPEG)
SEEN_FOR = 120                     # seconds a presence picture counts for that device's turns
LOOK_WAIT = 4.0                    # seconds a turn waits for a presence match still running
PICTURE_WAIT = 12.0                # seconds look_at_camera waits for a device's picture

# The portrait (/portrait/): her model and its scripts are all files of our
# own, but three.js and the Live2D core need eval, blob: and wasm. Nothing
# from elsewhere.
_PORTRAIT_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' blob:; "
                 "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' data: blob:; "
                 "connect-src 'self' data: blob:; worker-src 'self' blob:; font-src 'self' data:; "
                 "frame-ancestors 'none'")

_state = {"servers": [], "error": "", "ip": "", "codes": {}}
_turns = {}                        # id -> Turn
_streams = {}                      # device key -> {queue}: its open portrait streams
_seen = {}                         # device key -> {"at", "name", "what", "ok", "done": Event}
_wanted = {}                       # picture request id -> {"device", "done": Event, "data"}
_no_camera = set()                 # devices that declined a picture request: not offered until one sends a picture
_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Where she is on the network, and the certificates
# ---------------------------------------------------------------------------
def lan_ip():
    """This PC's address on the home network: the one its default route
    uses (a VPN or Docker network on 10.x or 172.x isn't it). Connecting a
    UDP socket sends nothing; it only asks the system which way it'd go."""
    for target in ("1.1.1.1", "192.168.255.255", "10.254.254.254"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((target, 1))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            pass
        finally:
            s.close()
    return "127.0.0.1"


def available():
    try:
        import cryptography  # noqa: F401

        return True
    except ImportError:
        return False


def _paths():
    return {k: os.path.join(FOLDER, f) for k, f in
            (("ca_key", "ca.key"), ("ca", "luna-ca.crt"), ("key", "server.key"), ("cert", "server.crt"))}


def _write_private(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def certificates(ip=None):
    """Make the authority once, and a server certificate for this address
    (again whenever the address changes or it nears its end). Returns the
    paths."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    ip = ip or lan_ip()
    p = _paths()
    os.makedirs(FOLDER, mode=0o700, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc)
    pem = serialization.Encoding.PEM
    raw = dict(encoding=pem, format=serialization.PrivateFormat.PKCS8,
               encryption_algorithm=serialization.NoEncryption())

    if not (os.path.isfile(p["ca"]) and os.path.isfile(p["ca_key"])):
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Luna on {socket.gethostname()}"[:64]),
                          x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Luna (your own, made on this PC)")])
        ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
              .serial_number(x509.random_serial_number())
              .not_valid_before(now - datetime.timedelta(days=1))
              .not_valid_after(now + datetime.timedelta(days=3650))
              .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
              .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                           content_commitment=False, key_encipherment=False,
                                           data_encipherment=False, key_agreement=False,
                                           encipher_only=False, decipher_only=False), critical=True)
              .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
              # it can only ever vouch for home-network addresses and .local
              # names: even with its key, nobody could pass off a real site
              .add_extension(x509.NameConstraints(permitted_subtrees=[
                  *(x509.IPAddress(ipaddress.ip_network(n)) for n in
                    ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16")),
                  x509.DNSName("local"), x509.DNSName("localhost")], excluded_subtrees=None), critical=True)
              .sign(key, hashes.SHA256()))
        _write_private(p["ca_key"], key.private_bytes(**raw))
        with open(p["ca"], "wb") as f:
            f.write(ca.public_bytes(pem))
        if os.path.isfile(p["cert"]):
            os.remove(p["cert"])                  # signed by an authority that's gone
        logbook.info("station", "made a certificate authority for the stations")

    with open(p["ca"], "rb") as f:
        ca = x509.load_pem_x509_certificate(f.read())
    with open(p["ca_key"], "rb") as f:
        ca_key = serialization.load_pem_private_key(f.read(), None)

    if os.path.isfile(p["cert"]):
        with open(p["cert"], "rb") as f:
            cert = x509.load_pem_x509_certificate(f.read())
        try:
            ips = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value \
                .get_values_for_type(x509.IPAddress)
        except x509.ExtensionNotFound:
            ips = []
        ends = getattr(cert, "not_valid_after_utc", None) or cert.not_valid_after.replace(tzinfo=datetime.timezone.utc)
        if ipaddress.ip_address(ip) in ips and ends - now > datetime.timedelta(days=30):
            return p

    host = socket.gethostname().split(".")[0] or "luna"
    names = [x509.IPAddress(ipaddress.ip_address(ip)), x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
             x509.DNSName(f"{host}.local"), x509.DNSName("localhost")]
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, ip)]))
            .issuer_name(ca.subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=397))     # phones refuse longer ones
            .add_extension(x509.SubjectAlternativeName(names), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    _write_private(p["key"], key.private_bytes(**raw))
    with open(p["cert"], "wb") as f:
        f.write(cert.public_bytes(pem) + ca.public_bytes(pem))      # with its authority, for the chain
    logbook.info("station", "certificate for %s", ip)
    return p


# ---------------------------------------------------------------------------
# Devices: pairing codes and tokens
# ---------------------------------------------------------------------------
def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def devices():
    try:
        with open(DEVICES_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_devices(data):
    os.makedirs(FOLDER, mode=0o700, exist_ok=True)
    _write_private(DEVICES_FILE, json.dumps(data, indent=2).encode())


def _clean_name(name):
    name = " ".join(str(name or "").split())[:30]
    return "".join(c for c in name if c.isalnum() or c in " -_'") or "station"


def new_pairing(name):
    """A one-time code for pairing one device, and the setup page's address."""
    code = secrets.token_urlsafe(9)
    with _lock:
        now = time.time()
        _state["codes"] = {c: v for c, v in _state["codes"].items() if v["until"] > now}
        _state["codes"][code] = {"name": _clean_name(name), "until": now + PAIR_MINUTES * 60}
    return code, setup_url(code)


def _use_code(code):
    with _lock:
        entry = _state["codes"].pop(str(code or ""), None)
    if not entry or entry["until"] < time.time():
        return None
    token = secrets.token_urlsafe(32)
    data = devices()
    data[_hash(token)] = {"name": entry["name"], "paired": datetime.date.today().isoformat()}
    _save_devices(data)
    logbook.info("station", "paired a station: %s", entry["name"])
    return token, entry["name"]


def forget(key):
    """Unpair a device (its devices.json key)."""
    data = devices()
    if data.pop(key, None) is None:
        return False
    _save_devices(data)
    return True


def _token(cookie_header):
    """The station token in a Cookie header, or ''."""
    for part in str(cookie_header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE and v:
            return v
    return ""


def _by_token(token):
    """The paired device with this token (with its key), or None."""
    if not token:
        return None
    key = _hash(token)
    found = devices().get(key)
    return dict(found, key=key) if found else None


def _device(cookie_header):
    """The paired device sending this cookie (with its key), or None."""
    return _by_token(_token(cookie_header))


def _cookie(token):
    # Lax, not Strict: pairing arrives from the http setup page, a different
    # site, and Strict would hide the cookie on the way in. Posts are guarded
    # by the Origin check instead.
    return ("Set-Cookie", f"{COOKIE}={token}; Max-Age={COOKIE_LIFE}; Path=/; Secure; HttpOnly; SameSite=Lax")


# ---------------------------------------------------------------------------
# A turn from a station
# ---------------------------------------------------------------------------
class Turn:
    def __init__(self, room, device=""):
        self.id = secrets.token_urlsafe(8)
        self.room = room
        self.device = device               # whose turn: only that device sees or answers it
        self.state = "hearing"
        self.heard = None
        self.reply = []
        self.clips = []
        self.ask = None
        self.error = ""
        self.typed = False                 # typed in the station's box, not spoken
        self.stopped = False               # the station's Stop button
        self.stopper = None                # the turn's Stop (core/interrupts), once it runs
        self.done_at = 0.0
        self.seen = time.time()            # the device last asked after it (a reading stops when it goes)
        self.playing = -1                  # the clip the device says it's starting (/playing)
        # Something to run once her answer is spoken, before the turn ends:
        # a book read aloud (plugins/reader.py) adds its own clips here.
        self.after = None
        self.reading = False               # ...and is doing that now
        self.captions = None               # [(clip, text)]: the words of the clip playing, shown instead
        self._answer = None
        self._asked = threading.Event()
        self._sentences = []
        self._more = threading.Condition()
        self._closed = False

    # her sentences as they're written, to be spoken on the tablet
    def sentence(self, text):
        text = str(text or "").strip()
        if not text or self.stopped:
            return
        with self._more:
            self.reply.append(text)
            self._sentences.append(text)
            self._more.notify()

    def close(self):
        with self._more:
            self._closed = True
            self._more.notify()

    def stop(self):
        """The station's Stop: she stops writing and talking, and nothing
        not yet turned into speech is spoken."""
        self.stopped = True
        if self.stopper is not None:
            self.stopper.stop(speaking=True, generating=True)
        with self._more:
            self._sentences.clear()
            self._more.notify()

    def speaker(self):
        """Turn each sentence into a WAV for the tablet, in order."""
        from voice import speech
        from voice.tts import _speakable

        while True:
            with self._more:
                while not self._sentences and not self._closed:
                    self._more.wait()
                if not self._sentences:
                    break
                text = self._sentences.pop(0)
            # as at the desk: the screen keeps the emoji, the voice doesn't read them out
            text = _speakable(text)
            if not text:
                continue
            try:
                self.state = "speaking"
                samples, rate = speech._synthesize(text)
                self.clips.append(_wav(samples, rate))
            except Exception as e:
                self.error = f"no voice: {e}"
                logbook.warn("station", "speech for a station failed: %s", e)

    # her permission questions, asked on the tablet
    def approver(self, kind, title, lines, warn=False):
        self._answer = None
        self._asked.clear()
        self.ask = {"kind": str(kind), "title": str(title)[:300],
                    "body": "\n".join(str(x) for x in (lines or []))[:4000], "warn": bool(warn)}
        answered = self._asked.wait(safe.seconds(getattr(config, "FILES_APPROVAL_TIMEOUT", 300), 300, lo=5))
        self.ask = None
        return bool(answered and self._answer)

    def answer(self, allow):
        self._answer = bool(allow)
        self._asked.set()

    def caption(self):
        """While a book is read: the paragraph of the clip playing (or the
        latest made, when the device doesn't say which)."""
        captions = self.captions or []
        if not captions:
            return None
        at = self.playing if self.playing >= captions[0][0] else captions[-1][0]
        text = next((t for i, t in reversed(captions) if i <= at and t), None)
        return " ".join(self.reply[:-1] + [text]) if text and self.reply else text

    def view(self):
        return {"state": self.state, "heard": self.heard, "reply": self.caption() or " ".join(self.reply),
                "clips": len(self.clips), "ask": self.ask, "error": self.error,
                "typed": self.typed, "stopped": self.stopped}


def _wav(samples, rate):
    import numpy as np

    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(rate))
        w.writeframes(pcm)
    return out.getvalue()


def _model():
    return getattr(sys.modules.get("__main__"), "MODEL", None)


def _respond(turn, text, speaker, recording=None, attachment=None):
    """Her answer to what was said (or typed) at a station, spoken back there."""
    from core import assistant, interrupts
    import ui

    turn.state = "thinking"
    logbook.info("turn", "station %s%s%s: %s%s", turn.room, " (typed)" if turn.typed else "",
                 f" ({speaker})" if speaker else "", text[:200],
                 f" {attachment.marker()}" if attachment else "")
    from core import chatlog

    who = f"{speaker}, " if speaker else ""
    prefix = f"[{who}{turn.room}] "
    # the turn's lines in the chat log carry its room and id (chat sync: one bubble on the device that sent it)
    with chatlog.tagged(turn.room, turn.id, prefix):
        ui.add_message("user", prefix + text + (f" {attachment.marker()}" if attachment else ""))
        _answer(turn, text, speaker, recording, attachment)


def _answer(turn, text, speaker, recording, attachment):
    from core import assistant, interrupts

    # The turn's own Stop, held here so the station's Stop button can reach it
    # (respond() runs as it: interrupts.ensure).
    with interrupts.using(kind="station") as stop:
        turn.stopper = stop
        if turn.stopped:
            stop.stop(speaking=True, generating=True)
        assistant.respond(text, _model(), source="station", speaker=speaker,
                          sink=turn.sentence, approver=turn.approver, recording=recording,
                          attachment=attachment, station=turn.device)


def _form(content_type, body):
    """(text, [(name, type, bytes)]) from a multipart/form-data body: the
    "text" field and every "file" part. (None, None) when it can't be read."""
    from email.parser import BytesParser
    from email import policy

    try:
        msg = BytesParser(policy=policy.HTTP).parsebytes(
            b"Content-Type: " + str(content_type).encode("latin-1") + b"\r\n\r\n" + body)
        if not msg.is_multipart():
            return None, None
        text, files = "", []
        for part in msg.iter_parts():
            field = part.get_param("name", header="content-disposition")
            if field == "text":
                text = (part.get_payload(decode=True) or b"").decode("utf-8", errors="replace")
            elif field == "file":
                data = part.get_payload(decode=True) or b""
                if data or part.get_filename():      # a browser form with no file picked sends an empty one
                    files.append((part.get_filename() or "file", part.get_content_type(), data))
        return text, files
    except Exception:
        return None, None


def _run(turn, audio=None, text=None, attachment=None):
    """One station turn: a recording (transcribed, voice checked) or typed
    text, which may bring one file (core/attachments.py)."""
    from core import assistant
    from senses import people
    from voice import hearing, speech

    path = None
    voice = threading.Thread(target=turn.speaker, daemon=True, name="station-voice")
    voice.start()
    try:
        if text is not None:
            # Typed on a paired device: no voice to check, so it counts as the
            # owner's, the same as typing at the desk.
            turn.typed = True
            turn.heard = text
            _respond(turn, text, people.decide(None, voice_checked=False, at_desk=False, seen=seen(turn.device)),
                     attachment=attachment)
            return
        fd, path = tempfile.mkstemp(suffix=".wav", prefix="luna-station-")
        with os.fdopen(fd, "wb") as f:
            f.write(audio)
        heard = {}
        assistant._whose_voice(path, heard)
        if heard.get("enroll"):
            turn.error = "a voice enrolment is running on the PC - read its lines there"
            return
        said = speech.transcribe(path)
        turn.heard = said
        if not said or turn.stopped:
            return
        # another room: the desk camera can't tell, the device's own camera can
        speaker = people.decide(heard.get("name"), voice_checked=heard.get("score") is not None,
                                voice_score=heard.get("score"), at_desk=False, seen=seen(turn.device))
        _respond(turn, said, speaker, hearing.clip(path))
    except Exception as e:
        turn.error = str(e)[:300]
        logbook.exception("station", "station turn failed")
    finally:
        turn.close()
        voice.join(timeout=180)
        if turn.after is not None:          # it sees turn.stopped and turn.error itself
            try:
                turn.after(turn)
            except Exception:
                logbook.exception("station", "after a station turn")
        turn.state = "done"
        turn.done_at = time.time()
        if path:
            try:
                os.remove(path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Cameras on stations
# ---------------------------------------------------------------------------
def _presence(key, data):
    """A presence picture from a device: matched on a thread of its own; a
    turn starting meanwhile waits for it (seen())."""
    from senses import facecheck

    entry = {"at": time.time(), "name": None, "what": "", "ok": False, "done": threading.Event()}
    with _lock:
        _seen[key] = entry

    def run():
        try:
            got = facecheck.match_jpeg(data)
            entry.update(name=got.get("name"), what=got.get("what") or got.get("error")
                         or ("the face models are still loading" if got.get("loading") else ""),
                         ok=not got.get("error") and not got.get("loading"))
            logbook.info("station", "%s: camera saw %s", (devices().get(key) or {}).get("name", "?"), entry["what"])
        finally:
            entry["done"].set()

    threading.Thread(target=run, daemon=True, name="station-look").start()


def seen(key, wait=LOOK_WAIT):
    """What this device's camera matched in the last SEEN_FOR seconds, for
    people.decide: a name, people.STRANGER or None (nobody it knows, or the
    owner); people._NO_LOOK when there's no usable picture."""
    from senses import people

    with _lock:
        entry = _seen.get(key)
    if not entry or time.time() - entry["at"] > SEEN_FOR:
        return people._NO_LOOK
    if not entry["done"].wait(wait) or not entry.get("ok"):
        return people._NO_LOOK
    return entry["name"]


def connected(key):
    with _lock:
        return bool(_streams.get(key))


def cameras():
    """[(key, name)] for devices look_at_camera can ask: connected, and not
    having said their camera is off."""
    with _lock:
        off = set(_no_camera)
    return [(k, v.get("name", "")) for k, v in devices().items() if k not in off and connected(k)]


def find_device(name):
    """A paired device by its name (the room it's in), any case: its key, or None."""
    want = " ".join(str(name or "").lower().split())
    for k, v in devices().items():
        if " ".join(str(v.get("name", "")).lower().split()) == want:
            return k
    return None


def picture(key, wait=PICTURE_WAIT):
    """One picture from a device's camera, asked for over its portrait stream:
    (JPEG bytes, "") or (None, why not)."""
    from web import livefeed

    with _lock:
        queues = list(_streams.get(key, ()))
    if not queues:
        return None, "that device isn't connected right now (its portrait or the app isn't open)"
    rid = secrets.token_urlsafe(9)
    entry = {"device": key, "done": threading.Event(), "data": None}
    with _lock:
        _wanted[rid] = entry
    line = livefeed._line({"t": "camera", "id": rid})
    try:
        for q in queues:
            try:
                q.put_nowait(line)
            except queue.Full:
                pass
        if not entry["done"].wait(wait):
            return None, f"no picture came back within {wait:g} seconds"
        if not entry["data"]:
            return None, "that device's camera is off (its own settings)"
        return entry["data"], ""
    finally:
        with _lock:
            _wanted.pop(rid, None)


def _tidy():
    now = time.time()
    with _lock:
        for k in [k for k, t in _turns.items() if t.done_at and now - t.done_at > TURN_KEEP]:
            del _turns[k]


def _lips(wav):
    """Her portrait's mouth for one station clip (the WAV bytes), or stopped
    (None). The PC's own playback does this in voice/tts.py; a station's
    clips play on the device, so the device says when. Only with a portrait
    open; never in the way of the request."""
    def go():
        try:
            from voice import tts
            from web import livefeed

            if not livefeed.watching():
                return                      # no portrait open anywhere: nothing to decode for
            if wav is None:
                return tts._lip_stop()
            import numpy as np

            with wave.open(io.BytesIO(wav)) as w:
                rate, width, frames = w.getframerate(), w.getsampwidth(), w.readframes(w.getnframes())
                channels = w.getnchannels()
            if width != 2:
                return
            samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
            if channels > 1:
                samples = samples.reshape(-1, channels).mean(axis=1)
            tts._lip_sync(samples, rate)
        except Exception as e:
            logbook.debug("station", "no lip sync for a clip: %s", e)

    threading.Thread(target=go, daemon=True, name="station-lips").start()


# ---------------------------------------------------------------------------
# The two servers
# ---------------------------------------------------------------------------
class _Server(ThreadingHTTPServer):
    """Errors (a browser hanging up, plain http on the https port) go to the
    log, never over the terminal. Those are ordinary and get one quiet
    line; any other error is a bug in a handler, logged with its traceback
    so it can't pass for a dropped connection."""
    daemon_threads = True
    closed = False          # stop(): a connection still open (HTTP/1.1 keeps them) is served nothing more

    def handle_error(self, request, client_address):
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionError, TimeoutError, ssl.SSLError)):
            logbook.info("station", "connection from %s dropped: %s", client_address[0], error)
        else:
            logbook.exception("station", "a request from %s failed: %s", client_address[0], error)


class _TLSServer(_Server):
    """HTTPS, with the handshake done in each connection's own thread: done
    on accept, one device that connects and says nothing would stall every
    other one."""

    def __init__(self, address, handler, context):
        self.context = context
        super().__init__(address, handler)

    def finish_request(self, request, client_address):
        request.settimeout(15)
        tls = self.context.wrap_socket(request, server_side=True)
        try:
            super().finish_request(tls, client_address)
        finally:
            try:
                tls.close()
            except OSError:
                pass


def _home_network(address):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback or ip.is_link_local


class _Base(BaseHTTPRequestHandler):
    server_version = "Luna"
    sys_version = ""
    timeout = 30                   # a connection that goes quiet is dropped
    # HTTP/1.1 keeps a connection open for the next request. With the default 1.0 every file was a
    # new TLS handshake, and a phone's WebView, which doesn't know Luna's authority, refuses each
    # one before its app vouches for it: about 70 files for the portrait, 145 refusals in the log
    # and a slow load (2026-12-30). Every reply says its length (_send); the two streams have none
    # and hang up when they end.
    protocol_version = "HTTP/1.1"
    # Kept open, a small reply's body (written after its headers) waited ~40 ms for the phone's
    # delayed ACK of them (Nagle): 50-60 ms a gesture file. Off: 100 small files 4.12 s -> 0.02 s.
    disable_nagle_algorithm = True

    def log_message(self, *args):
        pass

    def _send(self, code, body, kind="text/html; charset=utf-8", headers=(), cache=False, csp=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        if code != 204:                        # a 204 has no body and must not say a length
            self.send_header("Content-Length", str(len(body)))
        # her model is megabytes: kept an hour, not fetched on every open
        self.send_header("Cache-Control", "private, max-age=3600" if cache else "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", csp or (
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "img-src 'self' data:; media-src 'self' blob:; frame-ancestors 'none'"))
        for k, v in headers:
            self.send_header(k, v)
        if self.close_connection:
            self.send_header("Connection", "close")     # HTTP/1.1: say it's hanging up after this one
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj), "application/json")

    def _allowed(self):
        if getattr(self.server, "closed", False):
            self.close_connection = True       # switched off while this connection was open
            self._send(503, "switched off")
            return False
        if _home_network(self.client_address[0]):
            return True
        self.close_connection = True       # its body (a POST's) is unread: nothing more on this one
        self._send(403, "home network only")
        return False


class _Setup(_Base):
    """Plain HTTP, before the tablet trusts anything: how to, and the
    authority's certificate (public by nature: it proves nothing alone)."""

    def do_GET(self):
        if not self._allowed():
            return
        url = urlsplit(self.path)
        if url.path == "/luna-ca.crt":
            with open(_paths()["ca"], "rb") as f:
                return self._send(200, f.read(), "application/x-x509-ca-cert",
                                  [("Content-Disposition", 'attachment; filename="luna-ca.crt"')])
        if url.path == "/":
            code = (parse_qs(url.query).get("code") or [""])[0]
            return self._send(200, _setup_page(code))
        if url.path.startswith("/sat/") and url.path.endswith(".wav"):
            # an ESPHome satellite fetching her reply (web/satellites.py): plain http, as
            # those devices play from a link; the id is random and lasts minutes
            from web import satellites

            wav = satellites.clip(url.path[5:-4])
            return self._send(200, wav, "audio/wav") if wav else self._send(404, "gone")
        self._send(404, "not found")


class _Station(_Base):
    def _who(self):
        return _device(self.headers.get("Cookie"))

    @staticmethod
    def _turn(tid, device):
        turn = _turns.get(tid)
        return turn if turn and turn.device == device["key"] else None

    def _portrait_stream(self):
        """Her portrait's events, as the PC's /events sends them but cut down
        to what the portrait acts on (portrait_serve.portrait_only). Ends when
        the device goes, or is unpaired on the PC."""
        from web import livefeed
        from web.portrait_serve import PortraitCut

        token = _token(self.headers.get("Cookie"))
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")      # no length: it ends when the connection does
        self.end_headers()
        q = livefeed.subscribe(PortraitCut())
        key = (_by_token(token) or {}).get("key")
        with _lock:
            _streams.setdefault(key, set()).add(q)        # where a picture request for it goes
        try:
            quiet = 0
            while True:
                try:
                    self.wfile.write(q.get(timeout=1))
                    self.wfile.flush()
                    quiet = 0
                    continue
                except queue.Empty:
                    quiet += 1
                if self._gone():
                    break
                if quiet >= 10:
                    quiet = 0
                    if not _by_token(token) or not running():
                        break
                    self.wfile.write(b": ping\n\n")   # a gone device shows up here, as a failed write
                    self.wfile.flush()
        except OSError:
            pass
        finally:
            livefeed.unsubscribe(q)
            with _lock:
                _streams.get(key, set()).discard(q)
                if not _streams.get(key):
                    _streams.pop(key, None)

    def _chat_stream(self, key):
        """New messages, reply pieces, removals and /clear, as they happen
        (core/chatlog.py). Ends when the device goes, or its Chat switch or
        pairing is taken away."""
        from core import chatlog
        from web import livefeed

        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")      # no length: it ends when the connection does
        self.end_headers()
        q = chatlog.subscribe()
        try:
            quiet = 0
            while True:
                try:
                    self.wfile.write(livefeed._line(q.get(timeout=1)))
                    self.wfile.flush()
                    quiet = 0
                    continue
                except queue.Empty:
                    quiet += 1
                if self._gone():
                    break
                if quiet >= 10:
                    quiet = 0
                    if key not in devices() or not running():      # unpaired, or stopped
                        break
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
        except OSError:
            pass
        finally:
            chatlog.unsubscribe(q)

    def _gone(self):
        """The device closed its end (the app left her portrait): known
        within a second, so a portrait nobody watches stops costing
        anything. Over TLS a closed connection reads as b"" (its
        close_notify) or an error; a device just listening sends nothing."""
        import select

        try:
            fd = self.connection.fileno()
            if hasattr(select, "poll"):
                p = select.poll()
                p.register(fd, select.POLLIN)
                ready = bool(p.poll(0))
            else:
                ready = bool(select.select([fd], [], [], 0)[0])
        except (OSError, ValueError):
            return True
        if not ready:
            return False
        before = self.connection.gettimeout()
        try:
            self.connection.settimeout(0)
            return self.connection.recv(1) == b""
        except ssl.SSLWantReadError:
            return False                    # part of a TLS record: not a goodbye yet
        except (OSError, ValueError):
            return True
        finally:
            try:
                self.connection.settimeout(before)
            except OSError:
                pass

    def do_GET(self):
        if not self._allowed():
            return
        url = urlsplit(self.path)
        device = self._who()
        if url.path == "/pair":
            got = _use_code((parse_qs(url.query).get("code") or [""])[0])
            if not got:
                if device:
                    # an old pairing link opened again (from history, the QR
                    # scanner) on a device that's already paired: just go in
                    return self._send(303, "", headers=[("Location", "/"), _cookie(_token(self.headers.get("Cookie")))])
                return self._send(403, _message_page(
                    "That pairing code is used up or too old.",
                    "Make a new one on the PC: settings page, Relay stations.", _RESUME))
            token, name = got
            return self._send(303, "", headers=[("Location", "/"), _cookie(token)])
        if url.path == "/":
            if not device:
                return self._send(401, _message_page(
                    "This device isn't paired yet.",
                    "On the PC: settings page, Relay stations, Add a phone or tablet.", _RESUME))
            # renewed on every visit, so a station in use never expires, and the
            # page keeps a copy for a browser that throws cookies away on close
            token = _token(self.headers.get("Cookie"))
            return self._send(200, _station_page(device["name"], token), headers=[_cookie(token)])
        if not device:
            if url.path in ("/portrait", "/portrait/", "/lists", "/lists/"):
                return self._send(401, _message_page(
                    "This device isn't paired yet.",
                    "On the PC: settings page, Relay stations, Add a phone or tablet.", _RESUME))
            return self._json(401, {"error": "not paired"})
        if url.path == "/portrait":
            return self._send(301, "", headers=[("Location", "/portrait/" + ("?" + url.query if url.query else ""))])
        if url.path == "/portrait/events":
            return self._portrait_stream()
        if url.path.startswith("/portrait/"):
            from web.portrait_serve import portrait_file

            code, kind, body, cache = portrait_file(url.path[len("/portrait/"):], url.query, station=True)
            if code != 200:
                return self._json(code, {"error": "not found"})
            return self._send(200, body, kind, cache=cache, csp=_PORTRAIT_CSP)
        if url.path in ("/lists", "/lists/"):
            return self._send(200, _LISTS.replace("__STYLE__", _STYLE))
        if url.path in ("/lists/data", "/lists/wait"):
            from life import lists
            if url.path == "/lists/wait":
                since = (parse_qs(url.query).get("since") or [""])[0]
                lists.wait(int(since) if since.lstrip("-").isdigit() else -1, timeout=25)
            return self._json(200, _lists_now())
        if url.path == "/info":
            # what this Luna's station server can do, so an app shows only what works
            from core import attachments

            # camera and chat: always on since API 5 (the device decides); still sent, because an
            # app written for 3 or 4 hides chat sync and the camera when they're missing or false
            return self._json(200, {"api": API_VERSION, "features": ["attachments", "camera", "chat"],
                                    "camera": {"presence": True, "look": True}, "chat": True,
                                    "attachments": attachments.info(), "max_typed": MAX_TYPED})
        if url.path in ("/chat", "/chat/events"):
            if url.path == "/chat/events":
                return self._chat_stream(device["key"])
            from core import chatlog

            q = parse_qs(url.query)

            def number(name):
                raw = (q.get(name) or [""])[0]
                return int(raw) if raw.isdigit() else None

            msgs = chatlog.messages(before=number("before"), after=number("after"), limit=number("limit") or 50)
            return self._json(200, {"messages": msgs})
        if url.path.startswith("/turn/"):
            turn = self._turn(url.path[6:], device)
            if turn:
                turn.seen = time.time()
            return self._json(200, turn.view()) if turn else self._json(404, {"error": "no such turn"})
        if url.path.startswith("/clip/"):
            tid, _, n = url.path[6:].partition("/")
            turn = self._turn(tid, device)
            if not turn or not n.isdigit() or int(n) >= len(turn.clips):
                return self._json(404, {"error": "no such clip"})
            turn.seen = time.time()
            return self._send(200, turn.clips[int(n)], "audio/wav")
        self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self._allowed():
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY or self.headers.get("Transfer-Encoding"):
            self.close_connection = True       # a body it won't read (chunked counts as none) can't stay on the line
        if length < 0 or length > MAX_BODY:
            return self._json(413, {"error": "too long", "code": "too_big"})
        # read before answering: hanging up on a body still arriving resets
        # the connection, and the device sees an error instead of the reply
        body = self.rfile.read(length)
        # same-origin only: another page on the tablet can't post here
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            return self._json(403, {"error": "wrong origin"})
        url = urlsplit(self.path)
        if url.path == "/resume":
            # the cookie is gone but the page kept the token: if it's still a
            # paired device's, hand the cookie back
            try:
                token = str(json.loads(body or b"{}").get("token") or "")[:200]
            except (ValueError, AttributeError):
                token = ""
            found = _by_token(token)
            if not found:
                return self._json(401, {"error": "not paired"})
            logbook.info("station", "%s came back without its cookie: restored", found["name"])
            return self._send(200, json.dumps({"ok": True}), "application/json", headers=[_cookie(token)])
        device = self._who()
        if not device:
            return self._json(401, {"error": "not paired"})

        if url.path in ("/talk", "/say"):
            attachment = None
            if url.path == "/talk":
                if len(body) > MAX_AUDIO:
                    return self._json(413, {"error": "that recording is too long", "code": "too_big"})
                if not body.startswith(b"RIFF") or (self.headers.get("Content-Type") or "") != "audio/wav":
                    return self._json(400, {"error": "send a WAV recording"})
                args = (body, None)
            else:
                kind = (self.headers.get("Content-Type") or "").lower()
                if kind.startswith("multipart/form-data"):
                    # words and one file in the same message (core/attachments.py)
                    from core import attachments

                    text, files = _form(self.headers.get("Content-Type"), body)
                    if files is None:
                        return self._json(400, {"error": "that form couldn't be read", "code": "bad_form"})
                    if len(files) > attachments.MAX_FILES:
                        return self._json(413, {"error": "one file a message", "code": "too_many"})
                    if files:
                        try:
                            attachment = attachments.prepare(*files[0])
                        except attachments.Refused as e:
                            return self._json(e.status, {"error": e.reason, "code": e.code})
                    text = text.strip()
                else:
                    try:
                        text = str(json.loads(body or b"{}").get("text") or "").strip()
                    except (ValueError, AttributeError):
                        text = ""
                if not text and attachment is not None:
                    text = "What do you think of this?" if attachment.kind == "image" else "Have a look at this."
                if not text:
                    return self._json(400, {"error": "nothing to say"})
                if len(text) > MAX_TYPED:
                    return self._json(413, {"error": f"keep it under {MAX_TYPED} characters"})
                args = (None, text, attachment)
            if not getattr(config, "STATION_ENABLED", False):
                return self._json(503, {"error": "relay stations are switched off"})
            _tidy()
            with _lock:
                busy = next((t for t in _turns.values() if t.device == device["key"] and not t.done_at), None)
                if busy is not None:
                    return self._json(409, {"error": "reading a book aloud - press Stop first" if busy.reading
                                            else "still answering the last one"})
                turn = Turn(device["name"], device["key"])
                _turns[turn.id] = turn
            threading.Thread(target=_run, args=(turn,) + args, daemon=True, name="station-turn").start()
            return self._json(200, {"turn": turn.id})
        if url.path in ("/lists/tick", "/lists/add", "/lists/clear"):
            if not self._who():
                return self._json(401, {"error": "not paired"})
            from life import lists
            try:
                data = json.loads(body or b"{}")
                if url.path == "/lists/tick":
                    lists.by_id(int(data.get("id")), bool(data.get("done")))
                elif url.path == "/lists/add":
                    lists.add(str(data.get("list") or "shopping"), [str(data.get("text") or "")],
                              who=self._who()["name"])
                else:
                    lists.clear(str(data.get("list") or "shopping"))
            except (ValueError, TypeError, AttributeError) as e:
                return self._json(400, {"error": str(e)[:200]})
            return self._json(200, _lists_now())
        if url.path == "/look":
            # a camera picture: for a picture request (?for=id) or, with no id, presence
            rid = (parse_qs(url.query).get("for") or [""])[0]
            if rid and not body:
                # nothing: its camera is off (the device's own setting)
                with _lock:
                    entry = _wanted.get(rid)
                    if not entry or entry["device"] != device["key"]:
                        return self._json(404, {"error": "no such request"})
                    _no_camera.add(device["key"])
                entry["done"].set()
                return self._json(200, {"ok": True})
            kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if kind not in ("image/jpeg", "image/jpg") or not body.startswith(b"\xff\xd8"):
                return self._json(400, {"error": "send one JPEG", "code": "not_jpeg"})
            if len(body) > MAX_PICTURE:
                return self._json(413, {"error": "that picture is too big", "code": "too_big"})
            with _lock:
                _no_camera.discard(device["key"])      # a picture: its camera is on
            if rid:
                with _lock:
                    entry = _wanted.get(rid)
                if not entry or entry["device"] != device["key"]:
                    return self._json(404, {"error": "no such request"})
                entry["data"] = body
                entry["done"].set()
                return self._json(200, {"ok": True})
            _presence(device["key"], body)
            return self._json(200, {"ok": True})
        if url.path == "/portrait/outfit":
            # the same state as the PC's: a station's report counts like the PC page's
            from life import clothes

            try:
                data = json.loads(body or b"{}")
            except ValueError:
                data = None
            ok = clothes.report(data)
            return self._send(204 if ok else 400, "")
        if url.path == "/portrait/touch":
            return self._send(204, "")
        if url.path.startswith("/stop/"):
            turn = self._turn(url.path[6:], device)
            if not turn:
                return self._json(404, {"error": "no such turn"})
            turn.stop()
            _lips(None)
            return self._json(200, {"ok": True})
        if url.path.startswith("/playing/"):
            # the device is starting clip n now: her portrait's mouth moves
            # with it (here and on the PC), timed to when it really plays
            tid, _, n = url.path[9:].partition("/")
            turn = self._turn(tid, device)
            if not turn or not n.isdigit() or int(n) >= len(turn.clips):
                return self._json(404, {"error": "no such clip"})
            turn.playing = max(turn.playing, int(n))
            turn.seen = time.time()
            _lips(turn.clips[int(n)])
            return self._json(200, {"ok": True})
        if url.path.startswith("/answer/"):
            turn = self._turn(url.path[8:], device)
            try:
                allow = bool(json.loads(body or b"{}").get("allow"))
            except (ValueError, AttributeError):
                return self._json(400, {"error": "bad answer"})
            if not turn or not turn.ask:
                return self._json(404, {"error": "nothing asked"})
            turn.answer(allow)
            return self._json(200, {"ok": True})
        self._json(404, {"error": "not found"})


def setup_url(code=""):
    port = int(getattr(config, "STATION_PORT", 8793)) + 1
    return f"http://{_state['ip'] or lan_ip()}:{port}/" + (f"?code={quote(code)}" if code else "")


def station_url(code=""):
    port = int(getattr(config, "STATION_PORT", 8793))
    return f"https://{_state['ip'] or lan_ip()}:{port}/" + (f"pair?code={quote(code)}" if code else "")


def running():
    return bool(_state["servers"])


def start():
    """Start the stations if they're switched on. Returns (ok, message)."""
    if running():
        return True, "already running"
    if not getattr(config, "STATION_ENABLED", False):
        return False, "switched off"
    if not available():
        _state["error"] = "needs the stations extra: python3 installer/install.py --extras stations"
        return False, _state["error"]
    try:
        ip = lan_ip()
        _state["ip"] = ip
        p = certificates(ip)
        port = int(getattr(config, "STATION_PORT", 8793))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(p["cert"], p["key"])
        secure = _TLSServer(("0.0.0.0", port), _Station, ctx)
        setup = _Server(("0.0.0.0", port + 1), _Setup)
    except Exception as e:
        _state["error"] = f"couldn't start: {e}"
        logbook.warn("station", "%s", _state["error"])
        return False, _state["error"]
    for server, name in ((secure, "station-https"), (setup, "station-setup")):
        threading.Thread(target=server.serve_forever, daemon=True, name=name).start()
    _state["servers"] = [secure, setup]
    _state["error"] = ""
    logbook.info("station", "relay stations on https://%s:%d (setup page on %d)", ip, port, port + 1)
    said = f"listening on {ip}, port {port} (setup page {port + 1})"
    try:
        from web import satellites  # experimental: ESPHome devices listed in config.json

        if satellites.configured():
            ok, sat = satellites.start()
            said += f"; satellites: {sat}"
    except Exception as e:
        logbook.warn("station", "satellites didn't start: %s", e)
    return True, said


def stop():
    try:
        from web import satellites

        satellites.stop()
    except Exception:
        pass
    servers, _state["servers"] = _state["servers"], []
    for server in servers:
        server.closed = True
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass
    return bool(servers)


def panel():
    """What the settings page shows about the stations."""
    port = int(getattr(config, "STATION_PORT", 8793))
    firewall = ""
    if sys.platform.startswith("linux") and os.path.exists("/usr/bin/firewall-cmd"):
        firewall = (f"sudo firewall-cmd --permanent --add-port={port}-{port + 1}/tcp "
                    f"&& sudo firewall-cmd --reload")
    return {"on": bool(getattr(config, "STATION_ENABLED", False)), "running": running(),
            "error": _state["error"], "available": available(), "ip": _state["ip"] or lan_ip(),
            "port": port, "firewall": firewall,
            "devices": [{"key": k, "name": v.get("name", ""), "paired": v.get("paired", ""),
                         "connected": connected(k)}
                        for k, v in devices().items()],
            "satellites": _satellites()}


def _satellites():
    """The experimental ESPHome satellites and how they're doing."""
    try:
        from web import satellites

        running = {d["name"]: d for d in satellites.status()}
        return [running.get(str(s.get("name") or s["host"])[:30],
                            {"name": str(s.get("name") or s["host"]), "host": s["host"], "status": "not started"})
                for s in satellites.configured()]
    except Exception:
        return []


def qr_svg(text):
    """The address as a QR code (SVG), or None without the segno package.
    A viewBox and no fixed size, so the page's box scales it instead of
    cropping it (it's drawn 222 px wide, the box is 180)."""
    try:
        import segno
    except ImportError:
        return None
    out = io.BytesIO()
    segno.make(text, error="m").save(out, kind="svg", scale=6, border=2, dark="#120d1c", light="#ffffff",
                                    xmldecl=False, svgns=True, omitsize=True)
    return out.getvalue().decode()


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
_STYLE = """
:root{--bg:#120d1c;--panel:#1a1328;--line:#3a2d55;--text:#ece6f7;--dim:#a49bc0;--accent:#ff87d7;--ok:#7be0a8;--warn:#ffcf6b}
*{box-sizing:border-box}html,body{margin:0;min-height:100%;background:var(--bg);color:var(--text);
font:17px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:560px;margin:0 auto;padding:24px 18px 40px}
h1{font-size:24px;margin:8px 0 4px}h2{font-size:18px;margin:22px 0 6px}
p,li{color:var(--dim)}b{color:var(--text)}a{color:var(--accent)}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin:14px 0}
.btn{display:inline-block;background:var(--accent);color:#120d1c;font-weight:700;text-decoration:none;
border:0;border-radius:12px;padding:14px 20px;font-size:17px}
ol{padding-left:22px}code{background:#0e0a16;border:1px solid var(--line);border-radius:6px;padding:1px 6px}
"""


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _message_page(title, line, extra=""):
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport "
            f"content='width=device-width,initial-scale=1'><title>Luna</title><style>{_STYLE}</style></head>"
            f"<body><main><h1>{_esc(title)}</h1><p>{_esc(line)}</p>{extra}</main></body></html>")


# On a "not paired" page: if this browser kept a token from an earlier visit
# (the cookie was thrown away when the browser closed), trade it back for the
# cookie and go in. A token that was unpaired on the PC is dropped.
_RESUME = """<p id=resume></p><script>
(async () => {
  let t = null;
  try { t = localStorage.getItem('""" + KEEP_KEY + """'); } catch (e) {}
  if (!t) return;
  document.getElementById('resume').textContent = 'This device was paired before: reconnecting...';
  try {
    const r = await fetch('/resume', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                      body: JSON.stringify({token: t})});
    if (r.ok) { location.replace('/'); return; }
    if (r.status === 401) { try { localStorage.removeItem('""" + KEEP_KEY + """'); } catch (e) {} }
  } catch (e) {}
  document.getElementById('resume').textContent = 'It was unpaired on the PC: pair it again.';
})();
</script>"""


def _setup_page(code):
    nxt = station_url(code) if code else ""
    step2 = (f'<a class=btn href="{_esc(nxt)}">Open Luna</a>' if code else
             "<p>Then scan the pairing QR code from the PC (settings page, Relay stations).</p>")
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>Set up Luna</title><style>{_STYLE}</style></head>
<body><main>
<h1>Talk to Luna from here</h1>
<p>Two steps, once. After that this device opens straight to Luna.</p>
<div class=card><h2>1. Trust Luna's certificate</h2>
<p>Phones only allow the microphone on secure pages. Luna made its own certificate on your PC
(its key never leaves it), and this device needs to trust it once. It can only vouch for
addresses on a home network, never for a real website.</p>
<p><a class=btn href="/luna-ca.crt">Download the certificate</a></p>
<p><b>Android:</b> Settings, <b>Security</b> (or Security and privacy), <b>More security settings</b>,
<b>Encryption and credentials</b>, <b>Install a certificate</b>, <b>CA certificate</b>, then
<b>Install anyway</b> and pick <code>luna-ca.crt</code> from Downloads. Use Chrome for Luna.</p>
<p><b>iPhone / iPad:</b> open the download in Safari and tap <b>Allow</b>. Then Settings,
<b>Profile Downloaded</b>, <b>Install</b>. Last: Settings, General, About,
<b>Certificate Trust Settings</b>, switch on <b>Luna</b>.</p>
</div>
<div class=card><h2>2. Pair</h2>{step2}
<p>The code works once, for {PAIR_MINUTES} minutes.</p></div>
</main></body></html>"""


def _station_page(room, token=""):
    keep = json.dumps(token or "").replace("<", "\\u003c")
    return (_PAGE.replace("__STYLE__", _STYLE).replace("__ROOM__", _esc(room))
            .replace("__KEEP__", keep).replace("__KEEP_KEY__", KEEP_KEY))


def _web_page(name):
    """A page's HTML from web/ (kept out of the code so each side reads as what it is)."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), encoding="utf-8") as f:
        return f.read()


_PAGE = _web_page("station.html")   # the page itself: web/station.html
_LISTS = _web_page("lists.html")     # her lists, to tick off at the store: web/lists.html


def _lists_now():
    from life import lists
    return {"version": lists.version(),
            "lists": {n: lists.items(n, done=True) for n in lists.lists()}}
