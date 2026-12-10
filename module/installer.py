"""
ControlMe — shared install / uninstall helpers.

Pure Python (no Maya imports) so the logic is unit-testable. Both the CLI
(``python install_control_me.py --uninstall`` etc.) and the drag-into-Maya
install wizard (``install_control_me.py`` / ``module/install_wizard.py`` —
which offers install *and* uninstall from the same dialog) call into this
module.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from typing import List

# ---------------------------------------------------------------------------
# Maya user paths
# ---------------------------------------------------------------------------

def _host_app_dir():
    """The running Maya's own user app directory, or None outside Maya.

    Asked of Maya itself, not read from the environment: a Maya-based
    application with its own user folder (Aztek uses ``Documents/aztek``)
    can leave Python's ``os.environ["MAYA_APP_DIR"]`` pointing at
    ``Documents/maya``, so an install written there was never loaded.
    ``maya.cmds`` is only looked up, never imported, so a shell install
    stays Maya-free.
    """
    cmds = sys.modules.get("maya.cmds")
    if cmds is None:
        return None
    try:
        path = cmds.internalVar(userAppDir=True)
    except Exception:  # mayapy before maya.standalone.initialize(), a fake
        return None
    if not isinstance(path, str) or not path.strip():
        return None
    return os.path.normpath(path)


def maya_app_dir() -> str:
    """Return the Maya user app directory for the current OS.

    Order of precedence:
      1. The running Maya's own user app directory, when called inside one.
      2. ``MAYA_APP_DIR`` environment variable.
      3. ``~/Documents/maya`` on Windows.
      4. ``~/maya`` on macOS and Linux.
    """
    host = _host_app_dir()
    if host:
        return host
    override = os.environ.get("MAYA_APP_DIR")
    if override:
        return override
    if sys.platform == "win32":
        return os.path.join(os.path.expanduser("~"), "Documents", "maya")
    return os.path.join(os.path.expanduser("~"), "maya")


def modules_dir(maya_version: str) -> str:
    """Return the modules folder for a given Maya version."""
    return os.path.join(maya_app_dir(), maya_version, "modules")


def global_modules_dir() -> str:
    """Return the version-independent modules folder.

    Maya reads ``<MAYA_APP_DIR>/modules`` for *every* installed version, so a
    module placed here loads regardless of which Maya the user launches — the
    default target for a global ControlMe install.
    """
    return os.path.join(maya_app_dir(), "modules")


def find_maya_versions() -> List[str]:
    """Return Maya versions found under the user app dir, sorted ascending."""
    root = maya_app_dir()
    if not os.path.isdir(root):
        return []
    versions = [
        name for name in os.listdir(root)
        if re.match(r"^\d{4}$", name) and os.path.isdir(os.path.join(root, name))
    ]
    return sorted(versions)


# ---------------------------------------------------------------------------
# Version + .mod file
# ---------------------------------------------------------------------------

def read_app_version(src_dir: str) -> str:
    """Read the app version from ``<src_dir>/control_me/__init__.py``.

    Matched with a regex rather than imported: this runs before the package
    is on ``sys.path``, and often under the Python that ships with Maya
    2022-2024 (3.7-3.10). Reading pyproject.toml instead would need a TOML
    parser those interpreters do not have -- the previous version of this
    function did, and silently returned "0.0.0", which installed the payload
    into a directory named 0.0.0 and wrote that into the .mod file.

    Raises ``RuntimeError`` when the literal cannot be found: every caller
    turns this into an install path, so a wrong-but-plausible version is far
    worse than a stopped install.
    """
    init_path = os.path.join(src_dir, "control_me", "__init__.py")
    try:
        with open(init_path, encoding="utf-8") as fh:
            source = fh.read()
    except OSError as exc:
        raise RuntimeError(
            "Cannot read the app version: {} is missing or unreadable "
            "({})".format(init_path, exc)
        )

    match = re.search(
        r"""^__version__\s*=\s*["']([^"']+)["']""", source, re.MULTILINE
    )
    if match is None:
        raise RuntimeError(
            "Cannot read the app version: no __version__ literal in "
            "{}".format(init_path)
        )
    return match.group(1)


def write_mod_file(install_dir: str, modules_dir_: str, version: str) -> str:
    """Write ``ControlMe.mod`` into ``modules_dir_`` from the template.

    Substitutes ``<INSTALL_DIR>`` with ``install_dir`` (forward slashes,
    Maya prefers them) and ``<VERSION>`` with ``version``. Returns the
    path of the written .mod file.
    """
    template_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "ControlMe.mod"
    )
    with open(template_path, encoding="utf-8") as fh:
        content = fh.read()

    content = content.replace("<INSTALL_DIR>", install_dir.replace("\\", "/"))
    content = content.replace("<VERSION>", version)

    os.makedirs(modules_dir_, exist_ok=True)
    mod_path = os.path.join(modules_dir_, "ControlMe.mod")
    with open(mod_path, "w", encoding="utf-8") as fh:
        fh.write(content)
    return mod_path


# ---------------------------------------------------------------------------
# Versioned payloads — installed side by side, so a failed or partial
# install of one version can never damage a version already working.
# Modeled on Rig Picker's own installer, scaled down: ControlMe supports
# one Maya/Qt combination rather than a matrix of them, so there is no
# compatibility-check or uninstall-manifest layer to port — just the
# core safety property, that write_mod_file only ever runs after
# install_payload has fully succeeded.
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Compatibility + payload validation
# ---------------------------------------------------------------------------

class InstallError(RuntimeError):
    """An install refused to proceed. Carries the reason for the caller."""


# The Maya releases this has actually been run against. Anything NEWER is
# allowed through as "expected": ControlMe uses only bundled Python, PySide
# and maya.cmds, so a new release is far more likely to work than not, and
# refusing it would block the tool on release day for no evidence. Anything
# OLDER than the oldest entry is refused -- Maya 2021 and below ship Python 2.
VERSION_FILE = "VERSION"
MANIFEST_FILE = "install-manifest.json"

SUPPORTED_MAYA = {2022, 2023, 2024, 2025, 2026}
_OLDEST_SUPPORTED = min(SUPPORTED_MAYA)


def support_state(maya_version) -> str:
    """``"tested"``, ``"expected"`` or ``"unsupported"`` for a Maya release."""
    try:
        version = int(maya_version)
    except (TypeError, ValueError):
        return "unsupported"
    if version in SUPPORTED_MAYA:
        return "tested"
    if version > max(SUPPORTED_MAYA):
        return "expected"
    return "unsupported"


def check_compatibility(maya_version, python_major: int, has_qt_binding: bool):
    """Why this Maya cannot run ControlMe, or ``None`` when it can.

    Checked BEFORE anything is copied. Refusing early is much kinder than
    installing something that fails to import on the next Maya start, when
    the user has no obvious way to connect the failure to the install.
    """
    if support_state(maya_version) == "unsupported":
        return (
            "Maya {0} is not supported (ControlMe needs {1} or newer -- "
            "earlier releases ship Python 2)".format(
                maya_version, _OLDEST_SUPPORTED
            )
        )
    if python_major < 3:
        return "ControlMe needs Python 3; this Maya runs Python {0}".format(
            python_major
        )
    if not has_qt_binding:
        return "Neither PySide6 nor PySide2 is importable in this Maya"
    return None


def manifest_contents(version: str, payload: str, module_path: str) -> dict:
    """What an uninstall is allowed to delete.

    Written INTO the payload, so a payload someone moved or hand-edited
    still describes itself rather than relying on the installer's guesses.
    """
    return {
        "application": "ControlMe",
        "version": version,
        "payload": payload,
        "module_file": module_path,
    }


def validate_payload_at(payload: str, version: str):
    """Why the payload directory *payload* is not usable, or ``None``.

    Takes an explicit directory rather than deriving one, so the same checks
    run against a staged copy (``<payload>.incoming``) before it is moved
    into place — which is the whole point of staging.
    """
    package = os.path.join(payload, "scripts", "control_me")
    init = os.path.join(package, "__init__.py")
    if not os.path.isfile(init):
        return "No control_me package at {0}".format(package)
    with open(init, encoding="utf-8") as fh:
        source = fh.read()
    if '__version__ = "{0}"'.format(version) not in source:
        return (
            "The installed package's __version__ does not match {0}".format(version)
        )
    stamp = os.path.join(payload, VERSION_FILE)
    if not os.path.isfile(stamp):
        return "No {0} file in the payload".format(VERSION_FILE)
    with open(stamp, encoding="utf-8") as fh:
        if fh.read().strip() != version:
            return "The payload's {0} does not match {1}".format(VERSION_FILE, version)
    return None


def validate_payload(modules_dir_: str, version: str):
    """Why the *installed* payload for *version* is not usable, or ``None``.

    Run BEFORE the ``.mod`` file is repointed, so a bad copy never becomes
    the active version.
    """
    return validate_payload_at(payload_dir(modules_dir_, version), version)


def owns_module_file(text: str) -> bool:
    """True when a ``.mod`` file's contents were written by ControlMe.

    Checked before overwriting one: a ``ControlMe.mod`` that belongs to
    something else is not ours to replace.
    """
    return any(
        line.split()[:2] == ["+", "ControlMe"]
        for line in text.splitlines() if line.strip()
    )


def activate(modules_dir_: str, version: str) -> str:
    """Point ``ControlMe.mod`` at an already-installed *version*.

    Also the rollback path: call it with any installed version (see
    ``installed_versions``) to switch back without reinstalling. Raises
    ``InstallError`` rather than activating a payload that does not validate,
    or overwriting a ``.mod`` file ControlMe did not write.
    """
    problem = validate_payload(modules_dir_, version)
    if problem:
        raise InstallError(
            "Refusing to activate {0}: {1}".format(version, problem)
        )

    mod_path = os.path.join(modules_dir_, "ControlMe.mod")
    if os.path.isfile(mod_path):
        with open(mod_path, encoding="utf-8") as fh:
            if not owns_module_file(fh.read()):
                raise InstallError(
                    "{0} exists and was not written by ControlMe; "
                    "leaving it alone".format(mod_path)
                )

    return write_mod_file(payload_dir(modules_dir_, version), modules_dir_, version)


def require_writable(directory: str) -> None:
    """Raise ``InstallError`` unless *directory* can be written to.

    Checked before anything is copied. A network share mounted read-only, or
    a modules folder owned by another account, otherwise fails partway
    through a copy — which is the worst moment, because by then the
    filesystem has already been changed.

    Walks up to the nearest parent that exists: the target usually does not
    yet, and what matters is whether it can be created.
    """
    probe = os.path.abspath(directory)
    while probe and not os.path.isdir(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    if not os.path.isdir(probe):
        raise InstallError("No such directory: {0}".format(directory))
    if not os.access(probe, os.W_OK):
        raise InstallError(
            "Cannot write to {0} — check permissions, or pass a "
            "--modules-dir you own".format(probe)
        )


def preflight_summary(src_dir: str, modules_dir_: str, version: str) -> dict:
    """Every fact an installer needs to disclose before touching disk.

    Pure data, no Qt and no ``maya.cmds`` -- the single source of truth both
    ``describe_install`` (the CLI's text) and an interactive install wizard
    render from, so the two never drift into describing different things.
    Nothing here writes to disk.
    """
    final = payload_dir(modules_dir_, version)
    existing = installed_versions(modules_dir_)
    active = active_version(modules_dir_)

    mod_path = os.path.join(modules_dir_, "ControlMe.mod")
    mod_conflict = None
    if os.path.isfile(mod_path):
        with open(mod_path, encoding="utf-8") as fh:
            if not owns_module_file(fh.read()):
                mod_conflict = {
                    "path": mod_path,
                    "reason": "{0} exists and was not written by "
                              "ControlMe".format(mod_path),
                }

    return {
        "version": version,
        "source": os.path.abspath(src_dir),
        "target_modules_dir": modules_dir_,
        "target_payload_dir": final,
        "mod_file": mod_path,
        "installed_versions": existing,
        "will_replace_version": version in existing,
        "active_version_before": active,
        "legacy_installs": per_version_installs(),
        "mod_file_conflict": mod_conflict,
    }


def describe_install(src_dir: str, modules_dir_: str, version: str) -> str:
    """What an install would do, as text. Nothing is touched.

    This is what `--dry-run` prints. A deploy across many machines is checked
    once by hand before it is trusted, and "show me what you would do" is the
    first thing anyone asks of an installer they did not write. Built from
    :func:`preflight_summary` so the CLI's text and a Qt wizard's summary
    screen describe the same facts.
    """
    summary = preflight_summary(src_dir, modules_dir_, version)
    lines = [
        "Would install ControlMe v{0}".format(summary["version"]),
        "  from    : {0}".format(summary["source"]),
        "  payload : {0}".format(summary["target_payload_dir"]),
        "  staged  : {0}.incoming (validated, then swapped in)".format(
            summary["target_payload_dir"]
        ),
        "  .mod    : {0}".format(summary["mod_file"]),
    ]
    if summary["installed_versions"]:
        lines.append(
            "  already installed: {0}".format(", ".join(summary["installed_versions"]))
        )
        if summary["will_replace_version"]:
            lines.append(
                "  v{0} would be replaced (the live copy is kept until the "
                "new one validates)".format(summary["version"])
            )
    active = summary["active_version_before"]
    if active and active != summary["version"]:
        lines.append(
            "  .mod would move from v{0} to v{1}".format(active, summary["version"])
        )
    if summary["legacy_installs"]:
        lines.append(
            "  legacy per-version installs found (not touched unless "
            "--purge is passed):"
        )
        for location in summary["legacy_installs"]:
            lines.append("    {0}".format(location))
    if summary["mod_file_conflict"]:
        lines.append("  REFUSING: {0}".format(summary["mod_file_conflict"]["reason"]))
    return "\n".join(lines)


def payload_dir(modules_dir_: str, version: str) -> str:
    """One version's own install directory, under ``<modules>/ControlMe/``."""
    return os.path.join(modules_dir_, "ControlMe", version)


def package_dir(modules_dir_: str, version: str) -> str:
    """Where the importable package goes inside a payload.

    Under ``scripts/`` because Maya adds ``<module>/scripts`` to the Python
    path by itself — no ``PYTHONPATH`` line in the ``.mod`` file, and nothing
    for the user to configure. Defined once here so the layout has a single
    source of truth rather than a string repeated at every site that needs it.
    """
    return os.path.join(payload_dir(modules_dir_, version), "scripts", "control_me")


def _version_key(version: str):
    return [int(part) if part.isdigit() else 0 for part in version.split(".")]


def installed_versions(modules_dir_: str) -> List[str]:
    """Every version installed under this modules dir, oldest first."""
    root = os.path.join(modules_dir_, "ControlMe")
    if not os.path.isdir(root):
        return []
    found = [
        name for name in os.listdir(root)
        if os.path.isdir(os.path.join(root, name, "scripts", "control_me"))
    ]
    return sorted(found, key=_version_key)


def active_version(modules_dir_: str) -> str | None:
    """The version ``ControlMe.mod`` currently points at, or None."""
    mod_path = os.path.join(modules_dir_, "ControlMe.mod")
    if not os.path.isfile(mod_path):
        return None
    with open(mod_path, encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) >= 4 and parts[0] == "+" and parts[1] == "ControlMe":
                return parts[2]
    return None


def install_payload(src_dir: str, modules_dir_: str, version: str, on_file=None) -> str:
    """Stage a versioned payload, then move it into place. Returns its path.

    Three steps, and the order is the point:

    1. Copy into ``<payload>.incoming``, and write the ``VERSION`` stamp and
       ``install-manifest.json`` that make the payload describe itself.
    2. Validate that staged copy.
    3. Only then swap it in — the live directory is renamed aside, the new
       one takes its name, and the old one is deleted last.

    This used to ``rmtree`` the target and copy over it, which destroyed the
    running install *before* the new one existed: a copy that failed halfway
    left the ``.mod`` file pointing at an empty directory, and Maya stopped
    loading the tool. Reinstalling the active version is the most common
    thing anyone does while developing, so it was also the most likely
    moment to hit it. Staging makes it safe, which is why this does not
    simply refuse to overwrite the way rig-picker used to.

    Leftover ``.incoming``/``.old`` directories from a run that died mid-swap
    are cleared first: they are never the live payload, so removing them
    cannot break a working install.
    """
    final = payload_dir(modules_dir_, version)
    incoming = final + ".incoming"
    previous = final + ".old"

    require_writable(final)
    for stale in (incoming, previous):
        if os.path.isdir(stale):
            shutil.rmtree(stale)

    copy_package(src_dir, incoming, on_file=on_file)
    with open(os.path.join(incoming, VERSION_FILE), "w", encoding="utf-8") as fh:
        fh.write(version + "\n")
    manifest = manifest_contents(
        version, final, os.path.join(modules_dir_, "ControlMe.mod")
    )
    with open(os.path.join(incoming, MANIFEST_FILE), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)

    problem = validate_payload_at(incoming, version)
    if problem:
        shutil.rmtree(incoming, ignore_errors=True)
        raise InstallError(
            "Refusing to install {0}: {1}".format(version, problem)
        )

    if os.path.isdir(final):
        os.rename(final, previous)
    os.rename(incoming, final)
    if os.path.isdir(previous):
        shutil.rmtree(previous, ignore_errors=True)
    return final


# ---------------------------------------------------------------------------
# Package copy / remove
# ---------------------------------------------------------------------------

def copy_package(src_dir: str, install_dir: str, on_file=None) -> None:
    """Copy the runtime files from ``src_dir`` into ``install_dir``.

    Layout produced:
      <install_dir>/scripts/control_me/  (the package Maya imports)

    The package lives under ``scripts/`` because Maya adds that directory to
    the Python path on its own, which is why ``ControlMe.mod`` carries no
    ``PYTHONPATH`` line — one less thing declared by hand that Maya already
    does, and one less thing to get wrong.

    Nothing here runs at Maya startup. The payload used to carry a
    ``scripts/userSetup.py`` that Maya executed on every launch to keep the
    shelf button repaired; it is gone. The ``.mod`` file puts the package on
    the path and that is where the intrusion ends -- nothing executes until
    someone opens the tool. The shelf button is created by the installer
    when it runs inside Maya, and only then.

    Walked and copied file-by-file, rather than one ``shutil.copytree`` call,
    so an interactive installer can report real per-file progress through
    *on_file* -- called as ``on_file(relative_path, index, total)`` after
    each file is written. Optional: a plain silent install (the CLI, every
    test) passes nothing and gets the old one-call behaviour.
    """
    src_pkg = os.path.join(src_dir, "control_me")
    dst_pkg = os.path.join(install_dir, "scripts", "control_me")

    files = []
    for root, _dirs, filenames in os.walk(src_pkg):
        for filename in filenames:
            src_file = os.path.join(root, filename)
            rel = os.path.relpath(src_file, src_pkg)
            files.append(rel)

    total = len(files)
    for index, rel in enumerate(files, start=1):
        src_file = os.path.join(src_pkg, rel)
        dst_file = os.path.join(dst_pkg, rel)
        os.makedirs(os.path.dirname(dst_file), exist_ok=True)
        shutil.copy2(src_file, dst_file)
        if on_file is not None:
            on_file(rel, index, total)


def remove_module(install_dir: str, mod_file: str) -> None:
    """Remove the installed module folder and its .mod file. Idempotent."""
    if os.path.isdir(install_dir):
        shutil.rmtree(install_dir, ignore_errors=True)
    if os.path.isfile(mod_file):
        try:
            os.remove(mod_file)
        except OSError:
            pass


def remove_controlme_from(modules: str) -> bool:
    """Remove a ControlMe install from a given modules folder. Idempotent.

    Returns True when a ``ControlMe`` folder or ``ControlMe.mod`` was present
    (and is now gone), False when there was nothing to remove.
    """
    install_dir = os.path.join(modules, "ControlMe")
    mod_file = os.path.join(modules, "ControlMe.mod")
    existed = os.path.isdir(install_dir) or os.path.isfile(mod_file)
    remove_module(install_dir, mod_file)
    return existed


def per_version_installs() -> List[str]:
    """Every per-version modules folder that holds a ControlMe install.

    The detecting half, separate from the removing half on purpose: a caller
    that wants to warn, list or ask should not have to call something that
    deletes to find out.
    """
    found: List[str] = []
    for version in find_maya_versions():
        modules = modules_dir(version)
        if (os.path.isdir(os.path.join(modules, "ControlMe"))
                or os.path.isfile(os.path.join(modules, "ControlMe.mod"))):
            found.append(modules)
    return found


def purge_per_version_installs() -> List[str]:
    """Remove ControlMe from every per-version modules folder.

    Used when installing globally so Maya never loads two ControlMe modules
    (one per-version, one global). Returns the modules folders that actually
    held an install.
    """
    removed: List[str] = []
    for version in find_maya_versions():
        modules = modules_dir(version)
        if remove_controlme_from(modules):
            removed.append(modules)
    return removed


_LEGACY_USERSETUP_MARKER = "# ControlMe"


def clean_legacy_usersetup() -> bool:
    """Remove the legacy ``# ControlMe`` sys.path line from userSetup.py.

    Installer versions before the ``.mod``-based install appended a
    ``sys.path.insert`` line marked with ``# ControlMe`` into the user's
    ``userSetup.py``. A proper ``.mod`` file replaces the need for it
    entirely, so an uninstall (from any entry point) removes any leftover
    line. Returns True when a line was actually removed.
    """
    usersetup = os.path.join(maya_app_dir(), "scripts", "userSetup.py")
    if not os.path.isfile(usersetup):
        return False
    try:
        with open(usersetup, encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError:
        return False

    kept = [line for line in lines if _LEGACY_USERSETUP_MARKER not in line]
    if len(kept) == len(lines):
        return False
    try:
        with open(usersetup, "w", encoding="utf-8") as fh:
            fh.writelines(kept)
    except OSError:
        return False
    return True
