"""Load and reload the ControlMe panel.

The shelf buttons call into here rather than carrying the logic in their
own command string, so the behaviour lives in version control and can be
tested. The buttons keep only a small bootstrap that puts the install on
``sys.path`` — enough to still recover when a bad edit breaks the package
itself.
"""

from __future__ import annotations

import sys
from pathlib import Path

_PACKAGE = "control_me"


def _ensure_on_path(install_dir: str | None) -> None:
    """Put ``install_dir`` first on ``sys.path``.

    Moved to the front rather than merely appended: a second clone of this
    repo earlier on the path would otherwise win, and the panel would keep
    loading a different copy than the one being edited.
    """
    if not install_dir:
        return
    if install_dir in sys.path:
        sys.path.remove(install_dir)
    sys.path.insert(0, install_dir)


def _purge_package() -> list[str]:
    """Drop every ``control_me.*`` module so the next import re-reads disk.

    Safe to call from inside this module: a function that is already
    executing is bound in its own frame, so removing its module from
    ``sys.modules`` does not disturb the call in progress.
    """
    names = [
        name for name in list(sys.modules)
        if name == _PACKAGE or name.startswith(_PACKAGE + ".")
    ]
    for name in names:
        del sys.modules[name]
    return names


def _close_panel() -> bool:
    """Delete the workspaceControl, if Maya is running and it exists.

    Ordering matters: this has to happen BEFORE :func:`_purge_package`.
    Purging first leaves Maya destroying widgets whose classes are no
    longer importable, which takes the whole application down.
    """
    try:
        import maya.cmds as cmds
    except ImportError:
        return False

    from control_me.config import WORKSPACE_CONTROL_NAME

    if not cmds.workspaceControl(WORKSPACE_CONTROL_NAME, exists=True):
        return False
    # Through the view, which also makes the next populate wait until the
    # panel is really gone (Aztek destroys it a while after deleteUI).
    from control_me.views.maya_integration import delete_workspace_panel

    return delete_workspace_panel()


def package_dir() -> str:
    """Directory the imported ``control_me`` package was loaded from."""
    import control_me

    return str(Path(control_me.__file__).parent)


def _show(install_dir: str | None = None, force_reload: bool = False) -> str:
    """Configure logging and open the panel. Returns the running version.

    Logs where the package came from, because that is rarely obvious: a
    module install, a repo clone and an older clone can all be importable
    at once, and which one wins depends on sys.path order — so "why don't
    I see my changes?" is otherwise unanswerable from the UI.
    """
    from control_me.config import VERSION
    from control_me.logging_config import log, log_environment
    from control_me.logging_config import setup as setup_log
    from control_me.views.main_view import show_as_workspace_control

    setup_log()
    # After the view import above, so the Qt binding it selected is already
    # loaded and can be reported rather than guessed at.
    log_environment()
    log.info("ControlMe v%s loaded from %s", VERSION, package_dir())
    show_as_workspace_control(install_dir=install_dir, force_reload=force_reload)
    return "%s (%s)" % (VERSION, package_dir())


def load(install_dir: str | None = None) -> str:
    """Open the panel, reusing whatever is already imported."""
    _ensure_on_path(install_dir)
    return _show(install_dir)


def reload(install_dir: str | None = None) -> str:
    """Close the panel, re-read every module from disk, and open it again."""
    _close_panel()
    _ensure_on_path(install_dir)
    _purge_package()

    # Re-import rather than calling _show directly: this module was purged
    # too, and the fresh copy is the one carrying any edits made to it.
    from control_me.launcher import _show as fresh_show

    return fresh_show(install_dir, force_reload=True)
