"""Tests for ``module/installer.py`` — the shared installer helpers."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Make ``module.installer`` importable when running pytest from the repo root.
_REPO = Path(__file__).resolve().parent.parent
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from module import installer


@pytest.fixture(autouse=True)
def _outside_maya(monkeypatch):
    """Run every test as a shell install unless it says otherwise: under
    mayapy (CI's Maya jobs) the real maya.cmds would answer with the CI
    Maya's own folder and override each test's MAYA_APP_DIR."""
    monkeypatch.delitem(sys.modules, "maya.cmds", raising=False)

# ---------------------------------------------------------------------------
# maya_app_dir + modules_dir
# ---------------------------------------------------------------------------

def test_maya_app_dir_honors_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    assert installer.maya_app_dir() == str(tmp_path)


def test_maya_app_dir_default_per_platform(monkeypatch):
    monkeypatch.delenv("MAYA_APP_DIR", raising=False)
    result = installer.maya_app_dir()
    if sys.platform == "win32":
        assert result.endswith(os.path.join("Documents", "maya"))
    else:
        assert result.endswith("maya")


def test_modules_dir_composes_path(monkeypatch, tmp_path):
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    assert installer.modules_dir("2025") == str(tmp_path / "2025" / "modules")


def test_global_modules_dir_is_version_independent(monkeypatch, tmp_path):
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    assert installer.global_modules_dir() == str(tmp_path / "modules")


def _running_inside(monkeypatch, internal_var):
    """Pretend the installer runs inside a Maya whose ``internalVar`` is given."""
    import types

    monkeypatch.setitem(sys.modules, "maya.cmds",
                        types.SimpleNamespace(internalVar=internal_var))


def test_inside_a_maya_based_app_the_install_goes_where_that_app_reads_modules(
        monkeypatch, tmp_path):
    """Reproduced in Aztek (a Maya 2025-based app): Python's environment said
    ``Documents/maya`` while Aztek reads ``Documents/aztek``, so the module
    was written where Aztek never looks and the install silently did nothing."""
    host = tmp_path / "aztek"
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path / "maya"))
    _running_inside(monkeypatch, lambda userAppDir: host.as_posix() + "/")

    assert installer.global_modules_dir() == str(host / "modules")
    assert installer.modules_dir("2025") == str(host / "2025" / "modules")


def test_outside_maya_the_environment_still_decides(monkeypatch, tmp_path):
    monkeypatch.delitem(sys.modules, "maya.cmds", raising=False)
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    assert installer.maya_app_dir() == str(tmp_path)


@pytest.mark.parametrize("internal_var", [
    lambda userAppDir: (_ for _ in ()).throw(RuntimeError("not initialized")),
    lambda userAppDir: "",
    lambda userAppDir: None,
], ids=["raises", "empty", "not-a-string"])
def test_a_maya_that_cannot_answer_falls_back_to_the_environment(
        monkeypatch, tmp_path, internal_var):
    """mayapy before maya.standalone.initialize(), or a test's fake cmds."""
    _running_inside(monkeypatch, internal_var)
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    assert installer.maya_app_dir() == str(tmp_path)


# ---------------------------------------------------------------------------
# remove_controlme_from / purge_per_version_installs
# ---------------------------------------------------------------------------

def _seed_install(modules: Path) -> None:
    """Create a ControlMe folder + .mod file under a modules dir."""
    (modules / "ControlMe").mkdir(parents=True)
    (modules / "ControlMe" / "marker.txt").write_text("x", encoding="utf-8")
    (modules / "ControlMe.mod").write_text("+ ControlMe 1.0.0 ...", encoding="utf-8")


def test_remove_controlme_from_reports_and_removes(tmp_path):
    modules = tmp_path / "modules"
    _seed_install(modules)

    assert installer.remove_controlme_from(str(modules)) is True
    assert not (modules / "ControlMe").exists()
    assert not (modules / "ControlMe.mod").exists()


def test_remove_controlme_from_false_when_clean(tmp_path):
    modules = tmp_path / "modules"
    modules.mkdir()
    assert installer.remove_controlme_from(str(modules)) is False


def test_purge_per_version_installs(monkeypatch, tmp_path):
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    _seed_install(tmp_path / "2024" / "modules")
    _seed_install(tmp_path / "2025" / "modules")
    (tmp_path / "2023").mkdir()  # version with no install — must be skipped

    removed = installer.purge_per_version_installs()

    assert removed == [
        str(tmp_path / "2024" / "modules"),
        str(tmp_path / "2025" / "modules"),
    ]
    assert not (tmp_path / "2024" / "modules" / "ControlMe").exists()
    assert not (tmp_path / "2025" / "modules" / "ControlMe.mod").exists()


# ---------------------------------------------------------------------------
# clean_legacy_usersetup
# ---------------------------------------------------------------------------

def test_clean_legacy_usersetup_removes_the_marked_line(monkeypatch, tmp_path):
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    usersetup = scripts / "userSetup.py"
    usersetup.write_text(
        "import sys\n"
        "sys.path.insert(0, '/old/controlme')  # ControlMe\n"
        "print('keep me')\n",
        encoding="utf-8",
    )

    assert installer.clean_legacy_usersetup() is True

    content = usersetup.read_text(encoding="utf-8")
    assert "ControlMe" not in content
    assert "print('keep me')" in content


def test_clean_legacy_usersetup_false_when_no_marker(monkeypatch, tmp_path):
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "userSetup.py").write_text("print('nothing to do with us')\n", encoding="utf-8")

    assert installer.clean_legacy_usersetup() is False


def test_clean_legacy_usersetup_false_when_file_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    assert installer.clean_legacy_usersetup() is False


# ---------------------------------------------------------------------------
# find_maya_versions
# ---------------------------------------------------------------------------

def test_find_maya_versions_filters_and_sorts(monkeypatch, tmp_path):
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    (tmp_path / "2024").mkdir()
    (tmp_path / "2025").mkdir()
    (tmp_path / "2023").mkdir()
    (tmp_path / "projects").mkdir()       # non-year folder — must be ignored
    (tmp_path / "2025-beta").mkdir()      # not a 4-digit year — must be ignored
    (tmp_path / "2025.txt").write_text("")  # file, not folder

    assert installer.find_maya_versions() == ["2023", "2024", "2025"]


def test_find_maya_versions_empty_when_dir_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path / "does-not-exist"))
    assert installer.find_maya_versions() == []


# ---------------------------------------------------------------------------
# read_app_version
# ---------------------------------------------------------------------------

def test_read_app_version_reads_the_package_dunder(tmp_path):
    (tmp_path / "control_me").mkdir()
    (tmp_path / "control_me" / "__init__.py").write_text(
        '"""doc."""\n__version__ = "9.9.9"\n__author__ = "Someone"\n',
        encoding="utf-8",
    )
    assert installer.read_app_version(str(tmp_path)) == "9.9.9"


def test_read_app_version_raises_when_the_package_is_missing(tmp_path):
    """It used to return "0.0.0" here -- on any Maya < 2025 there was no TOML
    parser, so *every* install took that path and produced a payload
    directory literally named 0.0.0 with a .mod pointing at it. Callers feed
    this straight into an install path, so refusing is the only safe answer."""
    with pytest.raises(RuntimeError):
        installer.read_app_version(str(tmp_path))


def test_read_app_version_raises_when_no_version_literal(tmp_path):
    (tmp_path / "control_me").mkdir()
    (tmp_path / "control_me" / "__init__.py").write_text(
        '"""no version here."""\n', encoding="utf-8"
    )
    with pytest.raises(RuntimeError):
        installer.read_app_version(str(tmp_path))


# ---------------------------------------------------------------------------
# copy_package
# ---------------------------------------------------------------------------

def _make_fake_src(root: Path) -> Path:
    """Build a minimal repo layout in ``root`` that copy_package expects."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "control_me").mkdir()
    (root / "control_me" / "__init__.py").write_text(
        '__version__ = "1.2.3"\n', encoding="utf-8"
    )
    (root / "control_me" / "resources" / "icons").mkdir(parents=True)
    (root / "control_me" / "resources" / "icons" / "controls_tool.png").write_bytes(b"\x89PNG\r\n")
    return root


def test_copy_package_produces_expected_layout(tmp_path):
    src = _make_fake_src(tmp_path / "src")
    dst = tmp_path / "install" / "ControlMe"

    installer.copy_package(str(src), str(dst))

    assert (dst / "scripts" / "control_me" / "__init__.py").is_file()


def test_copy_package_is_idempotent(tmp_path):
    src = _make_fake_src(tmp_path / "src")
    dst = tmp_path / "install" / "ControlMe"
    installer.copy_package(str(src), str(dst))
    installer.copy_package(str(src), str(dst))  # second run must not raise
    assert (dst / "scripts" / "control_me" / "__init__.py").is_file()


# ---------------------------------------------------------------------------
# write_mod_file
# ---------------------------------------------------------------------------

def test_write_mod_file_substitutes_placeholders(tmp_path):
    install_dir = tmp_path / "modules" / "ControlMe"
    install_dir.mkdir(parents=True)
    modules = tmp_path / "modules"

    mod_path = installer.write_mod_file(str(install_dir), str(modules), "1.2.3")

    content = Path(mod_path).read_text(encoding="utf-8")
    assert "<INSTALL_DIR>" not in content
    assert "<VERSION>" not in content
    assert "1.2.3" in content
    # Maya prefers forward-slash paths in .mod files.
    assert str(install_dir).replace("\\", "/") in content


def test_write_mod_file_creates_modules_dir(tmp_path):
    install_dir = tmp_path / "ControlMe"
    modules = tmp_path / "freshly-made" / "modules"
    # modules dir does not exist yet — write_mod_file must create it.
    installer.write_mod_file(str(install_dir), str(modules), "1.0.0")
    assert (modules / "ControlMe.mod").is_file()


# ---------------------------------------------------------------------------
# remove_module — idempotency
# ---------------------------------------------------------------------------

def test_remove_module_removes_files(tmp_path):
    install_dir = tmp_path / "ControlMe"
    install_dir.mkdir()
    (install_dir / "marker.txt").write_text("x", encoding="utf-8")
    mod_file = tmp_path / "ControlMe.mod"
    mod_file.write_text("+ ControlMe 1.0.0 ...", encoding="utf-8")

    installer.remove_module(str(install_dir), str(mod_file))

    assert not install_dir.exists()
    assert not mod_file.exists()


def test_remove_module_is_idempotent(tmp_path):
    install_dir = tmp_path / "ControlMe"
    mod_file = tmp_path / "ControlMe.mod"
    # Neither exists — call must not raise.
    installer.remove_module(str(install_dir), str(mod_file))


# ---------------------------------------------------------------------------
# Real .mod template — guards against accidental edits to module/ControlMe.mod
# ---------------------------------------------------------------------------

def test_real_mod_template_substitutes_correctly(tmp_path):
    """Substitution against the real template must preserve all the
    directive Maya needs."""
    install_dir = tmp_path / "ControlMe"
    install_dir.mkdir()
    modules = tmp_path / "modules"

    mod_path = installer.write_mod_file(str(install_dir), str(modules), "7.7.7")
    content = Path(mod_path).read_text(encoding="utf-8")

    assert content.startswith("+ ControlMe 7.7.7 ")
    # The .mod is one line. PYTHONPATH went when the package moved under
    # scripts/, which Maya adds by itself; `scripts:` went with the module's
    # userSetup.py; XBMLANGPATH went when the shelf button stopped using an
    # icon from the payload. Each was a directive restating something Maya
    # already did, or serving something that no longer exists.
    assert "PYTHONPATH" not in content
    assert "scripts:" not in content
    assert "XBMLANGPATH" not in content


# ---------------------------------------------------------------------------
# install.install_from_shell() — end-to-end orchestration test
# ---------------------------------------------------------------------------

def test_shell_install_is_global_by_default(monkeypatch, tmp_path):
    """install_from_shell always targets the global modules dir -- there is
    no per-Maya-version install target any more."""
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    src = _make_fake_src(tmp_path / "src")

    import install_control_me as install
    install.install_from_shell(src_dir=str(src))

    modules = tmp_path / "modules"
    install_dir = modules / "ControlMe" / "1.2.3"
    assert (install_dir / "scripts" / "control_me" / "__init__.py").is_file()
    assert (modules / "ControlMe.mod").is_file()


def test_a_global_install_stops_rather_than_deleting_per_version_ones(
    monkeypatch, tmp_path, capsys
):
    """It used to remove them silently.

    Two .mod files means Maya loads two ControlMe modules and which one wins
    is down to path order -- a version confusion nobody can see, which is why
    the purge existed. But removing somebody's other install is not a thing
    to do on their behalf without saying so, and in a studio that per-version
    copy may be pinned for a show that has not migrated yet. So it names them
    and stops.
    """
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    _seed_install(tmp_path / "2025" / "modules")
    src = _make_fake_src(tmp_path / "src")

    import install_control_me as install
    with pytest.raises(SystemExit, match="Refusing to install globally"):
        install.install_from_shell(src_dir=str(src))

    # Named, and still there.
    assert "2025" in capsys.readouterr().out
    assert (tmp_path / "2025" / "modules" / "ControlMe").exists()
    assert not (tmp_path / "modules" / "ControlMe.mod").exists()


def test_purge_removes_them_only_when_asked(monkeypatch, tmp_path):
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    _seed_install(tmp_path / "2025" / "modules")
    src = _make_fake_src(tmp_path / "src")

    import install_control_me as install
    install.install_from_shell(src_dir=str(src), purge=True)

    assert not (tmp_path / "2025" / "modules" / "ControlMe").exists()
    assert not (tmp_path / "2025" / "modules" / "ControlMe.mod").exists()
    assert (tmp_path / "modules" / "ControlMe.mod").is_file()


def test_dry_run_with_purge_removes_nothing(monkeypatch, tmp_path, capsys):
    """--dry-run promises "nothing was written"; combined with --purge it
    used to delete the per-version installs first and then say so anyway."""
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    _seed_install(tmp_path / "2025" / "modules")
    src = _make_fake_src(tmp_path / "src")

    import install_control_me as install
    install.install_from_shell(src_dir=str(src), purge=True, dry_run=True)

    assert (tmp_path / "2025" / "modules" / "ControlMe").exists()
    assert (tmp_path / "2025" / "modules" / "ControlMe.mod").exists()
    out = capsys.readouterr().out
    assert "Would remove" in out
    assert "nothing was written" in out


def test_installer_script_defers_annotation_evaluation():
    """Maya 2022 ships Python 3.7, where a module-level ``dict[str, str]``
    annotation raises at import time unless annotations are deferred."""
    import ast

    source = (Path(__file__).resolve().parent.parent
              / "install_control_me.py").read_text(encoding="utf-8")
    futures = [
        alias.name
        for node in ast.parse(source).body
        if isinstance(node, ast.ImportFrom) and node.module == "__future__"
        for alias in node.names
    ]
    assert "annotations" in futures


def test_per_version_installs_only_looks(monkeypatch, tmp_path):
    """The detecting half, separate from the removing half: a caller that
    wants to warn should not have to call something that deletes to find
    out."""
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    _seed_install(tmp_path / "2025" / "modules")

    found = installer.per_version_installs()

    assert [str(tmp_path / "2025" / "modules")] == found
    assert (tmp_path / "2025" / "modules" / "ControlMe").exists()


# ---------------------------------------------------------------------------
# Versioned payloads — install_payload / installed_versions / active_version
# ---------------------------------------------------------------------------

def test_payload_dir_is_nested_under_the_version(tmp_path):
    modules = tmp_path / "modules"
    assert installer.payload_dir(str(modules), "1.2.3") == str(
        modules / "ControlMe" / "1.2.3"
    )


def _src_for(tmp_path, version, name=None):
    """A fake source tree whose package declares *version*.

    It has to match: `install_payload` validates the staged copy before
    swapping it in, and a source claiming a different version is exactly the
    "finished but wrong" case that check exists for.
    """
    src = _make_fake_src(tmp_path / (name or "src-{0}".format(version)))
    (src / "control_me" / "__init__.py").write_text(
        '__version__ = "{0}"\n'.format(version), encoding="utf-8"
    )
    return src


def test_install_payload_puts_versions_side_by_side(tmp_path):
    src_v1 = _src_for(tmp_path, "1.0.0", "src1")
    modules = tmp_path / "modules"

    installer.install_payload(str(src_v1), str(modules), "1.0.0")

    src_v2 = _src_for(tmp_path, "2.0.0", "src2")
    (src_v2 / "control_me" / "marker_v2.txt").write_text("x", encoding="utf-8")
    installer.install_payload(str(src_v2), str(modules), "2.0.0")

    # Both payloads exist, untouched by installing the other one.
    assert (modules / "ControlMe" / "1.0.0" / "scripts" / "control_me" / "__init__.py").is_file()
    assert (modules / "ControlMe" / "2.0.0" / "scripts" / "control_me" / "marker_v2.txt").is_file()
    assert installer.installed_versions(str(modules)) == ["1.0.0", "2.0.0"]


def test_install_payload_reinstalling_same_version_replaces_it(tmp_path):
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"
    installer.install_payload(str(src), str(modules), "1.0.0")
    stale = modules / "ControlMe" / "1.0.0" / "stale_file.txt"
    stale.write_text("leftover from a previous partial copy", encoding="utf-8")

    installer.install_payload(str(src), str(modules), "1.0.0")

    # The fresh copy is staged elsewhere and swapped in whole, so a stale
    # file from a previous partial copy of the SAME version cannot survive --
    # and, unlike the old rmtree-then-copy, the live payload is not destroyed
    # before the replacement exists.
    assert not stale.exists()
    assert (modules / "ControlMe" / "1.0.0" / "scripts" / "control_me" / "__init__.py").is_file()


def test_active_version_reads_the_mod_file(tmp_path):
    modules = tmp_path / "modules"
    src = _make_fake_src(tmp_path / "src")
    install_dir = installer.install_payload(str(src), str(modules), "1.2.3")
    installer.write_mod_file(install_dir, str(modules), "1.2.3")

    assert installer.active_version(str(modules)) == "1.2.3"


def test_active_version_none_when_not_installed(tmp_path):
    assert installer.active_version(str(tmp_path / "modules")) is None


def test_a_failed_install_leaves_the_previous_version_active(monkeypatch, tmp_path):
    """The core safety property: write_mod_file only ever runs after
    install_payload has fully succeeded, so a failed or partial install
    of a NEW version never moves the .mod pointer away from whatever was
    already working."""
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    modules = tmp_path / "modules"
    src_v1 = _make_fake_src(tmp_path / "src1")
    (src_v1 / "control_me" / "__init__.py").write_text(
        '__version__ = "1.0.0"\n', encoding="utf-8"
    )

    import install_control_me as install
    install.install_from_shell(src_dir=str(src_v1))

    assert installer.active_version(str(modules)) == "1.0.0"

    src_v2 = _make_fake_src(tmp_path / "src2")
    (src_v2 / "control_me" / "__init__.py").write_text(
        '__version__ = "2.0.0"\n', encoding="utf-8"
    )

    def _broken_copy2(*_args, **_kwargs):
        raise OSError("disk full (simulated)")

    monkeypatch.setattr(installer.shutil, "copy2", _broken_copy2)

    with pytest.raises(OSError):
        install.install_from_shell(src_dir=str(src_v2))

    # The .mod file still points at 1.0.0 -- ControlMe keeps loading the
    # version that was working before the failed update.
    assert installer.active_version(str(modules)) == "1.0.0"
    assert (modules / "ControlMe" / "1.0.0" / "scripts" / "control_me" / "__init__.py").is_file()


# ---------------------------------------------------------------------------
# check_compatibility — refuse before copying
# ---------------------------------------------------------------------------

def test_maya_2021_and_older_are_refused():
    """Maya 2021 and below ship Python 2. Refusing here means the machine is
    left untouched; the alternative is an install that lands and then fails
    to import on the next Maya start, with nothing to connect it to."""
    problem = installer.check_compatibility(2021, 3, True)
    assert problem and "2022 or newer" in problem


def test_a_newer_maya_than_we_have_tested_is_allowed():
    """The opposite of rig-picker's table, deliberately. ControlMe uses only
    bundled Python, PySide and maya.cmds, so a release we have not seen is
    far likelier to work than not -- refusing it would block the tool on
    release day for no evidence."""
    assert installer.support_state(2027) == "expected"
    assert installer.check_compatibility(2027, 3, True) is None


def test_python_2_and_a_missing_qt_binding_are_each_refused():
    assert "Python 3" in installer.check_compatibility(2026, 2, True)
    assert "PySide" in installer.check_compatibility(2026, 3, False)


def test_a_tested_maya_with_python_3_and_qt_passes():
    assert installer.check_compatibility(2026, 3, True) is None


# ---------------------------------------------------------------------------
# validate_payload — catch the copy that finished and is still wrong
# ---------------------------------------------------------------------------

def _install_fake(tmp_path, version="1.2.3"):
    src = _make_fake_src(tmp_path / "src")
    (src / "control_me" / "__init__.py").write_text(
        f'__version__ = "{version}"\n', encoding="utf-8"
    )
    modules = tmp_path / "modules"
    modules.mkdir(exist_ok=True)
    installer.install_payload(str(src), str(modules), version)
    return modules


def test_validate_payload_accepts_a_good_install(tmp_path):
    modules = _install_fake(tmp_path)
    assert installer.validate_payload(str(modules), "1.2.3") is None


def test_validate_payload_rejects_a_missing_package(tmp_path):
    modules = tmp_path / "modules"
    (modules / "ControlMe" / "9.9.9").mkdir(parents=True)

    problem = installer.validate_payload(str(modules), "9.9.9")

    assert problem and "No control_me package" in problem


def test_validate_payload_rejects_a_payload_from_another_version(tmp_path):
    """install_payload's ordering already stops a half-finished copy being
    pointed at. This is the other case: a copy that completed and is still
    wrong -- the directory says 1.2.3, the package inside says otherwise."""
    modules = _install_fake(tmp_path)
    installed_init = Path(
        installer.package_dir(str(modules), "1.2.3")
    ) / "__init__.py"
    installed_init.write_text('__version__ = "9.9.9"\n', encoding="utf-8")

    problem = installer.validate_payload(str(modules), "1.2.3")

    assert problem and "__version__ does not match" in problem


# ---------------------------------------------------------------------------
# activate — the rollback path
# ---------------------------------------------------------------------------

def test_activate_points_the_mod_file_at_the_given_version(tmp_path):
    modules = _install_fake(tmp_path)

    installer.activate(str(modules), "1.2.3")

    assert installer.active_version(str(modules)) == "1.2.3"


def test_activate_switches_back_to_an_older_installed_version(tmp_path):
    """Rollback in one call: both payloads stay on disk side by side, so
    returning to the previous version never needs a reinstall."""
    src = _make_fake_src(tmp_path / "src")
    modules = tmp_path / "modules"
    modules.mkdir()
    for version in ("1.0.0", "2.0.0"):
        (src / "control_me" / "__init__.py").write_text(
            f'__version__ = "{version}"\n', encoding="utf-8"
        )
        installer.install_payload(str(src), str(modules), version)
        installer.activate(str(modules), version)
    assert installer.active_version(str(modules)) == "2.0.0"

    installer.activate(str(modules), "1.0.0")

    assert installer.active_version(str(modules)) == "1.0.0"
    assert installer.installed_versions(str(modules)) == ["1.0.0", "2.0.0"]


def test_activate_refuses_a_payload_that_does_not_validate(tmp_path):
    """The point of validating first: a bad copy must never become the
    version Maya loads, and the working .mod must be left alone."""
    modules = _install_fake(tmp_path)
    installer.activate(str(modules), "1.2.3")
    (Path(installer.package_dir(str(modules), "1.2.3")) / "__init__.py").unlink()

    with pytest.raises(installer.InstallError, match="Refusing to activate"):
        installer.activate(str(modules), "1.2.3")

    assert installer.active_version(str(modules)) == "1.2.3"  # untouched


def test_activate_will_not_overwrite_another_tools_mod_file(tmp_path):
    modules = _install_fake(tmp_path)
    (modules / "ControlMe.mod").write_text(
        "+ SomeOtherTool 1.0 /somewhere/else\n", encoding="utf-8"
    )

    with pytest.raises(installer.InstallError, match="not written by ControlMe"):
        installer.activate(str(modules), "1.2.3")

    assert "SomeOtherTool" in (modules / "ControlMe.mod").read_text(encoding="utf-8")


def test_the_payload_ships_nothing_maya_runs_at_startup(tmp_path):
    """The whole methodology in one assertion.

    The payload used to carry a ``scripts/userSetup.py`` that Maya executed
    on every launch, to keep the shelf button repaired. It is gone: the .mod
    file puts the package on the path and that is where the intrusion ends,
    so nothing of this tool's runs until someone opens it. A userSetup.py
    reappearing in an install would undo that quietly -- Maya would simply
    start executing it, with nothing failing to say so.
    """
    src = _make_fake_src(tmp_path / "src")
    dst = tmp_path / "install" / "ControlMe"

    installer.copy_package(str(src), str(dst))

    assert list(dst.rglob("userSetup.py")) == []


# ---------------------------------------------------------------------------
# install_payload — staging: a failed copy must not destroy the live install
# ---------------------------------------------------------------------------

def test_a_failed_reinstall_leaves_the_working_version_intact(tmp_path, monkeypatch):
    """The bug this staging exists for.

    `install_payload` used to rmtree the target and copy over it, which
    destroyed the running install BEFORE the replacement existed. A copy that
    died halfway left the .mod file pointing at an empty directory and Maya
    stopped loading the tool -- and reinstalling the active version is the
    most common thing anyone does while developing, so it was also the most
    likely moment to hit it.
    """
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"
    installer.install_payload(str(src), str(modules), "1.0.0")
    installer.activate(str(modules), "1.0.0")
    live = Path(installer.package_dir(str(modules), "1.0.0")) / "__init__.py"
    assert live.is_file()

    def explode(*_a, **_kw):
        raise OSError("disk full, halfway through")

    monkeypatch.setattr(installer, "copy_package", explode)
    with pytest.raises(OSError):
        installer.install_payload(str(src), str(modules), "1.0.0")

    # Still installed, still active, still loadable.
    assert live.is_file()
    assert installer.active_version(str(modules)) == "1.0.0"
    assert installer.validate_payload(str(modules), "1.0.0") is None


def test_a_payload_that_fails_validation_is_never_swapped_in(tmp_path):
    """Staged, checked, and discarded -- the live version never moves."""
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"
    installer.install_payload(str(src), str(modules), "1.0.0")

    # A source claiming a version it is not: the "finished but wrong" case.
    lying = _src_for(tmp_path, "1.0.0", "lying")
    (lying / "control_me" / "__init__.py").write_text(
        '__version__ = "9.9.9"\n', encoding="utf-8"
    )

    with pytest.raises(installer.InstallError, match="Refusing to install"):
        installer.install_payload(str(lying), str(modules), "1.0.0")

    assert installer.validate_payload(str(modules), "1.0.0") is None
    assert not (modules / "ControlMe" / "1.0.0.incoming").exists()


def test_the_payload_describes_itself(tmp_path):
    """VERSION and install-manifest.json go INSIDE the payload, so one that
    somebody moved or hand-edited still says what it is and what an uninstall
    is allowed to delete -- rather than the uninstaller having to guess."""
    import json

    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"

    payload = Path(installer.install_payload(str(src), str(modules), "1.0.0"))

    assert (payload / "VERSION").read_text(encoding="utf-8").strip() == "1.0.0"
    manifest = json.loads((payload / "install-manifest.json").read_text(encoding="utf-8"))
    assert manifest["application"] == "ControlMe"
    assert manifest["version"] == "1.0.0"
    assert manifest["payload"] == str(payload)


def test_leftovers_from_a_crashed_swap_are_cleared(tmp_path):
    """`.incoming` and `.old` are never the live payload, so clearing them
    cannot break a working install -- and leaving them would make the next
    install copy into a directory that already has files in it."""
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"
    installer.install_payload(str(src), str(modules), "1.0.0")
    for suffix in (".incoming", ".old"):
        stale = modules / "ControlMe" / ("1.0.0" + suffix)
        stale.mkdir(parents=True)
        (stale / "junk.txt").write_text("x", encoding="utf-8")

    installer.install_payload(str(src), str(modules), "1.0.0")

    assert not (modules / "ControlMe" / "1.0.0.incoming").exists()
    assert not (modules / "ControlMe" / "1.0.0.old").exists()
    assert installer.validate_payload(str(modules), "1.0.0") is None


# ---------------------------------------------------------------------------
# Payload layout — the package sits where Maya already looks
# ---------------------------------------------------------------------------

def test_the_package_is_installed_under_scripts(tmp_path):
    """Maya adds ``<module>/scripts`` to the Python path by itself.

    Putting the package there is what lets ControlMe.mod drop its
    ``PYTHONPATH`` line: the fewer things the .mod restates that Maya already
    does, the fewer there are to drift out of agreement with reality.
    """
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"

    payload = Path(installer.install_payload(str(src), str(modules), "1.0.0"))

    assert (payload / "scripts" / "control_me" / "__init__.py").is_file()
    # Not at the payload root any more, where it needed PYTHONPATH+:=. to be
    # importable at all.
    assert not (payload / "control_me").exists()


def test_installed_versions_reads_the_current_layout(tmp_path):
    """It identifies a payload by the package inside it, so it has to know
    where the package now lives -- otherwise every installed version becomes
    invisible to --list, to rollback, and to the uninstaller."""
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"
    installer.install_payload(str(src), str(modules), "1.0.0")

    assert installer.installed_versions(str(modules)) == ["1.0.0"]


# ---------------------------------------------------------------------------
# install_control_me.py's command line — the path with no Maya in front of it
# ---------------------------------------------------------------------------

def _cli_env(monkeypatch, modules_root):
    monkeypatch.setenv("MAYA_APP_DIR", str(modules_root))


def test_cli_lists_installed_versions_marking_the_active_one(
    monkeypatch, tmp_path, capsys
):
    import install_control_me as install

    _cli_env(monkeypatch, tmp_path)
    modules = tmp_path / "modules"
    src = _src_for(tmp_path, "1.0.0")
    installer.install_payload(str(src), str(modules), "1.0.0")
    installer.activate(str(modules), "1.0.0")

    assert install._cli(["--list"]) == 0

    assert "* 1.0.0" in capsys.readouterr().out


def test_cli_says_so_when_nothing_is_installed(monkeypatch, tmp_path, capsys):
    import install_control_me as install

    _cli_env(monkeypatch, tmp_path)

    assert install._cli(["--list"]) == 0

    assert "not installed" in capsys.readouterr().out


def test_cli_activate_rolls_back_without_reinstalling(monkeypatch, tmp_path):
    """Both payloads stay on disk, so stepping back is one command."""
    import install_control_me as install

    _cli_env(monkeypatch, tmp_path)
    modules = tmp_path / "modules"
    for version in ("1.0.0", "2.0.0"):
        src = _src_for(tmp_path, version)
        installer.install_payload(str(src), str(modules), version)
        installer.activate(str(modules), version)
    assert installer.active_version(str(modules)) == "2.0.0"

    assert install._cli(["--activate", "1.0.0"]) == 0

    assert installer.active_version(str(modules)) == "1.0.0"
    assert installer.installed_versions(str(modules)) == ["1.0.0", "2.0.0"]


def test_cli_reports_a_refusal_instead_of_raising(monkeypatch, tmp_path, capsys):
    """A CLI that dumps a traceback at a technical artist has told them
    nothing. InstallError carries the reason; the exit code carries the
    failure."""
    import install_control_me as install

    _cli_env(monkeypatch, tmp_path)
    modules = tmp_path / "modules"
    (modules / "ControlMe" / "7.7.7").mkdir(parents=True)

    assert install._cli(["--activate", "7.7.7"]) == 1

    assert "Refusing to activate" in capsys.readouterr().out


def test_cli_uninstall_removes_the_module(monkeypatch, tmp_path):
    import install_control_me as install

    _cli_env(monkeypatch, tmp_path)
    modules = tmp_path / "modules"
    src = _src_for(tmp_path, "1.0.0")
    installer.install_payload(str(src), str(modules), "1.0.0")
    installer.activate(str(modules), "1.0.0")

    assert install._cli(["--uninstall"]) == 0

    assert installer.installed_versions(str(modules)) == []


def test_install_py_imports_without_maya():
    """The whole reason install_module.py could be absorbed: this file has to
    load with no Maya, so every maya import sits inside the function that
    needs it. It used to be that `python install_control_me.py` ran `_install()`, which
    imports maya.cmds -- so the shell path needed a second file."""
    import ast
    from pathlib import Path as _Path

    tree = ast.parse(
        (_Path(__file__).resolve().parent.parent / "install_control_me.py").read_text(encoding="utf-8")
    )
    top_level = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            top_level += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            top_level.append(node.module or "")
    assert [n for n in top_level if n.split(".")[0] == "maya"] == []


# ---------------------------------------------------------------------------
# Studio deployment — an explicit target, a rehearsal, and permissions
# ---------------------------------------------------------------------------

def test_install_can_target_an_explicit_modules_dir(monkeypatch, tmp_path):
    """What separates a personal tool from a deployable one: a studio puts
    tools on a share that MAYA_MODULE_PATH points at, not in one user's Maya
    directory. Nothing else changes -- same payload, same .mod, same staging.
    """
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path / "user"))
    share = tmp_path / "pipeline" / "maya" / "modules"
    src = _make_fake_src(tmp_path / "src")

    import install_control_me as install
    install.install_from_shell(src_dir=str(src), modules_override=str(share))

    assert (share / "ControlMe.mod").is_file()
    assert (share / "ControlMe" / "1.2.3" / "scripts" / "control_me").is_dir()
    # The user's own Maya directory was not touched.
    assert not (tmp_path / "user" / "modules").exists()


def test_dry_run_writes_nothing(monkeypatch, tmp_path, capsys):
    """The first thing anyone runs before trusting an installer they did not
    write, and before pushing one to fifty machines."""
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    src = _make_fake_src(tmp_path / "src")

    import install_control_me as install
    install.install_from_shell(src_dir=str(src), dry_run=True)

    out = capsys.readouterr().out
    assert "Would install ControlMe v1.2.3" in out
    assert "nothing was written" in out
    assert not (tmp_path / "modules").exists()


def test_dry_run_says_what_it_would_replace(tmp_path):
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"
    installer.install_payload(str(src), str(modules), "1.0.0")
    installer.activate(str(modules), "1.0.0")

    described = installer.describe_install(str(src), str(modules), "1.0.0")

    assert "already installed: 1.0.0" in described
    assert "would be replaced" in described
    assert "the live copy is kept" in described


def test_require_writable_refuses_before_anything_is_copied(tmp_path, monkeypatch):
    """A read-only share, or a modules folder owned by another account,
    otherwise fails partway through a copy -- the worst moment, because by
    then the filesystem has already changed.

    os.access is stubbed rather than chmod'ing a directory: what a read-only
    directory means differs between Windows and POSIX, and the check being
    tested is "did it ask, and did it stop", not the OS's answer.
    """
    monkeypatch.setattr(installer.os, "access", lambda *_a, **_kw: False)

    with pytest.raises(installer.InstallError, match="Cannot write to"):
        installer.require_writable(str(tmp_path / "ControlMe" / "1.0.0"))


def test_a_read_only_target_stops_before_the_copy_starts(tmp_path, monkeypatch):
    """The point of checking early: nothing on disk has changed when it
    refuses."""
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"
    monkeypatch.setattr(installer.os, "access", lambda *_a, **_kw: False)

    with pytest.raises(installer.InstallError, match="Cannot write to"):
        installer.install_payload(str(src), str(modules), "1.0.0")

    assert not (modules / "ControlMe").exists()


def test_require_writable_accepts_a_target_that_does_not_exist_yet(tmp_path):
    """The payload directory never exists on a first install; what matters is
    whether the nearest existing parent can be written to."""
    installer.require_writable(str(tmp_path / "ControlMe" / "1.0.0"))


# ---------------------------------------------------------------------------
# --list across every location an install can live in
# ---------------------------------------------------------------------------

def test_list_reports_global_and_per_version_installs_together(
    monkeypatch, tmp_path, capsys
):
    """A global install and legacy per-version ones (left behind by older
    ControlMe releases -- a fresh install never creates one) can coexist,
    and the point of asking is to find out what is actually where. Looking
    in one folder at a time could not answer "which Maya has which
    version", which is the whole reason ``--list`` sweeps every location."""
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    src = _src_for(tmp_path, "1.0.0")

    # Seed legacy per-version installs directly -- install_from_shell no
    # longer has a per-version install target to call into.
    for year in ("2026", "2027"):
        modules = tmp_path / year / "modules"
        installer.install_payload(str(src), str(modules), "1.0.0")
        installer.activate(str(modules), "1.0.0")

    import install_control_me as install
    assert install._cli(["--list"]) == 0

    out = capsys.readouterr().out
    assert str(tmp_path / "2026" / "modules") in out
    assert str(tmp_path / "2027" / "modules") in out
    assert out.count("* 1.0.0") == 2


def test_list_narrows_to_one_location_when_asked(monkeypatch, tmp_path, capsys):
    """``--modules-dir`` is the only narrowing flag now that ``--maya`` --
    which only ever meant an install target -- is gone."""
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))

    import install_control_me as install
    assert install._cli(
        ["--list", "--modules-dir", str(tmp_path / "2027" / "modules")]
    ) == 0

    assert "not installed" in capsys.readouterr().out


def test_a_per_version_install_leaves_the_global_one_alone(monkeypatch, tmp_path):
    """A legacy per-version install (from an older ControlMe release, or
    seeded directly here since a fresh install no longer creates one) never
    touches the global modules dir."""
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "2026" / "modules"

    installer.install_payload(str(src), str(modules), "1.0.0")
    installer.activate(str(modules), "1.0.0")

    assert (modules / "ControlMe.mod").is_file()
    assert not (tmp_path / "modules").exists()


# ---------------------------------------------------------------------------
# copy_package — on_file progress callback
# ---------------------------------------------------------------------------

def test_copy_package_calls_on_file_for_every_copied_file(tmp_path):
    src = _make_fake_src(tmp_path / "src")
    dst = tmp_path / "install" / "ControlMe"

    calls = []
    installer.copy_package(
        str(src), str(dst),
        on_file=lambda rel, i, total: calls.append((rel, i, total)),
    )

    expected_total = sum(
        len(files) for _root, _dirs, files in os.walk(src / "control_me")
    )
    assert len(calls) == expected_total
    for index, (_rel, i, total) in enumerate(calls, start=1):
        assert i == index
        assert total == expected_total
    # Every reported relative path was actually copied.
    for rel, _i, _total in calls:
        assert (dst / "scripts" / "control_me" / rel).is_file()


def test_copy_package_without_on_file_still_works(tmp_path):
    """Backward-compat: a plain silent install (the CLI, every other test)
    passes nothing and gets the old one-call behaviour."""
    src = _make_fake_src(tmp_path / "src")
    dst = tmp_path / "install" / "ControlMe"

    installer.copy_package(str(src), str(dst))

    assert (dst / "scripts" / "control_me" / "__init__.py").is_file()


# ---------------------------------------------------------------------------
# preflight_summary
# ---------------------------------------------------------------------------

def test_preflight_summary_flags_mod_file_owned_by_another_app(tmp_path):
    """The one non-confirmable, hard-blocking case: an existing .mod that
    ControlMe did not write is never something a wizard offers to
    overwrite."""
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"
    modules.mkdir()
    (modules / "ControlMe.mod").write_text(
        "+ SomeOtherTool 3.0 SomeOtherTool\n", encoding="utf-8"
    )

    summary = installer.preflight_summary(str(src), str(modules), "1.0.0")

    conflict = summary["mod_file_conflict"]
    assert conflict is not None
    assert conflict["path"] == str(modules / "ControlMe.mod")
    assert "not written by ControlMe" in conflict["reason"]


def test_preflight_summary_lists_legacy_installs(monkeypatch, tmp_path):
    monkeypatch.setenv("MAYA_APP_DIR", str(tmp_path))
    _seed_install(tmp_path / "2024" / "modules")
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"

    summary = installer.preflight_summary(str(src), str(modules), "1.0.0")

    assert summary["legacy_installs"] == [str(tmp_path / "2024" / "modules")]


def test_preflight_summary_flags_version_replacement(tmp_path):
    src = _src_for(tmp_path, "1.0.0")
    modules = tmp_path / "modules"
    installer.install_payload(str(src), str(modules), "1.0.0")
    installer.activate(str(modules), "1.0.0")

    summary = installer.preflight_summary(str(src), str(modules), "1.0.0")

    assert summary["will_replace_version"] is True
    assert summary["installed_versions"] == ["1.0.0"]
    assert summary["active_version_before"] == "1.0.0"


# ---------------------------------------------------------------------------
# The shelf icon lives in Maya's prefs/icons, by name
# ---------------------------------------------------------------------------

def _fake_cmds(icons_dir):
    from unittest.mock import MagicMock

    cmds = MagicMock()
    cmds.internalVar.return_value = str(icons_dir) + os.sep
    return cmds


def test_shelf_icon_is_copied_into_prefs_icons_and_removed_on_uninstall(tmp_path):
    import install_control_me as install

    payload = tmp_path / "payload"
    icon = payload.joinpath(*install._ICON_RELPATH)
    icon.parent.mkdir(parents=True)
    icon.write_bytes(b"png")
    icons_dir = tmp_path / "prefs" / "icons"
    cmds = _fake_cmds(icons_dir)

    name = install._install_shelf_icon(cmds, str(payload))

    assert name == install._SHELF_ICON_NAME
    assert (icons_dir / name).read_bytes() == b"png"

    install._remove_shelf_icon(cmds)
    assert not (icons_dir / name).exists()


def test_shelf_icon_falls_back_when_the_payload_has_none(tmp_path):
    import install_control_me as install

    cmds = _fake_cmds(tmp_path / "prefs" / "icons")
    assert install._install_shelf_icon(cmds, str(tmp_path / "empty")) is None


def test_shelf_button_uses_the_own_icon_or_the_bundled_fallback():
    from unittest.mock import MagicMock

    import install_control_me as install

    cmds, mel = MagicMock(), MagicMock()
    cmds.shelfLayout.return_value = []

    install._SHELF_ICON["name"] = install._SHELF_ICON_NAME
    install._create_shelf_button(cmds, mel)
    kwargs = cmds.shelfButton.call_args.kwargs
    assert kwargs["image"] == install._SHELF_ICON_NAME
    assert kwargs["imageOverlayLabel"] == ""

    install._SHELF_ICON["name"] = None
    install._create_shelf_button(cmds, mel)
    kwargs = cmds.shelfButton.call_args.kwargs
    assert kwargs["image"] == install._SHELF_IMAGE
    assert kwargs["imageOverlayLabel"] == install._SHELF_OVERLAY
