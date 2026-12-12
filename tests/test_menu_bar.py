"""Tests for MainMenuBar — no Maya required."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from control_me.views.menu_bar import MainMenuBar


@pytest.fixture
def menu_bar(qapp):
    widget = MainMenuBar()
    yield widget
    widget.close()


def _action_text(action):
    """Compat shim: real Qt exposes ``QAction.text()`` as a method; the
    headless test stub (used when PySide2/6 isn't installed) stores it as
    a plain attribute instead."""
    text = action.text
    return text() if callable(text) else text


def test_settings_is_a_plain_action_not_a_dropdown_menu(menu_bar):
    """Settings opens SettingsDialog now instead of dropping down a menu
    (update/settings-into-dialog) -- pins that it stays a bare QAction."""
    assert _action_text(menu_bar.settings_action) == "Settings"
    assert menu_bar.settings_action.menu() is None


def test_exposes_all_actions(menu_bar):
    assert _action_text(menu_bar.export_db_action) == "Export Database…"
    assert _action_text(menu_bar.import_db_action) == "Import Database…"
    assert _action_text(menu_bar.save_scene_ctrls_action) == "Save Scene Controls…"
    assert _action_text(menu_bar.load_scene_ctrls_action) == "Load Scene Controls…"
    assert _action_text(menu_bar.open_log_action) == "Open Log File"
    assert _action_text(menu_bar.about_action) == "About"


# ---------------------------------------------------------------------------
# Settings the menu bar no longer holds
# ---------------------------------------------------------------------------

class TestSettingsMenu:
    def test_recentre_settings_are_gone(self, menu_bar):
        """Both re-centre behaviours are unconditional now, so the menu
        bar holds no state for them.

        Their OFF states were never a preference: the handle's position is
        a reading about the selection and travel it was captured on, so
        keeping it across a selection change showed a number about controls
        the user had already left. Removing them also removed the whole
        findChildren/_resolve_action workaround, which only existed so this
        state could be read back safely once docked in a workspaceControl.
        """
        for name in (
            "recentre_on_selection_action",
            "recentre_at_ends_action",
            "is_recentre_on_selection",
            "is_recentre_at_ends",
            "set_recentre_on_selection",
            "set_recentre_at_ends",
        ):
            assert not hasattr(menu_bar, name), name

    def test_scale_step_is_gone(self, menu_bar):
        """The Fine/Normal/Coarse presets were removed in favour of the
        Scale multiplier — both answered "the slider does too little", and
        keeping two settings for one question is what made this dialog
        hard to read. Nothing should be left holding that state."""
        assert not hasattr(menu_bar, "scale_step_actions")
        assert not hasattr(menu_bar, "scale_step_group")
        assert not hasattr(menu_bar, "scale_step")
