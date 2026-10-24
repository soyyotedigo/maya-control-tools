"""
Compatibility layer — PySide2/6 imports and Maya detection.

All views should import Qt bindings from this module instead of
importing PySide2 or PySide6 directly.

Qt is resolved on first access, not at import time (PEP 562). Most of this
package never touches Qt -- ``maya/operations``, ``model/`` and the
installers only want ``is_maya()`` -- and making them all drag in PySide
would mean the Maya-free half of the test suite could not run without it
either, including on the Python 3.7 that Maya 2022 ships and PySide6 does
not support.

There is deliberately no fallback when neither binding is installed. There
used to be: a 1554-line hand-written Qt stub, which let the view tests run
with no PySide at all. It also let them pass while asserting things real Qt
does not do -- a QPropertyAnimation that finished instantly, a QIcon that
needed no QApplication, a QFileSystemWatcher that accepted paths that do not
exist -- so a green run locally meant something different from a green run
in CI, which has always installed PySide6. Install PySide6 to run the view
tests; everything else runs without it.
"""

from __future__ import annotations

import os
import sys

# ------------------------------------------------------------------
# PySide abstraction
# ------------------------------------------------------------------

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_QT_NAMES = (
    "QtCore", "QtGui", "QtWidgets", "Signal", "Slot", "QAction", "QActionGroup",
)

PYSIDE_VERSION: int | None = None


def _load_qt() -> dict:
    """Import a PySide binding and return the names this module re-exports."""
    global PYSIDE_VERSION
    try:
        from PySide2 import QtCore, QtGui, QtWidgets
        from PySide2.QtCore import Signal, Slot

        # PySide2: both live in QtWidgets
        from PySide2.QtWidgets import QAction, QActionGroup

        PYSIDE_VERSION = 2
    except ImportError:
        from PySide6 import QtCore, QtGui, QtWidgets
        from PySide6.QtCore import Signal, Slot

        # PySide6: both moved to QtGui
        from PySide6.QtGui import QAction, QActionGroup

        PYSIDE_VERSION = 6
    return {
        "QtCore": QtCore, "QtGui": QtGui, "QtWidgets": QtWidgets,
        "Signal": Signal, "Slot": Slot,
        "QAction": QAction, "QActionGroup": QActionGroup,
    }


def __getattr__(name: str):
    """Resolve the Qt names on first use (PEP 562).

    ``from control_me.compat import QtWidgets`` comes through here, so views
    are unaffected; ``from control_me.compat import is_maya`` never does, and
    so never imports Qt.
    """
    if name in _QT_NAMES:
        loaded = _load_qt()
        globals().update(loaded)
        return loaded[name]
    raise AttributeError("module {!r} has no attribute {!r}".format(__name__, name))


# ------------------------------------------------------------------
# Maya detection
# ------------------------------------------------------------------

MAYA_AVAILABLE = "maya.cmds" in sys.modules or "maya" in sys.modules


def is_maya() -> bool:
    """Return True when running inside a Maya session."""
    return MAYA_AVAILABLE


def ensure_maya_mock() -> None:
    """Inject lightweight mock stubs for Maya modules into sys.modules.

    Call this at the top of any test module that imports code referencing
    ``maya.cmds`` or ``maya.api.OpenMaya`` so the imports succeed outside
    of a live Maya session.  Has no effect if Maya is already present.

    Also mocks ``shiboken2``/``shiboken6`` — once any test in the process
    calls this, ``is_maya()`` stays True for every test collected after it
    (``sys.modules["maya"]`` isn't removed between test files), so
    ``control_me.views.maya_integration``'s ``is_maya()``-gated shiboken import
    must succeed too, not just the ``maya.*`` imports.
    """
    global MAYA_AVAILABLE

    if MAYA_AVAILABLE:
        return

    # Resolve the real Qt binding BEFORE the mocks go in. PySide imports
    # shiboken itself, so once sys.modules["shiboken6"] is a MagicMock any
    # later `import PySide6` picks up the mock and takes the interpreter down
    # -- a hard exit, no traceback. Qt used to be imported when this module
    # was, which put it safely ahead of this call; now that it loads on first
    # use, this is where that ordering has to be kept. Guarded, because a run
    # with no PySide installed is a supported one.
    try:
        _load_qt()
    except ImportError:
        pass

    from unittest.mock import MagicMock

    maya_mock = MagicMock()
    sys.modules.setdefault("maya", maya_mock)
    sys.modules.setdefault("maya.cmds", MagicMock())
    sys.modules.setdefault("maya.api", MagicMock())
    sys.modules.setdefault("maya.api.OpenMaya", MagicMock())
    sys.modules.setdefault("maya.OpenMayaUI", MagicMock())
    sys.modules.setdefault("maya.standalone", MagicMock())
    sys.modules.setdefault("shiboken2", MagicMock())
    sys.modules.setdefault("shiboken6", MagicMock())
    MAYA_AVAILABLE = True
