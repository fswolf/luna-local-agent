"""Her voice from any server that speaks the OpenAI speech API.

Off unless tts.provider is "openai". Many speech servers answer this
format, so one client reaches all of them: Kokoro-FastAPI, wrappers for
Pocket TTS and Chatterbox, and OpenAI's own. Everything else about her
voice stays the same - chunking, mood speed and pitch, volume, lip sync -
only how the sound is asked for changes.

    POST {tts.url}/v1/audio/speech
         {"model", "input", "voice", "speed", "response_format": "wav"}  ->  audio

tts.url is the server's address, with or without the /v1 on the end.
`voice` is the voice by its name on that server, as with any speech
server; tts.openai.model is the model name it wants (tts-1 by default,
which most local servers accept or ignore). A server on your own machine
needs no key. One that wants a key reads it from outside the repo, like
every other credential:

    ~/.config/ai-voice/tts.json   {"api_key": "..."}

(tts.api_key on the settings page saves it there), or the TTS_API_KEY
environment variable. With a server elsewhere, each sentence she says is
sent there to be spoken.
"""
import json
import os
import struct

import numpy as np
import requests

import config
from core import logbook

CREDENTIALS_FILE = config.key_file("tts.api_key")   # the settings pages save it there
DEFAULT_MODEL = "tts-1"


def enabled():
    return str(getattr(config, "TTS_PROVIDER", "kokoro")).lower() == "openai"


def api_key():
    """The key, or "" (a local server needs none)."""
    key = os.environ.get("TTS_API_KEY", "").strip()
    if key:
        return key
    try:
        with open(CREDENTIALS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return ""
    except (OSError, ValueError) as e:
        logbook.warn("tts", "%s can't be read: %s", CREDENTIALS_FILE, e)
        return ""
    return str(data.get("api_key") or "").strip() if isinstance(data, dict) else ""


def _base():
    """tts.url without a trailing /v1, so either way of writing it works."""
    url = str(getattr(config, "TTS_URL", "") or "").rstrip("/")
    return url[:-3] if url.endswith("/v1") else url


def endpoint(path):
    return f"{_base()}/v1{path}"


def model():
    return str(getattr(config, "TTS_OPENAI_MODEL", "") or "").strip() or DEFAULT_MODEL


def _headers():
    key = api_key()
    return {"Authorization": f"Bearer {key}"} if key else {}


def why_not():
    """What's missing before she can speak through it, or ""."""
    if not _base():
        return "no speech server address - set tts.url"
    return ""


def _explain(response):
    """A refusal in words: the server's own message when it sent one."""
    detail = ""
    try:
        data = response.json()
        err = data.get("error") if isinstance(data, dict) else None
        detail = (err.get("message") if isinstance(err, dict) else err) or (
            data.get("detail") if isinstance(data, dict) else "") or ""
        if isinstance(detail, list):
            # FastAPI's way (Kokoro-FastAPI and most Python servers): a list of
            # problems, each with its own "msg"
            detail = "; ".join(str(d.get("msg") or d) if isinstance(d, dict) else str(d) for d in detail)
    except ValueError:
        detail = (response.text or "").strip()
    detail = " ".join(str(detail).split())[:200]
    if response.status_code == 401:
        return f"the speech server wants an API key (tts.api_key on the settings page, saved in {CREDENTIALS_FILE})"
    return f"the speech server refused (HTTP {response.status_code})" + (f": {detail}" if detail else "")


def synthesize(text, speed=1.0):
    """One chunk of her words -> (float32 samples in [-1, 1], sample rate).
    ConnectionError when the server can't be reached, RuntimeError when it
    answered no; tts.py handles both the way it does for any server."""
    missing = why_not()
    if missing:
        raise RuntimeError(missing)
    body = {"model": model(), "input": text, "voice": str(getattr(config, "VOICE", "") or "alloy"),
            "speed": speed, "response_format": "wav"}
    try:
        response = requests.post(endpoint("/audio/speech"), json=body, headers=_headers(), timeout=(10, 180))
    except requests.exceptions.RequestException as e:
        raise ConnectionError(f"speech server unreachable at {_base()}: {e}") from e
    if response.status_code >= 400:
        raise RuntimeError(_explain(response))
    return decode(response.content or b"")


def decode(payload):
    """The audio it sent -> (samples, rate). A WAV first, the normal way; a
    WAV streamed as it was made (no real length in its header) the loose way."""
    from voice import tts

    try:
        samples, rate = tts._decode(payload)
        # a WAV whose data size was written as 0 reads as no audio at all here,
        # with the audio right there after the header: the loose way finds it
        if len(samples) or len(payload) <= 44:
            return samples, rate
    except Exception:
        pass
    try:
        return loose_wav(payload)
    except ValueError as e:
        start = payload[:4]
        what = "an MP3" if start[:3] == b"ID3" or start[:2] in (b"\xff\xfb", b"\xff\xf3") else "something that isn't a WAV"
        raise RuntimeError(f"the speech server sent {what} - it has to answer response_format wav ({e})") from None


def loose_wav(payload):
    """A WAV whose header sizes are placeholders (0 or 0xFFFFFFFF, written
    before the length was known): the fmt chunk read as usual, and the data
    taken to the end of what arrived."""
    if len(payload) < 12 or payload[:4] != b"RIFF" or payload[8:12] != b"WAVE":
        raise ValueError("no RIFF/WAVE header")
    pos, fmt = 12, None
    while pos + 8 <= len(payload):
        cid, size = payload[pos:pos + 4], struct.unpack("<I", payload[pos + 4:pos + 8])[0]
        body = pos + 8
        if cid == b"fmt ":
            fmt = list(struct.unpack("<HHIIHH", payload[body:body + 16]))
            if fmt[0] == 0xFFFE and size >= 26 and body + 26 <= len(payload):
                # WAVE_FORMAT_EXTENSIBLE: the real format (PCM or float) is the
                # first two bytes of the sub-format GUID
                fmt[0] = struct.unpack("<H", payload[body + 24:body + 26])[0]
        elif cid == b"data":
            if not fmt:
                raise ValueError("data before fmt")
            end = len(payload) if size in (0, 0xFFFFFFFF) or body + size > len(payload) else body + size
            return _samples(payload[body:end], fmt)
        if size in (0xFFFFFFFF,) or body + size > len(payload):
            break
        pos = body + size + (size & 1)
    raise ValueError("no audio data in it")


def _samples(raw, fmt):
    code, channels, rate, _byterate, _align, bits = fmt
    width = bits // 8
    if code == 3 and bits == 32:
        dtype = "<f4"
    elif code == 1 and bits in (16, 32):
        dtype = "<i2" if bits == 16 else "<i4"
    else:
        raise ValueError(f"audio format {code} at {bits} bits")
    usable = len(raw) - len(raw) % (width * max(1, channels))
    data = np.frombuffer(raw[:usable], dtype=dtype)
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    samples = data.astype(np.float32) if dtype == "<f4" else data.astype(np.float32) / float(1 << (bits - 1))
    return np.clip(np.nan_to_num(samples), -1.0, 1.0), int(rate)


def health():
    """(ok, why): is a server answering there? The model list first (most of
    these servers have one), the plain /health second; any answer that isn't
    an error means it's up."""
    missing = why_not()
    if missing:
        return False, missing
    for url in (endpoint("/models"), f"{_base()}/health"):
        try:
            response = requests.get(url, headers=_headers(), timeout=5)
        except requests.exceptions.RequestException as e:
            return False, f"no speech server answering at {_base()}: {e}"
        if response.status_code == 401:
            return False, _explain(response)
        if response.status_code < 400:
            return True, ""
    return True, ""        # it answered both, just not with those pages: it's there


def voices():
    """The voice names the server offers, when it lists them (Kokoro-FastAPI
    does, at /v1/audio/voices); RuntimeError says when it doesn't."""
    try:
        response = requests.get(endpoint("/audio/voices"), headers=_headers(), timeout=5)
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"couldn't reach {_base()}: {e}") from e
    if response.status_code >= 400:
        raise RuntimeError("this server doesn't list its voices - set one by name: /voice <name>")
    try:
        data = response.json()
    except ValueError:
        raise RuntimeError("the server didn't answer with a list of voices") from None
    listed = data.get("voices") if isinstance(data, dict) else data
    out = []
    for v in listed or []:
        name = v if isinstance(v, str) else (v.get("name") or v.get("id") or v.get("voice_id")) if isinstance(v, dict) else None
        if name:
            out.append(str(name))
    return out
