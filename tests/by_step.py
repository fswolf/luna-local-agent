"""For tests that stand in for a work step's turn: a change made the way the step's own tools make it,
between the two looks at the folder that mark it as the step's (mind/changes.py). A change made without
this is somebody else's."""
import os
from contextlib import contextmanager


@contextmanager
def by_step(ws):
    from mind import changes

    ops = changes.working.get(os.path.realpath(ws))
    if ops:
        ops.before()
    yield
    if ops:
        ops.after()
