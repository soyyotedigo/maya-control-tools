"""ControlMe — interactive install/uninstall wizard.

Built entirely from ``maya.cmds`` UI commands -- no PySide/Qt import. Every
Maya release ships ``maya.cmds``, regardless of which Qt binding that
release carries (PySide2 on 2022-2024, PySide6 on 2025+), so a cmds window
needs no binding shim and works identically everywhere ControlMe installs.

No ``control_me`` import either: on a first install the package is not on
disk yet, so this module is self-contained.

One dialog covers both directions -- there is no separate drag-and-drop
uninstaller script. The summary page offers "Uninstall" alongside
"Confirm & Install" whenever there is something to remove (an active
install, or a legacy per-version one), so removing ControlMe never needs a
second file dragged into the viewport.

Only constructed from ``install_control_me.py`` when a live Maya session is
available.
"""
from __future__ import annotations

import os
import sys

# Maya's own Highlight role -- the same blue rig-picker and ControlMe's own
# QPalette-driven runtime styling use (see control_me/styles/palette.py's
# HIGHLIGHT, "#5285a6"). Using it here, rather than inventing a color, is
# what makes the installer read as part of the same tool it is installing.
_ACCENT = (0.322, 0.522, 0.651)
# The accent's warm complement (its RGB channels swapped) -- close enough
# in weight to read as "this button belongs to the same UI", distinct
# enough to mark the one destructive action (Uninstall) without reaching
# for an alarm-red that is reserved for the hard-block case below.
_WARN = (0.651, 0.486, 0.322)
_ERROR = (0.55, 0.2, 0.18)
# Same Maya-bundled icon the shelf button uses (see install_control_me.py's
# _SHELF_IMAGE) -- proven to resolve in a live session, unlike a payload
# icon path that dies the moment a version is uninstalled or replaced.
_HEADER_ICON = "kinJoint.png"


def _user_data_dir() -> str:
    """Where this user's shape library (database) and logs live, for the
    result page -- one folder for both, see ``control_me.paths``.

    Cannot import ``control_me.paths`` at module load time (see module
    docstring), so this mirrors its fallback rather than calling it.
    """
    try:
        from control_me.paths import get_user_data_dir

        return get_user_data_dir()
    except Exception:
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
        return os.path.join(base, "ControlMe")


class InstallWizard:
    """Pre-flight summary -> progress -> result, over a shared install *or*
    uninstall.

    ``cmds`` has no stacked-widget equivalent, so the three "pages" are
    sibling ``frameLayout``s (a boxed card, complete with its own title)
    under one ``formLayout``, each filling the window below a shared
    colored header, switched by toggling ``manage`` rather than by swapping
    widgets. The window is non-modal (cmds has no blocking wizard-dialog
    pattern); both the install and the uninstall run synchronously inside a
    button's callback, same as either would inside a Qt slot.
    """

    _WINDOW = "controlMeInstallWizard"

    def __init__(self, src_dir, modules_dir_, version, cmds, mel,
                 create_shelf_button_fn, remove_shelf_buttons_fn):
        from module import installer

        self._installer = installer
        self._src_dir = src_dir
        self._modules_dir = modules_dir_
        self._version = version
        self._cmds = cmds
        self._mel = mel
        self._create_shelf_button_fn = create_shelf_button_fn
        self._remove_shelf_buttons_fn = remove_shelf_buttons_fn
        self._summary = installer.preflight_summary(src_dir, modules_dir_, version)
        self._result = None
        self._result_mode = None  # "install" or "uninstall"

        self._build()

    def _has_existing_install(self) -> bool:
        summary = self._summary
        return bool(
            summary["installed_versions"]
            or summary["legacy_installs"]
            or summary["active_version_before"]
        )

    # ------------------------------------------------------------------
    # Window scaffold
    # ------------------------------------------------------------------

    def _build(self):
        cmds = self._cmds
        if cmds.window(self._WINDOW, exists=True):
            cmds.deleteUI(self._WINDOW)

        self._window = cmds.window(
            self._WINDOW, title="ControlMe Installer",
            widthHeight=(520, 480), sizeable=True,
        )
        root = cmds.formLayout(numberOfDivisions=100)

        header = self._build_header()

        body = cmds.formLayout(numberOfDivisions=100)
        self._summary_page = self._build_summary_page()
        self._progress_page = self._build_progress_page()
        self._result_page = self._build_result_page()
        for page in (self._summary_page, self._progress_page, self._result_page):
            cmds.formLayout(
                body, edit=True,
                attachForm=[
                    (page, "left", 0), (page, "right", 0),
                    (page, "top", 0), (page, "bottom", 0),
                ],
            )
        cmds.setParent("..")  # pop body -> root

        cmds.formLayout(
            root, edit=True,
            attachForm=[
                (header, "left", 0), (header, "right", 0), (header, "top", 0),
                (body, "left", 0), (body, "right", 0), (body, "bottom", 0),
            ],
            attachControl=[(body, "top", 0, header)],
        )

        self._show_page(self._summary_page)
        cmds.showWindow(self._window)

    def _build_header(self):
        """A colored banner (icon + title + version) shared by every page,
        so the wizard reads as one continuous tool rather than three loose
        screens."""
        cmds = self._cmds
        header = cmds.columnLayout(
            adjustableColumn=True, rowSpacing=0, backgroundColor=_ACCENT,
        )
        cmds.rowLayout(
            numberOfColumns=2, height=56,
            columnAttach=[(1, "both", 14), (2, "both", 4)],
            columnAlign=[(1, "left"), (2, "left")],
            adjustableColumn=2,
        )
        # The installer's own icon, read straight from the folder being
        # installed (it is only shown while the wizard is open, so there is
        # no dangling-path problem); the bundled icon if it is not there.
        own_icon = os.path.join(
            self._src_dir, "control_me", "resources", "icons", "controls_tool.png"
        )
        try:
            cmds.image(
                image=own_icon if os.path.isfile(own_icon) else _HEADER_ICON,
                width=34, height=34,
            )
        except Exception:
            pass
        cmds.columnLayout(adjustableColumn=True, rowSpacing=0, backgroundColor=_ACCENT)
        cmds.text(label="ControlMe", align="left", font="boldLabelFont", backgroundColor=_ACCENT)
        cmds.text(
            label="Installer  ·  v{0}".format(self._version),
            align="left", font="smallObliqueLabelFont", backgroundColor=_ACCENT,
        )
        cmds.setParent("..")  # pop title column -> header row
        cmds.setParent("..")  # pop header row -> header column
        cmds.setParent("..")  # pop header column -> root
        return header

    def _show_page(self, page):
        cmds = self._cmds
        for candidate in (self._summary_page, self._progress_page, self._result_page):
            cmds.frameLayout(candidate, edit=True, manage=(candidate == page))

    def _close(self, *_args):
        cmds = self._cmds
        if cmds.window(self._WINDOW, exists=True):
            cmds.deleteUI(self._WINDOW)

    # ------------------------------------------------------------------
    # Summary page -- itemized pre-flight disclosure. Nothing is touched
    # until "Confirm & Install" (or a confirmed "Uninstall") is clicked.
    # ------------------------------------------------------------------

    def _build_summary_page(self):
        cmds = self._cmds
        summary = self._summary

        page = cmds.frameLayout(
            label="What will happen", labelVisible=True,
            borderStyle="etchedIn", marginWidth=16, marginHeight=12,
        )
        cmds.columnLayout(adjustableColumn=True, rowSpacing=8)

        text = "\n".join(self._describe_summary())
        cmds.scrollField(text=text, editable=False, wordWrap=True, height=200)

        conflict = summary.get("mod_file_conflict")
        if conflict:
            # Hard block: no confirm option offered for this case, install
            # or uninstall -- a .mod ControlMe does not own is not ours to
            # touch either way.
            cmds.separator(height=6, style="none")
            cmds.text(
                label="✕  Cannot install: {0}".format(conflict["reason"]),
                align="left", wordWrap=True, backgroundColor=_ERROR,
            )
            cmds.separator(height=10, style="none")
            cmds.rowLayout(numberOfColumns=1, columnAlign=(1, "right"))
            cmds.button(label="Close", width=90, command=self._close)
            cmds.setParent("..")
        else:
            cmds.separator(height=10, style="none")
            columns = 3 if self._has_existing_install() else 2
            cmds.rowLayout(
                numberOfColumns=columns,
                columnAlign=[(i, "right") for i in range(1, columns + 1)],
                columnAttach=[(i, "both", 4) for i in range(1, columns + 1)],
            )
            cmds.button(label="Cancel", width=90, command=self._close)
            if self._has_existing_install():
                cmds.button(
                    label="Uninstall", width=100, backgroundColor=_WARN,
                    command=self._confirm_uninstall,
                )
            cmds.button(
                label="Confirm && Install", width=140, backgroundColor=_ACCENT,
                command=self._start_install,
            )
            cmds.setParent("..")

        cmds.setParent("..")  # pop inner column -> frame
        cmds.setParent("..")  # pop frame -> body
        return page

    def _describe_summary(self):
        summary = self._summary
        lines = ["→  Install to: {0}".format(summary["target_payload_dir"])]
        if summary["will_replace_version"]:
            lines.append(
                "⚠  Version {0} is already installed and will be replaced "
                "(the live copy is kept until the new one validates)".format(
                    summary["version"]
                )
            )
        active = summary["active_version_before"]
        if active and active != summary["version"]:
            lines.append(
                "→  .mod will move from v{0} to v{1}".format(active, summary["version"])
            )
        legacy = summary["legacy_installs"]
        if legacy:
            lines.append(
                "⚠  {0} legacy per-Maya-version install(s) found and will be "
                "removed:".format(len(legacy))
            )
            for location in legacy:
                lines.append("       {0}".format(location))
        lines.append("✓  A ControlMe shelf button will be added or updated.")
        return lines

    # ------------------------------------------------------------------
    # Progress page -- a real progress bar with a per-file log (install
    # only; uninstall has no per-file copy step to show progress for).
    # ------------------------------------------------------------------

    def _build_progress_page(self):
        cmds = self._cmds
        page = cmds.frameLayout(
            label="Installing…", labelVisible=True,
            borderStyle="etchedIn", marginWidth=16, marginHeight=12,
        )
        cmds.columnLayout(adjustableColumn=True, rowSpacing=8)

        self._progress_status = cmds.text(
            label="Copying files…", align="left", font="boldLabelFont",
        )
        self._bar = cmds.progressBar(maxValue=100, height=22, width=440)
        self._log = cmds.scrollField(
            text="", editable=False, wordWrap=False, height=220,
            font="fixedWidthFont",
        )
        self._error_text = cmds.text(
            label="", align="left", wordWrap=True, visible=False,
            backgroundColor=_ERROR,
        )
        self._progress_close_row = cmds.rowLayout(
            numberOfColumns=1, columnAlign=(1, "right"), visible=False,
        )
        cmds.button(label="Close", width=90, command=self._close)
        cmds.setParent("..")  # pop close row -> inner column

        cmds.setParent("..")  # pop inner column -> frame
        cmds.setParent("..")  # pop frame -> body
        return page

    def _on_file(self, relpath, index, total):
        cmds = self._cmds
        pct = int(index * 100 / total) if total else 100
        cmds.text(
            self._progress_status, edit=True,
            label="Copying {0}/{1}  —  {2}".format(index, total, relpath),
        )
        cmds.progressBar(self._bar, edit=True, progress=pct)
        existing = cmds.scrollField(self._log, query=True, text=True) or ""
        cmds.scrollField(self._log, edit=True, text=existing + relpath + "\n")
        # Maya's UI is single-threaded: this is what pumps events between
        # files so the bar and log actually redraw during the copy, the
        # same role QApplication.processEvents() would play in a Qt wizard.
        cmds.refresh(force=True)

    def _start_install(self, *_args):
        self._show_page(self._progress_page)
        installer = self._installer
        try:
            install_dir = installer.install_payload(
                self._src_dir, self._modules_dir, self._version,
                on_file=self._on_file,
            )
            mod_path = installer.activate(self._modules_dir, self._version)
            legacy_removed = []
            if self._summary["legacy_installs"]:
                legacy_removed = installer.purge_per_version_installs()
            self._create_shelf_button_fn()
        except installer.InstallError as error:
            self._show_error(str(error))
            return

        self._result_mode = "install"
        self._result = {
            "version": self._version,
            "install_dir": install_dir,
            "mod_path": mod_path,
            "legacy_removed": legacy_removed,
        }
        self._show_result()

    def _show_error(self, message):
        cmds = self._cmds
        cmds.text(
            self._progress_status, edit=True, label="Install failed",
        )
        cmds.text(
            self._error_text, edit=True,
            label="✕  {0}".format(message), visible=True,
        )
        cmds.rowLayout(self._progress_close_row, edit=True, visible=True)

    # ------------------------------------------------------------------
    # Uninstall -- confirmed via a native confirmDialog (a destructive,
    # hard-to-reverse action gets its own explicit yes/no, same pattern
    # used elsewhere in this codebase) rather than a fourth wizard page.
    # ------------------------------------------------------------------

    def _confirm_uninstall(self, *_args):
        cmds = self._cmds
        summary = self._summary
        locations = [summary["target_modules_dir"]] + summary["legacy_installs"]
        answer = cmds.confirmDialog(
            title="Uninstall ControlMe?",
            message=(
                "This will remove the ControlMe module from:\n"
                + "\n".join("  • {0}".format(loc) for loc in locations)
                + "\n\n…plus any ControlMe shelf button and the legacy "
                "ControlMe line in userSetup.py (if present).\n\n"
                "Your shape library and logs are not touched."
            ),
            button=["Uninstall", "Cancel"],
            defaultButton="Cancel",
            cancelButton="Cancel",
            dismissString="Cancel",
        )
        if answer == "Uninstall":
            self._run_uninstall()

    def _run_uninstall(self):
        installer = self._installer
        targets = [installer.global_modules_dir()]
        targets += [installer.modules_dir(v) for v in installer.find_maya_versions()]

        removed_locations = sum(
            1 for m in targets if installer.remove_controlme_from(m)
        )
        removed_buttons = self._remove_shelf_buttons_fn()
        removed_usersetup = installer.clean_legacy_usersetup()

        self._result_mode = "uninstall"
        self._result = {
            "removed_locations": removed_locations,
            "removed_buttons": removed_buttons,
            "removed_usersetup": removed_usersetup,
        }
        self._show_result()

    # ------------------------------------------------------------------
    # Result page -- static summary of what actually happened, install or
    # uninstall.
    # ------------------------------------------------------------------

    def _build_result_page(self):
        cmds = self._cmds
        page = cmds.frameLayout(
            label="Done", labelVisible=True,
            borderStyle="etchedIn", marginWidth=16, marginHeight=12,
        )
        cmds.columnLayout(adjustableColumn=True, rowSpacing=8)
        self._result_field = cmds.scrollField(
            text="", editable=False, wordWrap=True, height=260,
        )
        cmds.separator(height=8, style="none")
        cmds.rowLayout(numberOfColumns=1, columnAlign=(1, "right"))
        cmds.button(label="Done", width=90, backgroundColor=_ACCENT, command=self._close)
        cmds.setParent("..")  # pop button row -> inner column

        cmds.setParent("..")  # pop inner column -> frame
        cmds.setParent("..")  # pop frame -> body
        return page

    def _show_result(self):
        cmds = self._cmds
        if self._result_mode == "uninstall":
            lines = self._describe_uninstall_result()
            label = "ControlMe uninstalled"
        else:
            lines = self._describe_install_result()
            label = "ControlMe installed"
        cmds.frameLayout(self._result_page, edit=True, label=label)
        cmds.scrollField(self._result_field, edit=True, text="\n".join(lines))
        self._show_page(self._result_page)

    def _describe_install_result(self):
        result = self._result
        legacy_removed = result.get("legacy_removed") or []
        lines = [
            "✓  ControlMe v{0} installed.".format(result["version"]),
            "",
            "Module : {0}".format(result["install_dir"]),
            ".mod   : {0}".format(result["mod_path"]),
        ]
        if legacy_removed:
            lines.append(
                "Removed {0} legacy per-version install(s):".format(len(legacy_removed))
            )
            lines.extend("  {0}".format(loc) for loc in legacy_removed)
        lines.append("Shelf button added/updated on the active shelf.")
        lines.append("")
        lines.append("Your data (shape library + logs): {0}".format(_user_data_dir()))
        lines.append("(never touched by an install)")
        return lines

    def _describe_uninstall_result(self):
        result = self._result
        lines = [
            "✓  ControlMe uninstalled.",
            "",
            "Removed:",
            "  • module folder + .mod file from {0} location(s)".format(
                result["removed_locations"]
            ),
            "  • {0} shelf button(s)".format(result["removed_buttons"]),
            "  • legacy userSetup.py line: {0}".format(
                "yes" if result["removed_usersetup"] else "n/a"
            ),
            "",
            "Kept:",
            "  • your shape library and logs, in",
            "    {0}".format(_user_data_dir()),
            "",
            "Restart Maya so the .mod file fully unloads.",
        ]
        return lines
