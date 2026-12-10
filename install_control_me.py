"""
ControlMe — drag-and-drop installer/uninstaller for Maya.

Drag this file into Maya's viewport. Maya calls ``onMayaDroppedPythonFile``
automatically, which opens an install wizard covering both directions —
install/update *and* uninstall live in the same dialog, there is no separate
uninstall script to drag in. Install puts ControlMe into the
version-independent modules folder, so it loads in every Maya version — the
one and only install location, regardless of entry point:

    ~/Documents/maya/modules/
        ControlMe.mod
        ControlMe/
            <version>/scripts/control_me/

Dragged into a Maya-based application with its own user folder (Aztek:
``~/Documents/aztek/``), the same layout goes under that folder instead --
``module.installer.maya_app_dir()`` asks the running application.

There is no per-Maya-version install target any more: every entry point —
drag-and-drop and the CLI alike — installs here. A per-Maya-version location
(``~/Documents/maya/<version>/modules/``) is still something the wizard's
uninstall action (and the CLI's --uninstall) cleans up, because older
ControlMe releases used to install there, but a fresh install never writes
to one again — two module copies loading at once, with the winner decided
by path order, is not a choice worth offering.

For --list, --activate, --uninstall, --modules-dir and --dry-run, run
``python install_control_me.py --help``. That path needs no Maya at all and
is non-interactive — text output only, no wizard.

Re-running is safe: the payload is staged and swapped in whole, so the copy
you are running is never removed before its replacement has been validated.
"""

from __future__ import annotations

import os
import sys


def _has_qt_binding() -> bool:
    """Whether this Maya can import a PySide at all.

    Probed rather than assumed: a Maya missing its Qt bindings is rare but
    real (a broken install, a stripped-down deployment), and it is the one
    failure that would otherwise only show up when the panel is first opened.
    """
    import importlib.util

    return any(
        importlib.util.find_spec(name) is not None
        for name in ("PySide6", "PySide2")
    )


def onMayaDroppedPythonFile(obj):  # noqa: N802
    """Entry-point Maya calls when a .py file is dragged into the viewport."""
    _install()


def _install():
    try:
        import maya.cmds as cmds
        import maya.mel as mel
    except ImportError:
        print("=" * 60)
        print("  ControlMe — Installer")
        print("  This installer must be run inside Maya.")
        print("  Drag install_control_me.py into the Maya viewport to install.")
        print("=" * 60)
        return

    src_dir = os.path.dirname(os.path.abspath(__file__))
    # Make the shared installer helpers importable when this file is
    # loaded via Maya's drag-and-drop.
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
    from module.installer import check_compatibility, global_modules_dir, read_app_version

    # Refuse BEFORE copying anything. An install that lands and then fails to
    # import on the next Maya start gives the user nothing to connect the
    # failure to; this says why, now, and leaves the machine untouched.
    problem = check_compatibility(
        cmds.about(majorVersion=True), sys.version_info[0], _has_qt_binding()
    )
    if problem:
        cmds.confirmDialog(
            title="ControlMe — cannot install",
            message=problem,
            button=["OK"],
            defaultButton="OK",
        )
        print("ControlMe: install refused — {}".format(problem))
        return

    # There is one canonical install location, regardless of entry point --
    # see the module docstring. The wizard itself discloses everything that
    # will change or be deleted before touching disk.
    modules = global_modules_dir()
    version = read_app_version(src_dir)

    from module.install_wizard import InstallWizard

    def _on_installed():
        # Runs only after a confirmed, successful install -- never on a
        # cancelled wizard or a failed copy.
        _SHELF_VERSION["v"] = version
        install_dir = os.path.join(modules, "ControlMe", version)
        _SHELF_ICON["name"] = _install_shelf_icon(cmds, install_dir)
        _create_shelf_button(cmds, mel)
        scripts_dir = os.path.join(install_dir, "scripts")
        # Put the payload's scripts/ on sys.path for THIS Maya session, so
        # the tool works immediately without a restart. It has to be
        # scripts/, not the payload root: v1.55.0 moved the package to
        # <payload>/scripts/control_me/ and this line was left pointing one
        # level too high, which made `control_me` unimportable in the
        # session -- so the tool needed a restart AND the shelf button drew
        # empty, because _icon_path() resolves its icon by importing
        # control_me.config.
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)

    def _remove_shelf_buttons_fn():
        removed = _remove_shelf_buttons(cmds, mel)
        _remove_shelf_icon(cmds)
        return removed

    InstallWizard(
        src_dir, modules, version, cmds, mel,
        _on_installed, _remove_shelf_buttons_fn,
    )
    print("ControlMe: install wizard opened.")


# The .mod file puts the package on sys.path, so this needs no
# install_dir argument.
_BOOTSTRAP = (
    "from control_me.launcher import {func}\n"
    "print('ControlMe %s - v%s' % ('{func}', {func}()))\n"
)
_MARKER = "ControlMe"
_RELOAD_MARKER = "ControlMeReload"
# Doubles as the tooltip, so the button says what its two clicks do.
_ANNOTATION = _MARKER + " — click: open  |  double-click: reload"
#: Filled in by the installer, for the button's tooltip.
_SHELF_VERSION: dict[str, str] = {}


#: A Maya-bundled icon, not one of this package's own -- the same choice
#: rig-picker makes, for a reason that only shows up later. A shelf button
#: stores its icon path in the user's shelf preferences, so pointing it at
#: `<payload>/icons/...` leaves a path that dies with the payload: uninstall
#: the tool, or install a newer version, and the saved button points at a
#: directory that no longer exists. Maya draws a blank swatch and the button
#: looks broken. A bundled icon name never dangles.
#:
#: `imageOverlayLabel` is the safety net: if the name does not resolve on
#: some Maya, the button still reads "CM" rather than being an anonymous
#: empty square.
#: `kinJoint.png` because it is *known* to resolve: it is what rig-picker's
#: button uses, and that button draws correctly on this machine. Maya's
#: bundled icons are not files on disk -- searching the whole Maya install
#: finds neither this one nor any of the obvious alternatives -- so a name
#: cannot be validated by looking, only by trying it in a live session.
#: `circle.png` was the semantically better guess and drew nothing.
_SHELF_IMAGE = "kinJoint.png"
_SHELF_OVERLAY = "CM"

#: ControlMe's own shelf icon -- a ring with its four CVs -- lives in the
#: user's Maya *prefs/icons* folder, which Maya searches by default, so the
#: button stores just this NAME and resolves it like any bundled icon. That
#: keeps the property the note above is about: no path into a payload that
#: a later uninstall or upgrade deletes. A newer install overwrites the same
#: file; uninstall removes it. When the copy cannot be made, the button
#: falls back to ``_SHELF_IMAGE`` + ``_SHELF_OVERLAY``.
_SHELF_ICON_NAME = "controlme_shelf.png"
_ICON_RELPATH = ("scripts", "control_me", "resources", "icons", "controls_tool.png")
#: Filled in by the installer once the icon is in place.
_SHELF_ICON = {"name": None}


def _install_shelf_icon(cmds, install_dir):
    """Copy the shelf icon into Maya's prefs/icons folder.

    Returns the icon name for ``shelfButton(image=...)``, or None when the
    copy was not possible (the caller then keeps the bundled fallback).
    """
    try:
        import shutil

        source = os.path.join(install_dir, *_ICON_RELPATH)
        icons_dir = cmds.internalVar(userBitmapsDir=True)
        if not os.path.isfile(source) or not icons_dir:
            return None
        if not os.path.isdir(icons_dir):
            os.makedirs(icons_dir)
        shutil.copyfile(source, os.path.join(icons_dir, _SHELF_ICON_NAME))
        return _SHELF_ICON_NAME
    except Exception as exc:
        print("ControlMe: could not install the shelf icon ({}); using the "
              "bundled one.".format(exc))
        return None


def _remove_shelf_icon(cmds):
    """Delete the icon file ``_install_shelf_icon`` wrote, if any."""
    try:
        path = os.path.join(cmds.internalVar(userBitmapsDir=True), _SHELF_ICON_NAME)
        if os.path.isfile(path):
            os.remove(path)
    except Exception:
        pass


def _create_shelf_button(cmds, mel):
    """Add or refresh the ControlMe shelf button on the active shelf."""
    top = mel.eval("$t=$gShelfTopLevel")
    shelf = cmds.tabLayout(top, q=True, selectTab=True)
    buttons = cmds.shelfLayout(shelf, q=True, childArray=True) or []

    own_icon = _SHELF_ICON.get("name")
    kwargs = dict(
        label="ControlMe",
        image=own_icon or _SHELF_IMAGE,
        # The overlay is the fallback's safety net; the own icon needs none.
        imageOverlayLabel="" if own_icon else _SHELF_OVERLAY,
        # The version is on the tooltip, not painted over the icon: a shelf
        # button is 32px and an overlay label eats the artwork. Hovering is
        # how anyone checks which version they are about to launch.
        annotation="{0}  (v{1})".format(_ANNOTATION, _SHELF_VERSION.get("v", "?")),
        sourceType="python",
        command=_BOOTSTRAP.format(func="load"),
        # Maya fires `command` on the first click of a double click too, so
        # a double click runs load() then reload(). Harmless: reload tears
        # the panel down and rebuilds it regardless.
        doubleClickCommand=_BOOTSTRAP.format(func="reload"),
    )

    # Update in place rather than creating a duplicate -- but only when the
    # command also looks like ours. Duplicating a shelf button copies its
    # annotation, so a button annotated "ControlMe" may have been re-pointed
    # at a different tool, and overwriting it would destroy that launcher.
    existing = None
    for btn in buttons:
        try:
            annotation = cmds.shelfButton(btn, q=True, annotation=True) or ""
            existing_cmd = cmds.shelfButton(btn, q=True, command=True) or ""
        except Exception:
            continue
        if "control_me" not in existing_cmd and "show_as_workspace_control" not in existing_cmd:
            continue
        # Reload moved onto the double click; drop the standalone button.
        if annotation == _RELOAD_MARKER:
            cmds.deleteUI(btn, control=True)
            continue
        if annotation == _MARKER or annotation.startswith(_MARKER + " "):
            existing = btn

    if existing:
        cmds.shelfButton(existing, e=True, **kwargs)
    else:
        cmds.shelfButton(parent=shelf, **kwargs)


def _remove_shelf_buttons(cmds, mel) -> int:
    """Delete every shelf button on every shelf whose annotation matches
    ours. Returns the count removed.

    Same match as ``_create_shelf_button``'s "is this ours" check
    (``_MARKER`` or ``_MARKER`` + a space) rather than an exact match: the
    live annotation always carries the click/double-click hint and version
    tooltip appended after ``_MARKER``, so an exact match would never find
    a button this installer actually created.
    """
    try:
        top = mel.eval("$t=$gShelfTopLevel")
    except Exception:
        return 0
    if not top or not cmds.control(top, exists=True):
        return 0

    count = 0
    for tab in cmds.tabLayout(top, q=True, childArray=True) or []:
        for btn in cmds.shelfLayout(tab, q=True, childArray=True) or []:
            try:
                annotation = cmds.shelfButton(btn, q=True, annotation=True) or ""
            except Exception:
                continue
            if annotation == _MARKER or annotation.startswith(_MARKER + " "):
                try:
                    cmds.deleteUI(btn)
                    count += 1
                except Exception:
                    pass
    return count


# ---------------------------------------------------------------------------
# Command line — the path with no Maya in front of it
# ---------------------------------------------------------------------------

def install_from_shell(src_dir=None, modules_override=None,
                       dry_run=False, purge=False):
    """Install without a Maya session. Returns the written .mod path.

    This is what a provisioning script across many machines runs: opening
    Maya on each one is not an option. It works because
    ``module.installer.maya_app_dir()`` resolves the user's Maya directory
    from the environment rather than asking ``maya.cmds``.

    There is one canonical target, the version-independent modules dir --
    see the module docstring -- unless *modules_override* names a studio
    share instead. No shelf button is created — that needs Maya. Drag this
    file into the viewport instead if you want one.
    """
    src_dir = src_dir or os.path.dirname(os.path.abspath(__file__))
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
    from module.installer import (
        activate,
        describe_install,
        global_modules_dir,
        install_payload,
        payload_dir,
        per_version_installs,
        purge_per_version_installs,
        read_app_version,
        require_writable,
    )

    if modules_override:
        # A studio deployment target: a share that MAYA_MODULE_PATH points at,
        # rather than one user's own Maya directory. Nothing else changes --
        # the payload, the .mod and the staging are identical.
        modules = os.path.abspath(modules_override)
        print("Target: {} (explicit)".format(modules))
    else:
        # Global, version-independent install -- the only target a fresh
        # install ever chooses.
        modules = global_modules_dir()
        stale = per_version_installs()
        if stale:
            # Two .mod files means Maya loads two ControlMe modules and which
            # one wins is down to path order -- a version confusion nobody
            # can see. But removing another install is not something to do on
            # the user's behalf without saying so: name them and let the
            # caller decide.
            print("Found ControlMe installed per Maya version in:")
            for folder in stale:
                print("  {}".format(folder))
            if not purge:
                raise SystemExit(
                    "Refusing to install globally while those exist — Maya "
                    "would load two ControlMe modules and the winner would "
                    "depend on path order.\n"
                    "Re-run with --purge to remove them."
                )
            if dry_run:
                # --dry-run promises nothing is written: say what --purge
                # would remove instead of removing it.
                print("Would remove {} per-version install(s).".format(len(stale)))
            else:
                removed = purge_per_version_installs()
                print("Removed {} per-version install(s).".format(len(removed)))
        print("Target: global modules dir (loads in all Maya versions)")

    version = read_app_version(src_dir)

    if dry_run:
        print()
        print(describe_install(src_dir, modules, version))
        print()
        print("(--dry-run: nothing was written)")
        return None

    require_writable(modules)
    print("Installing ControlMe v{} -> {}".format(version, payload_dir(modules, version)))
    install_payload(src_dir, modules, version)
    mod_path = activate(modules, version)

    print("  .mod file : {}".format(mod_path))
    print("  package   : {}".format(payload_dir(modules, version)))
    print()
    print("Done!  Restart Maya, then open ControlMe from the Script Editor:")
    print("  from control_me.launcher import load; load()")
    return mod_path


def _cli(argv=None):
    """``python install_control_me.py`` — install, uninstall, or switch version."""
    import argparse

    src_dir = os.path.dirname(os.path.abspath(__file__))
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
    from module.installer import (
        InstallError,
        activate,
        active_version,
        find_maya_versions,
        global_modules_dir,
        installed_versions,
        modules_dir,
        remove_controlme_from,
    )

    parser = argparse.ArgumentParser(
        prog="install_control_me.py",
        description="Install ControlMe as a Maya module.",
    )
    parser.add_argument(
        "--list", action="store_true",
        help="show what is installed and which version is active",
    )
    parser.add_argument(
        "--activate", metavar="VERSION",
        help="point the .mod file at an already-installed version (rollback)",
    )
    parser.add_argument(
        "--uninstall", action="store_true",
        help="remove the module from this modules folder",
    )
    parser.add_argument(
        "--modules-dir", metavar="PATH", dest="modules_dir_override",
        help="install into this modules folder instead of the user's own — "
             "a studio share that MAYA_MODULE_PATH points at, for instance",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="print what would be installed, and write nothing",
    )
    parser.add_argument(
        "--purge", action="store_true",
        help="also remove per-version installs found while installing "
             "globally (without this, the install stops and names them)",
    )
    args = parser.parse_args(argv)

    if args.modules_dir_override:
        modules = os.path.abspath(args.modules_dir_override)
    else:
        modules = global_modules_dir()

    if args.list:
        # Every location, not just the one this invocation targets: a global
        # install and legacy per-version ones can coexist, and the point of
        # asking is to find out what is actually where.
        if args.modules_dir_override:
            locations = [modules]
        else:
            locations = [global_modules_dir()] + [
                modules_dir(year) for year in find_maya_versions()
            ]
        found_any = False
        for location in locations:
            versions = installed_versions(location)
            if not versions:
                continue
            found_any = True
            active = active_version(location)
            print(location)
            for version in versions:
                print("  {} {}".format("*" if version == active else " ", version))
        if not found_any:
            print("ControlMe is not installed in {}".format(", ".join(locations)))
        return 0

    try:
        if args.uninstall:
            if remove_controlme_from(modules):
                print("Removed ControlMe from {}".format(modules))
            else:
                print("Nothing to remove in {}".format(modules))
        elif args.activate:
            print("Activated: {}".format(activate(modules, args.activate)))
        else:
            install_from_shell(
                src_dir,
                modules_override=args.modules_dir_override,
                dry_run=args.dry_run,
                purge=args.purge,
            )
    except InstallError as error:
        print("ControlMe: {}".format(error))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
