"""User-data directory for ControlMe — the shape database and the logs live
together, one folder.

Resolves to the OS's roaming/config location: %APPDATA%\\ControlMe (Windows),
~/Library/Application Support/ControlMe (macOS), $XDG_CONFIG_HOME/ControlMe
or ~/.config/ControlMe (Linux). ControlMe is a single-user tool with no
roaming-profile deployment to speak of, so the usual "roaming config vs.
local/regenerable cache" split (logs would go in %LOCALAPPDATA% instead)
buys nothing here and just means one more folder to find when someone needs
to send a log alongside their database — one folder for everything ControlMe
touches is the simpler, more useful choice for this tool.

Before 1.64.0, the database lived under Maya's own user-app directory
(``~/Documents/maya/controlme/``) instead — a Maya convention, not an OS
one. :func:`get_user_data_dir` migrates an existing database from that
location into the new one, once, the first time it resolves; it never
touches or deletes the old copy.
"""
import os
import shutil
import sys


def _legacy_user_data_dir() -> str:
    """The pre-1.64.0 location -- Maya's own user-app directory.

    Kept only so :func:`get_user_data_dir` can find a database to migrate;
    nothing else should resolve paths through this.
    """
    # ``maya.cmds`` can import while Maya itself is not initialised yet — a
    # mayapy process before standalone.initialize(), or a userSetup.py that
    # imports too early. The module exists but its commands do not, so an
    # importable cmds is not proof that internalVar() is callable.
    try:
        import maya.cmds as cmds

        return os.path.join(cmds.internalVar(userAppDir=True), "controlme")
    except (ImportError, AttributeError):
        return os.path.join(os.path.expanduser("~"), "maya", "controlme")


def get_user_data_dir() -> str:
    """Where the shape database and the logs both live.

    An existing ``controlme.db`` at the pre-1.64.0 location (Maya's own
    user-app directory) is copied in here once, the first time this
    resolves and the new location has none yet -- so updating ControlMe
    never drops a user's existing shape library. The old copy is left in
    place untouched; nothing is ever overwritten or deleted on its behalf.
    """
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.join(
            os.path.expanduser("~"), "AppData", "Roaming"
        )
    elif sys.platform == "darwin":
        base = os.path.join(
            os.path.expanduser("~"), "Library", "Application Support"
        )
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
            os.path.expanduser("~"), ".config"
        )
    path = os.path.join(base, "ControlMe")
    os.makedirs(path, exist_ok=True)

    new_db = os.path.join(path, "controlme.db")
    if not os.path.isfile(new_db):
        legacy_db = os.path.join(_legacy_user_data_dir(), "controlme.db")
        if os.path.isfile(legacy_db):
            try:
                shutil.copy2(legacy_db, new_db)
            except OSError:
                pass
    return path


def get_db_path() -> str:
    return os.path.join(get_user_data_dir(), "controlme.db")


def get_log_path() -> str:
    log_dir = os.path.join(get_user_data_dir(), "logs")
    os.makedirs(log_dir, exist_ok=True)
    return os.path.join(log_dir, "controlme.log")
