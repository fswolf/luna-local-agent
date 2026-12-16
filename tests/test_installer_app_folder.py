"""The installer points the desktop app at the install it made (the app's
luna-folder file), so the app and start.sh run one Luna; uninstalling takes
that pointer away again, but only when it points here.

    python -m unittest discover tests        (from the repo folder)
"""
import importlib.util
import os
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "installer", file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


install = load("luna_installer_af", "install.py")
uninstall = load("luna_uninstaller_af", "uninstall.py")


class AppFolder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = os.path.join(self.tmp.name, "luna")

    def test_the_install_is_written_for_the_app(self):
        with mock.patch.object(install, "app_data_dir", return_value=self.data):
            install.point_app()
        with open(os.path.join(self.data, "luna-folder"), encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), install.ROOT)

    def test_not_from_inside_the_app(self):
        with mock.patch.dict(os.environ, {"LUNA_APP": "1"}), \
                mock.patch.object(install, "point_app") as point, mock.patch.object(install, "note"):
            install.launchers({"venv_python": "py"})
        point.assert_not_called()                  # the app's own copy never points the app at itself

    def test_uninstall_removes_only_its_own_pointer(self):
        os.makedirs(self.data)
        pointer = os.path.join(self.data, "luna-folder")
        for target, kept in ((uninstall.ROOT, False), ("/somewhere/else", True)):
            with open(pointer, "w", encoding="utf-8") as f:
                f.write(target + "\n")
            with mock.patch.object(uninstall, "app_dir", return_value=self.data), \
                    mock.patch.object(uninstall, "STATE", os.path.join(self.tmp.name, "none.json")), \
                    mock.patch.object(uninstall, "ask", return_value=False), \
                    mock.patch.object(uninstall, "gone", side_effect=lambda path, what: path == pointer and os.remove(path)):
                try:
                    uninstall.main()
                except SystemExit:
                    pass
            self.assertEqual(os.path.exists(pointer), kept, target)


if __name__ == "__main__":
    unittest.main()
