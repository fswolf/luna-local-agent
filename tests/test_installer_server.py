"""The installer on a box that already has a model server, and on a headless
server (--server): it uses what's there and leaves out what only a desk needs.

    python -m unittest discover tests        (from the repo folder)
"""
import argparse
import contextlib
import importlib.util
import io
import os
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("luna_installer_srv", os.path.join(ROOT, "installer", "install.py"))
install = importlib.util.module_from_spec(spec)
spec.loader.exec_module(install)


def args(**kw):
    base = dict(yes=True, server=False, no_system=True, backend=None, model="auto", only=None, extras=None)
    base.update(kw)
    return argparse.Namespace(**base)


class Server(unittest.TestCase):
    def missing_for(self, server):
        out = io.StringIO()
        with mock.patch.object(install, "ARGS", args(server=server)), \
                mock.patch.object(install, "package_manager", return_value=("apt-get", ["sudo", "apt-get", "install", "-y"])), \
                mock.patch.object(install, "installed", return_value=False), \
                mock.patch.object(install, "SYSTEM", "Linux"), \
                mock.patch.object(install.sys, "base_prefix", "/usr"), contextlib.redirect_stdout(out):
            # the system's own Python (/usr): a Python of its own, like GitHub's, needs no venv package
            install.system_packages()
        return out.getvalue()

    def test_a_server_skips_audio_and_the_keyboard(self):
        desk, server = self.missing_for(False), self.missing_for(True)
        for pkg in ("portaudio19-dev", "build-essential"):
            self.assertIn(pkg, desk)
            self.assertNotIn(pkg, server)
        self.assertNotIn("-dev ", server.split("install these yourself")[1] + " ")
        for pkg in ("espeak-ng", "git", "-venv"):      # her voice for stations, and Python's venv, stay
            self.assertIn(pkg, server)

    def test_a_running_server_means_none_is_set_up(self):
        found = {"what": "Ollama", "base": "http://localhost:11434", "ok": True, "why": ""}
        state = {}
        with mock.patch.object(install, "ARGS", args()), \
                mock.patch.object(install, "existing_server", return_value=found), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(install.found_server(state), found)
        self.assertEqual(state["backend"], "skip")

    def test_nothing_running_changes_nothing(self):
        state = {}
        with mock.patch.object(install, "ARGS", args()), \
                mock.patch.object(install, "existing_server", return_value=None), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(install.found_server(state))
        self.assertEqual(state, {})

    def test_the_connect_page_looks_for_ollama_and_vllm(self):
        conn = install._connect()
        ports = {base.rsplit(":", 1)[1] for _what, base in conn.LOCAL}
        self.assertTrue({"1234", "8080", "11434", "8000"} <= ports)


if __name__ == "__main__":
    unittest.main()
