"""
Centralised logging for ControlMe.

Call ``setup()`` once at startup — ``control_me.launcher._show`` does it.
Then import ``log`` anywhere in the app:

    from control_me.logging_config import log
    log.info("something happened")

Log file location:  <user-data-dir>/logs/controlme.log
"""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler

from control_me.config import LOG_BACKUP_COUNT, LOG_CONSOLE_LEVEL, LOG_FILE_LEVEL, LOG_MAX_BYTES

# Marks the console handler as ours. Ownership has to be explicit: other
# tools attach StreamHandler subclasses to this same logger (pytest's
# caplog does, and so can Maya), and "is there any StreamHandler?" then
# answers yes for a handler we do not own.
CONSOLE_HANDLER_MARKER = "_controlme_console"

# Public logger — use this everywhere.
log = logging.getLogger("controlme")
# Do NOT propagate to the root logger. Maya attaches its own handler to root
# that prints everything to the Script Editor regardless of level, which would
# leak our DEBUG messages even though our own console handler is at INFO.
log.propagate = False


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

def setup(level: int = logging.DEBUG) -> str:
    """Initialise file + console handlers.

    Safe to call multiple times — re-evaluates the log path on every call so
    hot-reloads always write to the correct user-data directory.
    Returns the absolute path to the log file.
    """
    from control_me.paths import get_log_path
    log_file = get_log_path()

    # Close and remove any existing file handler pointing to the wrong path.
    for h in list(log.handlers):
        if isinstance(h, RotatingFileHandler):
            if os.path.normcase(h.baseFilename) != os.path.normcase(log_file):
                h.close()
                log.removeHandler(h)

    # If a correct file handler already exists, nothing more to do.
    if any(isinstance(h, RotatingFileHandler) for h in log.handlers):
        return log_file

    log.setLevel(level)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)-8s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Rotating file — configurable size and backup count.
    fh = RotatingFileHandler(
        log_file, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUP_COUNT, encoding="utf-8"
    )
    fh.setLevel(getattr(logging, LOG_FILE_LEVEL, logging.DEBUG))
    fh.setFormatter(fmt)
    log.addHandler(fh)

    # Console (INFO and above so Maya's Script Editor stays clean). Only our
    # own handler counts here — a foreign StreamHandler on this logger used
    # to satisfy this test, which left ControlMe running with no console
    # output at all whenever another tool got there first.
    if not any(getattr(h, CONSOLE_HANDLER_MARKER, False) for h in log.handlers):
        ch = logging.StreamHandler(sys.stdout)
        setattr(ch, CONSOLE_HANDLER_MARKER, True)
        ch.setLevel(getattr(logging, LOG_CONSOLE_LEVEL, logging.INFO))
        ch.setFormatter(fmt)
        log.addHandler(ch)

    # Catch unhandled exceptions and write them to the log before Qt can
    # silently swallow them or crash without a trace.
    _orig_excepthook = sys.excepthook

    def _excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            _orig_excepthook(exc_type, exc_value, exc_tb)
            return
        log.critical(
            "UNHANDLED EXCEPTION — this may have caused the tool to close",
            exc_info=(exc_type, exc_value, exc_tb),
        )
        # Also flush so the line is on disk even if the process dies next.
        for h in log.handlers:
            h.flush()
        _orig_excepthook(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook

    return log_file


# ---------------------------------------------------------------------------
# Runtime level
# ---------------------------------------------------------------------------

def set_debug(enabled: bool = True) -> None:
    """Turn DEBUG output on or off in the Script Editor, at runtime.

    Only the console handler moves. The file handler is already at DEBUG
    (``LOG_FILE_LEVEL``), so the log on disk always has the detail -- what a
    developer actually wants mid-session is to *see* it without opening the
    file, and what everyone else wants is a Script Editor that stays readable.

    This is the supported way to raise verbosity: it needs no config file, so
    it behaves the same on Maya 2022 (Python 3.7) as on 2025+.
    """
    for handler in log.handlers:
        if getattr(handler, CONSOLE_HANDLER_MARKER, False):
            handler.setLevel(logging.DEBUG if enabled else LOG_CONSOLE_LEVEL)
    log.info("Console log level set to %s", "DEBUG" if enabled else LOG_CONSOLE_LEVEL)


# ---------------------------------------------------------------------------
# Environment reporting
# ---------------------------------------------------------------------------

def _qt_binding() -> str:
    """Which Qt is actually loaded, and its version.

    Read out of ``sys.modules`` rather than imported: this module is imported
    long before any UI exists, and pulling in a GUI toolkit just to write a
    log line would be the tail wagging the dog.

    ``control_me.compat`` is consulted only if it is *already* imported, for
    the one case ``sys.modules`` cannot report: the headless stub, where no
    PySide is loaded at all and the tool is running on ``_qt_stub``. A log
    that just said "none loaded" there would look like a broken install.
    """
    for name in ("PySide6", "PySide2"):
        module = sys.modules.get(name)
        if module is not None:
            return "%s %s" % (name, getattr(module, "__version__", "unknown"))

    compat = sys.modules.get("control_me.compat")
    if compat is not None and getattr(compat, "PYSIDE_VERSION", None) == 0:
        return "headless test stub (no PySide)"
    return "none loaded"


def _maya_version() -> str:
    """Maya's own version string, or why it is unavailable.

    Guarded because most of this package is deliberately importable outside
    Maya -- that is what lets the suite run anywhere.
    """
    try:
        from maya import cmds
    except ImportError:
        return "not running inside Maya"
    try:
        return "%s (%s)" % (
            cmds.about(version=True), cmds.about(installedVersion=True)
        )
    except Exception as error:  # pragma: no cover — depends on the host
        return "unavailable (%s)" % error


def log_environment(log_file: str | None = None) -> None:
    """Record what the tool is running on, at startup.

    This is the block that makes a bug report from someone else's machine
    actionable: a problem that only happens on Maya 2022, or only under
    PySide2, is invisible without it, and asking afterwards rarely works.

    Called by ``launcher._show`` rather than by ``setup()``, deliberately.
    ``setup()`` is idempotent -- it returns early when the logger already has
    a handler on the right path, which is every hot reload after the first,
    since the handlers live on the process-wide ``logging`` logger and
    survive purging ``sys.modules``. Folded into ``setup()`` this banner
    would print once per Maya session and never again, so a log covering a
    reload-heavy session would describe an environment several reloads stale.
    """
    from control_me import __version__

    if log_file is None:
        from control_me.paths import get_log_path
        log_file = get_log_path()

    log.info("=" * 60)
    log.info("--- ControlMe %s starting ---", __version__)
    log.info("Python: %s", sys.version.replace("\n", " "))
    log.info("Qt binding: %s", _qt_binding())
    log.info("Maya: %s", _maya_version())
    log.info("Platform: %s", sys.platform)
    log.info("Log file: %s", log_file)


def log_shutdown() -> None:
    """Record that the tool closed cleanly.

    Its absence is the useful half: a log that just stops mid-session says
    Maya went down with ControlMe open, which is a different bug from one
    that reports an error and exits.
    """
    from control_me import __version__

    log.info("--- ControlMe %s closed ---", __version__)
