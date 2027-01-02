"""A copy of portrait/nightstand.json for a test (life/nightstand.py reads it), so a test
can switch things off or add one without touching yours.

    stand_file.use_copy(self)                      in setUp
    stand_file.change("cup", enabled=False)        for the rest of the test
    with stand_file.switched("book"): ...          off for a while
"""
import os
import shutil
import tempfile
from contextlib import contextmanager
from unittest import mock

from life import nightstand

SHIPPED = nightstand.FILE


def use_copy(test):
    folder = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
    path = os.path.join(folder, "nightstand.json")
    shutil.copy(SHIPPED, path)
    for p in (mock.patch.object(nightstand, "FILE", path), mock.patch.dict(nightstand._file, stamp=None, items={}),
              mock.patch.dict(nightstand._out, clear=True)):
        p.start()
        test.addCleanup(p.stop)
    return path


def change(item, **values):
    data = nightstand._raw()
    data.setdefault(item, {}).update(values)
    nightstand.write(data)


@contextmanager
def switched(item, on=False):
    was = nightstand._raw().get(item, {}).get("enabled", True)
    change(item, enabled=on)
    try:
        yield
    finally:
        change(item, enabled=was)
