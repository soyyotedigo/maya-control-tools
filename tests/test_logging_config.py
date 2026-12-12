"""Tests for control_me.logging_config — no Maya required.

``control_me.logging_config.log`` is a process-wide singleton logger, so every test
captures its handlers/level/sys.excepthook before running and restores
them afterward — otherwise a leftover file handler from one test would
leak into every other test (and the real app) for the rest of the
process.
"""
from __future__ import annotations

import logging
import sys
import types
from logging.handlers import RotatingFileHandler

import pytest

import control_me
from control_me import config
from control_me import logging_config as logging_config_module
from control_me.logging_config import log


@pytest.fixture(autouse=True)
def _isolate_logger_state():
    original_handlers = list(log.handlers)
    original_level = log.level
    original_excepthook = sys.excepthook

    yield

    for h in log.handlers:
        if h not in original_handlers:
            h.close()
    log.handlers = original_handlers
    log.setLevel(original_level)
    sys.excepthook = original_excepthook


def test_setup_creates_log_file_and_returns_its_path(tmp_path, monkeypatch):
    log_path = tmp_path / "controlme.log"
    monkeypatch.setattr("control_me.paths.get_log_path", lambda: str(log_path))

    result = logging_config_module.setup()

    assert result == str(log_path)
    assert log_path.exists()


def test_setup_adds_rotating_file_and_console_handlers(tmp_path, monkeypatch):
    log_path = tmp_path / "controlme.log"
    monkeypatch.setattr("control_me.paths.get_log_path", lambda: str(log_path))

    logging_config_module.setup()

    file_handlers = [h for h in log.handlers if isinstance(h, RotatingFileHandler)]
    # Match on ownership, not on type: pytest's own caplog handlers are
    # StreamHandler subclasses living on this same logger, so a type check
    # counts handlers the app never installed.
    console_handlers = [
        h for h in log.handlers
        if getattr(h, logging_config_module.CONSOLE_HANDLER_MARKER, False)
    ]
    assert len(file_handlers) == 1
    assert len(console_handlers) == 1
    assert file_handlers[0].level == logging.DEBUG
    assert console_handlers[0].level == logging.INFO


def test_setup_is_idempotent_for_the_same_path(tmp_path, monkeypatch):
    log_path = tmp_path / "controlme.log"
    monkeypatch.setattr("control_me.paths.get_log_path", lambda: str(log_path))

    logging_config_module.setup()
    handler_count_after_first = len(log.handlers)
    logging_config_module.setup()

    assert len(log.handlers) == handler_count_after_first


def test_setup_switches_file_handler_when_path_changes(tmp_path, monkeypatch):
    first_path = tmp_path / "first.log"
    second_path = tmp_path / "second.log"

    monkeypatch.setattr("control_me.paths.get_log_path", lambda: str(first_path))
    logging_config_module.setup()
    first_handlers = [h for h in log.handlers if isinstance(h, RotatingFileHandler)]
    assert len(first_handlers) == 1
    assert first_handlers[0].baseFilename == str(first_path)

    monkeypatch.setattr("control_me.paths.get_log_path", lambda: str(second_path))
    logging_config_module.setup()
    second_handlers = [h for h in log.handlers if isinstance(h, RotatingFileHandler)]

    assert len(second_handlers) == 1
    assert second_handlers[0].baseFilename == str(second_path)


def test_excepthook_logs_unhandled_exceptions(tmp_path, monkeypatch):
    log_path = tmp_path / "controlme.log"
    monkeypatch.setattr("control_me.paths.get_log_path", lambda: str(log_path))
    # Swap in a no-op "original" hook first, so setup()'s _orig_excepthook
    # capture (a fresh handler setup always re-wraps) doesn't also print a
    # traceback to stderr when our wrapper delegates to it.
    monkeypatch.setattr(sys, "excepthook", lambda *a: None)
    logging_config_module.setup()

    try:
        raise ValueError("boom")
    except ValueError:
        exc_type, exc_value, exc_tb = sys.exc_info()

    sys.excepthook(exc_type, exc_value, exc_tb)

    text = log_path.read_text(encoding="utf-8")
    assert "UNHANDLED EXCEPTION" in text
    assert "ValueError: boom" in text


# ---------------------------------------------------------------------------
# set_debug
# ---------------------------------------------------------------------------

def _console_handler():
    return next(
        h for h in log.handlers
        if getattr(h, logging_config_module.CONSOLE_HANDLER_MARKER, False)
    )


def test_set_debug_lowers_only_the_console_handler(tmp_path, monkeypatch):
    """The file handler is already at DEBUG, so it has nothing to gain and
    would only churn. What set_debug buys is *seeing* the detail in the
    Script Editor without opening the file."""
    monkeypatch.setattr(
        "control_me.paths.get_log_path", lambda: str(tmp_path / "controlme.log")
    )
    logging_config_module.setup()
    file_handler = next(h for h in log.handlers if isinstance(h, RotatingFileHandler))

    logging_config_module.set_debug(True)

    assert _console_handler().level == logging.DEBUG
    assert file_handler.level == logging.DEBUG  # unchanged


def test_set_debug_false_restores_the_configured_console_level(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "control_me.paths.get_log_path", lambda: str(tmp_path / "controlme.log")
    )
    logging_config_module.setup()

    logging_config_module.set_debug(True)
    logging_config_module.set_debug(False)

    assert _console_handler().level == getattr(logging, config.LOG_CONSOLE_LEVEL)


# ---------------------------------------------------------------------------
# Environment reporting
# ---------------------------------------------------------------------------

def test_log_environment_records_what_a_bug_report_needs(tmp_path, monkeypatch):
    """Version, Python, Qt binding and Maya version are the four facts that
    make someone else's report actionable; asking for them afterwards
    rarely works."""
    log_path = tmp_path / "controlme.log"
    monkeypatch.setattr("control_me.paths.get_log_path", lambda: str(log_path))

    logging_config_module.setup()
    logging_config_module.log_environment()

    text = log_path.read_text(encoding="utf-8")
    assert f"ControlMe {control_me.__version__} starting" in text
    assert "Python:" in text
    assert "Qt binding:" in text
    assert "Maya:" in text
    assert str(log_path) in text


def test_qt_binding_reports_the_headless_stub_rather_than_nothing(monkeypatch):
    """With no PySide loaded the tool is running on control_me._qt_stub, not
    on a broken install -- a bare "none loaded" would read as the latter."""
    monkeypatch.delitem(sys.modules, "PySide6", raising=False)
    monkeypatch.delitem(sys.modules, "PySide2", raising=False)
    fake_compat = types.SimpleNamespace(PYSIDE_VERSION=0)
    monkeypatch.setitem(sys.modules, "control_me.compat", fake_compat)

    assert "stub" in logging_config_module._qt_binding()


def test_qt_binding_names_the_loaded_pyside(monkeypatch):
    monkeypatch.delitem(sys.modules, "PySide2", raising=False)
    monkeypatch.setitem(
        sys.modules, "PySide6", types.SimpleNamespace(__version__="6.5.3")
    )

    assert logging_config_module._qt_binding() == "PySide6 6.5.3"


def test_maya_version_says_so_when_not_in_maya(monkeypatch):
    # None blocks the import; deleting the entry would just re-import the
    # real maya under mayapy.
    monkeypatch.setitem(sys.modules, "maya", None)
    monkeypatch.delitem(sys.modules, "maya.cmds", raising=False)

    assert logging_config_module._maya_version() == "not running inside Maya"


def test_log_shutdown_writes_the_closing_banner(tmp_path, monkeypatch):
    log_path = tmp_path / "controlme.log"
    monkeypatch.setattr("control_me.paths.get_log_path", lambda: str(log_path))
    logging_config_module.setup()

    logging_config_module.log_shutdown()

    assert f"ControlMe {control_me.__version__} closed" in log_path.read_text(
        encoding="utf-8"
    )


def test_log_environment_still_reports_after_setup_returns_early(tmp_path, monkeypatch):
    """setup() is idempotent -- on every hot reload after the first it finds
    a handler already on the right path and returns before logging anything.
    The handlers live on the process-wide logging logger and survive purging
    sys.modules, so folding the banner into setup() printed it once per Maya
    session and never again: a reload-heavy session's log then described an
    environment several reloads stale."""
    log_path = tmp_path / "controlme.log"
    monkeypatch.setattr("control_me.paths.get_log_path", lambda: str(log_path))

    logging_config_module.setup()
    logging_config_module.log_environment()
    logging_config_module.setup()      # early-returns
    logging_config_module.log_environment()

    banners = log_path.read_text(encoding="utf-8").count(
        f"ControlMe {control_me.__version__} starting"
    )
    assert banners == 2
