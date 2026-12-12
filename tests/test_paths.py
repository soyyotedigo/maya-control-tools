"""Tests for control_me.paths — no Maya required."""

import os
import sys
import types

import pytest

from control_me import paths


@pytest.fixture(autouse=True)
def _no_maya_module(monkeypatch):
    """Ensure ``maya.cmds`` is not importable unless a test injects it.

    Setting ``None`` rather than deleting the entry matters: under mayapy the
    module is on disk, so a deleted entry would simply be re-imported. ``None``
    makes the import statement itself raise ImportError.
    """
    monkeypatch.setitem(sys.modules, "maya", None)
    monkeypatch.setitem(sys.modules, "maya.cmds", None)


def test_get_user_data_dir_uses_appdata_on_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path))

    result = paths.get_user_data_dir()

    assert result == str(tmp_path / "ControlMe")
    assert os.path.isdir(result)


def test_get_user_data_dir_falls_back_when_appdata_unset(tmp_path, monkeypatch):
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(tmp_path))

    result = paths.get_user_data_dir()

    assert result == str(tmp_path / "AppData" / "Roaming" / "ControlMe")


def test_get_user_data_dir_uses_application_support_on_macos(tmp_path, monkeypatch):
    monkeypatch.setattr(paths.sys, "platform", "darwin")
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(tmp_path))

    result = paths.get_user_data_dir()

    assert result == str(tmp_path / "Library" / "Application Support" / "ControlMe")


def test_get_user_data_dir_uses_xdg_config_home_on_linux(tmp_path, monkeypatch):
    monkeypatch.setattr(paths.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    result = paths.get_user_data_dir()

    assert result == str(tmp_path / "ControlMe")


def test_get_user_data_dir_falls_back_when_xdg_config_home_unset(tmp_path, monkeypatch):
    monkeypatch.setattr(paths.sys, "platform", "linux")
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(tmp_path))

    result = paths.get_user_data_dir()

    assert result == str(tmp_path / ".config" / "ControlMe")


# ---------------------------------------------------------------------------
# get_user_data_dir -- one-time migration of a pre-1.64.0 database
# ---------------------------------------------------------------------------

def _use_legacy_maya_dir(monkeypatch, legacy_maya_app_dir):
    """Point ``_legacy_user_data_dir()`` at a fake Maya userAppDir."""
    fake_cmds = types.SimpleNamespace(
        internalVar=lambda userAppDir: str(legacy_maya_app_dir)
    )
    fake_maya = types.ModuleType("maya")
    fake_maya.cmds = fake_cmds
    monkeypatch.setitem(sys.modules, "maya", fake_maya)
    monkeypatch.setitem(sys.modules, "maya.cmds", fake_cmds)


def test_get_user_data_dir_migrates_legacy_database_once(tmp_path, monkeypatch):
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "new"))
    legacy_dir = tmp_path / "legacy_maya" / "controlme"
    legacy_dir.mkdir(parents=True)
    (legacy_dir / "controlme.db").write_bytes(b"legacy shapes")
    _use_legacy_maya_dir(monkeypatch, tmp_path / "legacy_maya")

    result = paths.get_user_data_dir()

    new_db = os.path.join(result, "controlme.db")
    assert os.path.isfile(new_db)
    assert open(new_db, "rb").read() == b"legacy shapes"
    # The old copy is never touched or deleted.
    assert (legacy_dir / "controlme.db").read_bytes() == b"legacy shapes"


def test_get_user_data_dir_does_not_overwrite_an_existing_database(tmp_path, monkeypatch):
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "new"))
    new_controlme_dir = tmp_path / "new" / "ControlMe"
    new_controlme_dir.mkdir(parents=True)
    (new_controlme_dir / "controlme.db").write_bytes(b"already here")
    legacy_dir = tmp_path / "legacy_maya" / "controlme"
    legacy_dir.mkdir(parents=True)
    (legacy_dir / "controlme.db").write_bytes(b"legacy shapes")
    _use_legacy_maya_dir(monkeypatch, tmp_path / "legacy_maya")

    result = paths.get_user_data_dir()

    assert open(os.path.join(result, "controlme.db"), "rb").read() == b"already here"


def test_get_user_data_dir_no_op_when_no_legacy_database(tmp_path, monkeypatch):
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "new"))
    _use_legacy_maya_dir(monkeypatch, tmp_path / "legacy_maya")  # no db written

    result = paths.get_user_data_dir()

    assert not os.path.isfile(os.path.join(result, "controlme.db"))


def test_get_db_path_is_inside_user_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "get_user_data_dir", lambda: str(tmp_path))

    assert paths.get_db_path() == os.path.join(str(tmp_path), "controlme.db")


def test_get_log_path_is_inside_logs_subdir(tmp_path, monkeypatch):
    """The log lives alongside the database, under the same user data dir --
    ControlMe is single-user with no roaming-profile deployment, so a
    separate local/cache location buys nothing and is just one more folder
    to find."""
    monkeypatch.setattr(paths, "get_user_data_dir", lambda: str(tmp_path))

    result = paths.get_log_path()

    assert result == os.path.join(str(tmp_path), "logs", "controlme.log")
    assert os.path.isdir(os.path.join(str(tmp_path), "logs"))
