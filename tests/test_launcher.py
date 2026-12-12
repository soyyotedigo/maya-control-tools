"""Tests for control_me.launcher — no Maya required.

The Maya-facing steps (deleting the workspaceControl, showing the panel)
are patched out; what is worth pinning here is the path handling, the
module purge, and above all the ORDER of the reload steps — closing the
panel after purging the package is what crashes Maya outright.
"""
from __future__ import annotations

import sys
import types

import pytest

from control_me import launcher


def test_ensure_on_path_moves_an_existing_entry_to_the_front(monkeypatch):
    monkeypatch.setattr(sys, "path", ["/other", "/repo", "/more"])

    launcher._ensure_on_path("/repo")

    assert sys.path[0] == "/repo"
    assert sys.path.count("/repo") == 1


def test_ensure_on_path_ignores_none(monkeypatch):
    monkeypatch.setattr(sys, "path", ["/other"])

    launcher._ensure_on_path(None)

    assert sys.path == ["/other"]


def test_purge_package_drops_only_control_me_modules(monkeypatch):
    fake = {
        "control_me": types.ModuleType("control_me"),
        "control_me.views": types.ModuleType("control_me.views"),
        "control_me_other": types.ModuleType("control_me_other"),
        "unrelated": types.ModuleType("unrelated"),
    }
    monkeypatch.setattr(sys, "modules", dict(fake))

    purged = launcher._purge_package()

    assert set(purged) == {"control_me", "control_me.views"}
    # A package that merely starts with the same letters must survive.
    assert "control_me_other" in sys.modules
    assert "unrelated" in sys.modules


def test_close_panel_is_a_noop_without_maya(monkeypatch):
    monkeypatch.setitem(sys.modules, "maya.cmds", None)
    monkeypatch.delitem(sys.modules, "maya.cmds")

    def _no_maya(name, *args, **kwargs):
        if name == "maya.cmds":
            raise ImportError("no maya here")
        return original_import(name, *args, **kwargs)

    import builtins

    original_import = builtins.__import__
    monkeypatch.setattr(builtins, "__import__", _no_maya)

    assert launcher._close_panel() is False


def test_reload_closes_the_panel_before_purging(monkeypatch):
    """The ordering that keeps Maya alive.

    Purging first leaves Maya tearing down widgets whose classes are gone
    from sys.modules, which takes the application down rather than raising.
    """
    calls: list[str] = []

    monkeypatch.setattr(launcher, "_close_panel",
                        lambda: (calls.append("close"), True)[1])
    monkeypatch.setattr(launcher, "_purge_package",
                        lambda: (calls.append("purge"), [])[1])
    monkeypatch.setattr(launcher, "_ensure_on_path",
                        lambda d: calls.append("path"))

    fake_module = types.ModuleType("control_me.launcher")
    fake_module._show = lambda d, force_reload=False: (
        calls.append("show"), "9.9.9")[1]
    monkeypatch.setitem(sys.modules, "control_me.launcher", fake_module)

    version = launcher.reload("/repo")

    assert version == "9.9.9"
    assert calls == ["close", "path", "purge", "show"]
    assert calls.index("close") < calls.index("purge")


def test_package_dir_points_at_the_imported_package():
    """Which copy is running has to be answerable from inside the app.

    A module install, a repo clone and an older clone can all be
    importable at once; sys.path order decides the winner, so the panel
    has to be able to say where it came from.
    """
    from pathlib import Path as _Path

    reported = _Path(launcher.package_dir())

    assert reported.is_dir()
    assert (reported / "launcher.py").is_file()
    assert reported.name == "control_me"


def test_load_does_not_purge(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(launcher, "_ensure_on_path", lambda d: calls.append("path"))
    monkeypatch.setattr(launcher, "_purge_package",
                        lambda: pytest.fail("load() must not purge modules"))
    monkeypatch.setattr(launcher, "_show",
                        lambda d, force_reload=False: (calls.append("show"), "1.2.3")[1])

    assert launcher.load("/repo") == "1.2.3"
    assert calls == ["path", "show"]


def test_show_reports_the_environment_on_every_launch(monkeypatch):
    """The banner has to survive setup()'s early return, so _show calls
    log_environment itself -- see its docstring."""
    calls = []
    monkeypatch.setattr(
        "control_me.logging_config.setup", lambda *a, **k: "/tmp/controlme.log"
    )
    monkeypatch.setattr(
        "control_me.logging_config.log_environment",
        lambda *a, **k: calls.append("env"),
    )
    monkeypatch.setattr(
        "control_me.views.main_view.show_as_workspace_control", lambda **k: None
    )

    launcher._show()

    assert calls == ["env"]
