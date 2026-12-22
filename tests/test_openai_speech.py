"""Her voice from a server speaking the OpenAI speech API (voice/openai_speech.py),
the protocol choice on the setup page (web/connect.py) and in the launcher
(launch.py). No network: requests and the setup page's _get are mocked.

    python -m unittest discover tests        (from the repo folder)
"""
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
import wave
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

import config  # noqa: E402
import requests  # noqa: E402
from voice import openai_speech  # noqa: E402


class Answer:
    def __init__(self, status=200, content=b"", data=None):
        self.status_code, self.content, self._data = status, content, data
        self.text = "" if data is None else json.dumps(data)

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data


def wav(samples, rate=24000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.asarray(samples) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def streamed_wav(samples, rate=24000):
    """A WAV written before its length was known: 0xFFFFFFFF in both sizes."""
    data = (np.asarray(samples) * 32767).astype("<i2").tobytes()
    fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    return (b"RIFF" + struct.pack("<I", 0xFFFFFFFF) + b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt
            + b"data" + struct.pack("<I", 0xFFFFFFFF) + data)


class Settings(unittest.TestCase):
    def setUp(self):
        for k, v in {"TTS_PROVIDER": "openai", "TTS_URL": "http://127.0.0.1:8880", "VOICE": "af_heart",
                     "TTS_OPENAI_MODEL": "kokoro"}.items():
            p = mock.patch.object(config, k, v, create=True)
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"TTS_API_KEY": ""})
        env.start()
        self.addCleanup(env.stop)
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        p = mock.patch.object(openai_speech, "CREDENTIALS_FILE", os.path.join(home, "tts.json"))
        p.start()
        self.addCleanup(p.stop)


class Speaking(Settings):
    def test_the_request(self):
        sent = {}

        def post(url, json=None, headers=None, timeout=None):
            sent.update(url=url, body=json, headers=headers)
            return Answer(content=wav([0.0, 0.5, -0.5]))

        with mock.patch.object(requests, "post", post):
            samples, rate = openai_speech.synthesize("Hello there.", 1.2)
        self.assertEqual(sent["url"], "http://127.0.0.1:8880/v1/audio/speech")
        self.assertEqual(sent["body"], {"model": "kokoro", "input": "Hello there.", "voice": "af_heart",
                                        "speed": 1.2, "response_format": "wav"})
        self.assertEqual(sent["headers"], {})                                  # a local server: no key sent
        self.assertEqual(rate, 24000)
        self.assertAlmostEqual(float(samples[1]), 0.5, places=3)

    def test_the_address_with_v1_and_a_key(self):
        sent = {}
        with mock.patch.object(config, "TTS_URL", "https://api.example.com/v1/"), \
                mock.patch.dict(os.environ, {"TTS_API_KEY": "sk-1"}), \
                mock.patch.object(requests, "post", lambda url, **k: sent.update(url=url, **k) or Answer(content=wav([0.1]))):
            openai_speech.synthesize("Hi", 1.0)
        self.assertEqual(sent["url"], "https://api.example.com/v1/audio/speech")
        self.assertEqual(sent["headers"], {"Authorization": "Bearer sk-1"})

    def test_a_streamed_wav(self):
        samples, rate = openai_speech.decode(streamed_wav([0.25, -0.25, 0.5], 22050))
        self.assertEqual(rate, 22050)
        self.assertEqual(len(samples), 3)
        self.assertAlmostEqual(float(samples[2]), 0.5, places=3)

    def test_a_wav_with_a_zero_data_size(self):
        payload = bytearray(wav([0.25, -0.25, 0.5, 0.0]))
        payload[40:44] = b"\x00\x00\x00\x00"                                # the data chunk's size, written as 0
        samples, rate = openai_speech.decode(bytes(payload))
        self.assertEqual(len(samples), 4)                                    # not silence
        self.assertAlmostEqual(float(samples[2]), 0.5, places=3)

    def test_an_extensible_float_wav(self):
        data = np.array([0.5, -0.25], dtype="<f4").tobytes()
        guid = struct.pack("<H", 3) + bytes(14)                                # the sub-format: float
        fmt = struct.pack("<HHIIHH", 0xFFFE, 1, 24000, 96000, 4, 32) + struct.pack("<HHI", 22, 32, 4) + guid
        payload = (b"RIFF" + struct.pack("<I", 0xFFFFFFFF) + b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
                   + b"data" + struct.pack("<I", 0xFFFFFFFF) + data)
        samples, _rate = openai_speech.loose_wav(payload)
        self.assertAlmostEqual(float(samples[0]), 0.5, places=5)

    def test_refusals_said_plainly(self):
        with mock.patch.object(requests, "post", return_value=Answer(401, data={"error": {"message": "no"}})):
            with self.assertRaisesRegex(RuntimeError, "wants an API key"):
                openai_speech.synthesize("Hi")
        with mock.patch.object(requests, "post", return_value=Answer(400, data={"detail": "unknown voice"})):
            with self.assertRaisesRegex(RuntimeError, "unknown voice"):
                openai_speech.synthesize("Hi")
        fastapi = {"detail": [{"loc": ["body", "voice"], "msg": "unknown voice 'bob'"}]}
        with mock.patch.object(requests, "post", return_value=Answer(422, data=fastapi)):
            with self.assertRaisesRegex(RuntimeError, "unknown voice 'bob'$"):
                openai_speech.synthesize("Hi")
        with mock.patch.object(requests, "post", return_value=Answer(content=b"ID3\x04rest-of-an-mp3")):
            with self.assertRaisesRegex(RuntimeError, "an MP3"):
                openai_speech.synthesize("Hi")
        with mock.patch.object(requests, "post", side_effect=requests.exceptions.ConnectionError("refused")):
            with self.assertRaises(ConnectionError):
                openai_speech.synthesize("Hi")

    def test_the_voice_path_uses_it_without_kokoro_markup(self):
        from voice import tts

        said = []
        with mock.patch.object(config, "PRONOUNCE", {"nya": "nja"}, create=True), \
                mock.patch.object(openai_speech, "synthesize",
                                  lambda text, speed: said.append(text) or (np.zeros(240, np.float32), 24000)), \
                mock.patch.object(tts, "_finish", lambda s, r: (s, r)):
            tts._synthesize("nya hello")
        self.assertEqual(said, ["nya hello"])                                  # no [nya](/nja/) for another engine


class Health(Settings):
    def test_up_down_and_a_key(self):
        with mock.patch.object(requests, "get", return_value=Answer(200, data={"data": []})):
            self.assertEqual(openai_speech.health(), (True, ""))
        with mock.patch.object(requests, "get", side_effect=requests.exceptions.ConnectionError("x")):
            self.assertFalse(openai_speech.health()[0])
        with mock.patch.object(requests, "get", return_value=Answer(404)):
            self.assertTrue(openai_speech.health()[0])                         # it answered: it's there
        with mock.patch.object(requests, "get", return_value=Answer(401)):
            ok, why = openai_speech.health()
        self.assertFalse(ok)
        self.assertIn("API key", why)

    def test_voices(self):
        with mock.patch.object(requests, "get", return_value=Answer(data={"voices": ["af_heart", "am_adam"]})):
            self.assertEqual(openai_speech.voices(), ["af_heart", "am_adam"])
        with mock.patch.object(requests, "get", return_value=Answer(data={"voices": [{"name": "alba"}, {"id": "jean"}]})):
            self.assertEqual(openai_speech.voices(), ["alba", "jean"])
        with mock.patch.object(requests, "get", return_value=Answer(404)):
            with self.assertRaisesRegex(RuntimeError, "set one by name"):
                openai_speech.voices()


class SetupPage(unittest.TestCase):
    def setUp(self):
        from web import connect

        self.connect = connect
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.config = os.path.join(self.dir, "config.json")
        with open(self.config, "w") as f:
            json.dump({"tts": {"voice": "af_heart"}}, f)
        p = mock.patch.object(connect, "CONFIG", self.config)
        p.start()
        self.addCleanup(p.stop)
        connect.S.__init__()

    def answers(self, table):
        """_get faked: the path's status, 0 for anything not listed."""
        return mock.patch.object(self.connect, "_get", lambda url, key="", timeout=3.0: next(
            ((s, d) for path, (s, d) in table.items() if url.endswith(path)), (0, None)))

    def test_each_protocol_checked_in_its_own_way(self):
        luna = {"/health": (200, {"ok": True}), "/v1/models": (404, None), "/v1/audio/voices": (404, None)}
        oai = {"/health": (404, None), "/v1/models": (200, {"data": []})}
        with self.answers(luna):
            self.assertTrue(self.connect.probe_speech("http://h:8899")["ok"])
            r = self.connect.probe_speech("http://h:8899", protocol="openai")
            self.assertFalse(r["ok"])
            self.assertEqual(r["other"], "kokoro")                             # says which it does speak
        with self.answers(oai):
            self.assertTrue(self.connect.probe_speech("http://h:8880/v1", protocol="openai")["ok"])
            r = self.connect.probe_speech("http://h:8880")
            self.assertEqual((r["ok"], r["other"]), (False, "openai"))
            self.assertIn("OpenAI speech API", r["why"])

    def test_the_protocol_alone_moves_where_this_computer_is_looked_at(self):
        self.connect.set_speech(b'{"choice":"","protocol":"openai"}')
        self.assertEqual(self.connect.S.speech["protocol"], "openai")
        asked = []
        with mock.patch.object(self.connect, "places", return_value=[]), \
                mock.patch.object(self.connect, "probe_speech",
                                  lambda base, timeout=3.0, protocol="kokoro": asked.append((base, protocol)) or {"ok": False}):
            self.connect.look_once()
        self.assertEqual(asked, [(self.connect.SPEECH_LOCAL_OPENAI, "openai")])

    def test_the_protocol_is_saved(self):
        with self.answers({"/v1/models": (200, {"data": []})}):
            r = self.connect.set_speech(b'{"choice":"local","protocol":"openai"}')
        self.assertTrue(r["ok"])
        with open(self.config) as f:
            tts = json.load(f)["tts"]
        self.assertEqual((tts["url"], tts["provider"], tts["voice"]), (self.connect.SPEECH_LOCAL_OPENAI, "openai", "af_heart"))
        self.assertEqual(self.connect.S.speech["protocol"], "openai")
        with self.answers({}):
            self.connect.set_speech(b'{"choice":"remote","address":"192.168.1.9","protocol":"bogus"}')
        with open(self.config) as f:
            tts = json.load(f)["tts"]
        self.assertEqual((tts["url"], tts["provider"]), ("http://192.168.1.9:8899", "kokoro"))


class Launcher(unittest.TestCase):
    def test_up_is_asked_the_protocol_s_way(self):
        import launch

        asked = []
        with mock.patch.object(launch, "settings", return_value={"tts": {"provider": "openai"}}), \
                mock.patch.object(launch, "_speech_answers", lambda url: asked.append(url) or url.endswith("/v1/models")):
            self.assertTrue(launch.openai_speech())
            self.assertTrue(launch.voice_up("http://127.0.0.1:8880/v1"))
        self.assertEqual(asked, ["http://127.0.0.1:8880/v1/models"])
        import urllib.error

        with mock.patch.object(launch.urllib.request, "urlopen",
                               side_effect=urllib.error.HTTPError("u", 401, "key", None, None)):
            self.assertTrue(launch._speech_answers("http://h/v1/models"))           # wants a key: it's there
        with mock.patch.object(launch, "settings", return_value={"tts": {}}), \
                mock.patch.object(launch, "up", lambda url: url.endswith("/health")):
            self.assertFalse(launch.openai_speech())
            self.assertTrue(launch.voice_up("http://127.0.0.1:8899"))


class KeyFile(unittest.TestCase):
    """tts.api_key: saved to ~/.config/ai-voice/tts.json by the settings pages, never config.json."""

    def setUp(self):
        import tempfile

        import config

        self.config = config
        self.dir = tempfile.mkdtemp()
        self.file = os.path.join(self.dir, "ai-voice", "tts.json")
        patch = mock.patch.object(config, "key_file", lambda path: self.file)
        patch.start()
        self.addCleanup(patch.stop)

    def test_saved_read_and_cleared_in_its_own_file(self):
        from voice import openai_speech
        from web import settings_web

        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w") as f:
            json.dump({"other": 1}, f)
        with mock.patch.object(self.config, "_store", side_effect=AssertionError("not config.json")):
            self.assertEqual(self.config.save_any("tts.api_key", "  sk-123 "), ("sk-123", True))
        with open(self.file) as f:
            self.assertEqual(json.load(f), {"other": 1, "api_key": "sk-123"})
        if os.name == "posix":
            self.assertEqual(os.stat(self.file).st_mode & 0o777, 0o600)

        with mock.patch.object(openai_speech, "CREDENTIALS_FILE", self.file), mock.patch.dict(os.environ, {"TTS_API_KEY": ""}):
            self.assertEqual(openai_speech.api_key(), "sk-123")
        item = settings_web.entry("tts.api_key")
        self.assertEqual((item["kind"], item["value"], item["has"]), ("secret", None, True))

        self.assertTrue(self.config.reset_setting("tts.api_key"))
        with open(self.file) as f:
            self.assertEqual(json.load(f), {"other": 1})
        self.assertFalse(self.config.reset_setting("tts.api_key"))
        self.assertFalse(settings_web.entry("tts.api_key")["has"])

    def test_a_stale_temp_file_doesnt_leave_it_readable(self):
        os.makedirs(os.path.dirname(self.file))
        with open(self.file + ".tmp", "w") as f:
            f.write("old")
        os.chmod(self.file + ".tmp", 0o644)
        modes, dump = [], json.dump

        def watched(data, f, **kw):         # the key is written only once the file is private
            modes.append(os.stat(self.file + ".tmp").st_mode & 0o777)
            return dump(data, f, **kw)

        with mock.patch.object(self.config.json, "dump", watched):
            self.config.save_key("tts.api_key", "sk-2")
        self.assertFalse(os.path.exists(self.file + ".tmp"))
        if os.name == "posix":
            self.assertEqual(modes, [0o600])
        self.assertEqual(self.config.stored_key("tts.api_key"), "sk-2")

    def test_a_broken_file_is_never_written_over(self):
        os.makedirs(os.path.dirname(self.file))
        with open(self.file, "w") as f:
            f.write("{oops")
        with self.assertRaises(ValueError):
            self.config.save_any("tts.api_key", "sk-1")
        with open(self.file) as f:
            self.assertEqual(f.read(), "{oops")
        self.assertEqual(self.config.stored_key("tts.api_key"), "")

    def test_set_never_prints_it(self):
        from commands import settings

        self.config.save_key("tts.api_key", "sk-9")
        self.assertEqual(settings._shown("tts.api_key", None), "(set, hidden)")
        self.assertEqual(settings._shown("llm.api_key", "abc"), "(set, hidden)")
        self.assertEqual(settings._shown("tts.speed", 1.1), 1.1)


if __name__ == "__main__":
    unittest.main()
