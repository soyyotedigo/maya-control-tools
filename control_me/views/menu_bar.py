"""Main window menu bar — File / Settings / Help menus and their actions."""
from control_me.compat import QAction, QtCore, QtGui, QtWidgets


class MainMenuBar(QtWidgets.QMenuBar):
    """File/Settings/Help menu bar for the ControlMe main window.

    Exposes each action as a public attribute so the owning widget can
    wire up signal connections without reaching into the menu structure.

    "Settings" is a plain action, not a dropdown menu — it opens
    SettingsDialog (settings_dialog.py) instead, matching Rig Picker's own
    Settings dialog rather than the old Settings QMenu this replaced.

    Nothing here holds settings state any more. The two "Re-centre"
    checkboxes that used to live on this menu bar as QActions are gone:
    both behaviours are now unconditional in main_view.py, because the
    handle's position is only meaningful against the selection and travel
    it was captured on, and turning either off left the bar reading a
    number about controls the user had already left. Settings that are
    plain numbers (the Scale/Move multipliers) live on the dialog itself.

    Every QMenu and QAction here is built with an explicit constructor
    (``QtWidgets.QMenu(title, parent)`` / ``QAction(text, parent)``) and
    added with ``addMenu(menu)``/``addAction(action)``, never the
    ``addMenu(str)``/``addAction(str)`` factory overloads. Reproduced
    live: an action created via the factory overload -- even stored as
    a ``self.x_action`` attribute and signal-connected -- would raise
    "Internal C++ object already deleted" the moment anything touched
    it after a reload, because PySide's ownership tracking didn't
    treat it as C++-parented. The explicit-constructor form doesn't
    have that problem.
    """

    def __init__(self, parent=None):
        super().__init__(parent)

        self.file_menu = QtWidgets.QMenu("File", self)
        self.addMenu(self.file_menu)
        self.export_db_action = QAction("Export Database…", self.file_menu)
        self.file_menu.addAction(self.export_db_action)
        self.import_db_action = QAction("Import Database…", self.file_menu)
        self.file_menu.addAction(self.import_db_action)
        self.file_menu.addSeparator()
        self.save_scene_ctrls_action = QAction("Save Scene Controls…", self.file_menu)
        self.file_menu.addAction(self.save_scene_ctrls_action)
        self.save_selected_ctrls_action = QAction("Save Selected Controls…", self.file_menu)
        self.file_menu.addAction(self.save_selected_ctrls_action)
        self.load_scene_ctrls_action = QAction("Load Scene Controls…", self.file_menu)
        self.file_menu.addAction(self.load_scene_ctrls_action)

        # Undo/Redo for the shape LIBRARY (Join, Combine, Rename, Delete,
        # colours...). Scene edits stay on Maya's own Edit > Undo.
        self.edit_menu = QtWidgets.QMenu("Edit", self)
        self.addMenu(self.edit_menu)
        self.undo_library_action = QAction("Undo Library", self.edit_menu)
        self.undo_library_action.setShortcut(QtGui.QKeySequence("Ctrl+Z"))
        self.undo_library_action.setShortcutContext(QtCore.Qt.WidgetShortcut)
        self.edit_menu.addAction(self.undo_library_action)
        self.redo_library_action = QAction("Redo Library", self.edit_menu)
        self.redo_library_action.setShortcut(QtGui.QKeySequence("Ctrl+Shift+Z"))
        self.redo_library_action.setShortcutContext(QtCore.Qt.WidgetShortcut)
        self.edit_menu.addAction(self.redo_library_action)

        self.view_menu = QtWidgets.QMenu("View", self)
        self.addMenu(self.view_menu)
        self.expand_all_action = QAction("Expand All Sub-shapes", self.view_menu)
        self.view_menu.addAction(self.expand_all_action)
        self.collapse_all_action = QAction("Collapse All Sub-shapes", self.view_menu)
        self.view_menu.addAction(self.collapse_all_action)

        # Panel visibility -- same three toggles as the Settings dialog's
        # "Panel visibility" group (still there too); kept in sync both
        # ways in main_view.py's create_connections, since the user wants
        # these reachable from View instead of only from Settings. Listed
        # directly under a "Panel View" section header in this same
        # menu, not a nested submenu -- the user explicitly asked for
        # the flat layout over the submenu this started as.
        self.view_menu.addSeparator()
        self.panel_view_header_action = QAction("Panel View", self.view_menu)
        self.panel_view_header_action.setEnabled(False)
        self.view_menu.addAction(self.panel_view_header_action)
        self.show_search_action = QAction("Search bar", self.view_menu)
        self.show_search_action.setCheckable(True)
        self.show_search_action.setChecked(True)
        self.view_menu.addAction(self.show_search_action)
        self.show_preview_action = QAction("Shape preview", self.view_menu)
        self.show_preview_action.setCheckable(True)
        self.show_preview_action.setChecked(True)
        self.view_menu.addAction(self.show_preview_action)
        self.show_control_settings_action = QAction(
            "Control Settings", self.view_menu
        )
        self.show_control_settings_action.setCheckable(True)
        self.show_control_settings_action.setChecked(True)
        self.view_menu.addAction(self.show_control_settings_action)

        self.settings_action = QAction("Settings", self)
        self.addAction(self.settings_action)

        self.help_menu = QtWidgets.QMenu("Help", self)
        self.addMenu(self.help_menu)
        self.open_log_action = QAction("Open Log File", self.help_menu)
        self.help_menu.addAction(self.open_log_action)
        self.help_menu.addSeparator()
        self.about_action = QAction("About", self.help_menu)
        self.help_menu.addAction(self.about_action)
