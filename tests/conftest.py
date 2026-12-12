from __future__ import annotations

import importlib.util
import logging
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

if sys.version_info < (3, 8):
    # Maya 2022 ships Python 3.7, whose unittest.mock calls have no .args or
    # .kwargs (added in 3.8). The suite reads them everywhere, so on 3.7 the
    # tests use the ``mock`` backport, which has them: the same library, newer.
    import unittest

    import mock

    sys.modules["unittest.mock"] = mock
    unittest.mock = mock  # type: ignore[attr-defined]

if os.name == "nt" and not os.environ.get("QT_QPA_FONTDIR"):
    # Qt's offscreen platform plugin ships with no bundled fallback font on
    # Windows (unlike Linux, where it finds fontconfig's system fonts) --
    # QFontDatabase().families() comes back empty, and every QPainter.
    # drawText() call silently draws nothing at all. Pointing it at the
    # real Windows Fonts folder fixed it in a standalone repro (0 families
    # -> 82). Only two tests actually assert on drawn text pixels
    # (_overlay_shape_tag's "SHAPE" tag in test_images_view.py), but this
    # runs for every test since drawText() failing silently -- no
    # exception, just a blank render -- is exactly the kind of bug that's
    # easy to miss until a screenshot looks wrong.
    _windows_fonts = r"C:\Windows\Fonts"
    if os.path.isdir(_windows_fonts):
        os.environ["QT_QPA_FONTDIR"] = _windows_fonts

try:
    _MAYA_STANDALONE_SPEC = importlib.util.find_spec("maya.standalone")
except ModuleNotFoundError:
    _MAYA_STANDALONE_SPEC = None

if _MAYA_STANDALONE_SPEC is None:
    collect_ignore = ["maya"]


@pytest.fixture(autouse=True)
def _caplog_sees_controlme(request):
    """Let ``caplog`` hear the ``controlme`` logger on every pytest.

    The logger does not propagate to root (see ``logging_config``), and only
    pytest 9 attaches caplog to non-propagating loggers by itself. Maya
    2022-2024 ship Python 3.7-3.10, whose newest pytest is 7 or 8, so under
    their mayapy every log assertion saw an empty ``caplog.text``.
    """
    if "caplog" not in request.fixturenames:
        yield
        return
    handler = request.getfixturevalue("caplog").handler
    logger = logging.getLogger("controlme")
    if handler in logger.handlers:
        yield
        return
    logger.addHandler(handler)
    try:
        yield
    finally:
        logger.removeHandler(handler)


@pytest.fixture(scope="session")
def qapp():
    from control_me.compat import QtWidgets

    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
        yield app
        _delete_leftover_widgets(app)
        return
    if not isinstance(app, QtWidgets.QApplication):
        # ``maya.standalone.initialize()`` builds a QGuiApplication, which
        # cannot host QWidgets — constructing one aborts the interpreter
        # instead of raising. A process can only ever have one application
        # object, so there is nothing to fall back to: skip instead of crash.
        pytest.skip(
            "Qt widget tests need a QApplication; this process already has a "
            "QGuiApplication (maya.standalone creates one)."
        )
    yield app


def _delete_leftover_widgets(app):
    """Delete the windows tests left behind while the application is alive.

    Left to interpreter shutdown, Aztek's aztekpy (2.2529, Linux) segfaulted
    destroying them after every test had passed -- exit code 139 on a green
    run. Deleting them here, through Qt's own event loop, ends it cleanly.
    """
    from control_me.compat import QtCore

    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    app.processEvents()
