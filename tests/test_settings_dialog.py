"""Tests for SettingsDialog — no Maya required."""
from __future__ import annotations

import pytest

from control_me.views.settings_dialog import SettingsDialog


@pytest.fixture
def dialog(qapp):
    widget = SettingsDialog()
    yield widget
    widget.close()


def test_is_non_modal(dialog):
    """Must never block using the panel underneath."""
    assert dialog.isModal() is False


def test_recentre_checkboxes_are_gone(dialog):
    """The dialog holds multipliers and nothing else.

    Both re-centre behaviours are unconditional in main_view.py now, so
    there is no checkbox to bind and no menu bar to bind it to -- the
    dialog no longer takes one.
    """
    assert not hasattr(dialog, "_recentre_selection_cb")
    assert not hasattr(dialog, "_recentre_ends_cb")


def test_multiplier_defaults(dialog):
    """Both start neutral, and now both mean the same thing by "1x".

    Move's used to default to 3 because its base travel was one scene unit
    -- barely visible on a normal rig -- so the multiplier was compensating
    for the base instead of amplifying it, and "1x" meant something
    different in each half of the dialog. The 3 moved into
    SLIDER_UNITS_PER_SPAN; 1x is "no amplification" in both now.
    """
    assert dialog.scale_multiplier_spin.value() == 1.0
    assert dialog.move_multiplier_spin.value() == 1.0
    assert dialog.rotate_multiplier_spin.value() == 1.0


def test_reset_button_returns_a_multiplier_to_neutral(dialog):
    """One click back to 1x — and the slider has to come with it, or the
    dialog would show an amplified handle over a neutral number."""
    dialog.scale_multiplier_spin.setValue(15.0)
    dialog.move_multiplier_spin.setValue(8.0)
    dialog.rotate_multiplier_spin.setValue(4.0)

    dialog.scale_multiplier_reset_btn.clicked.emit()
    dialog.move_multiplier_reset_btn.clicked.emit()
    dialog.rotate_multiplier_reset_btn.clicked.emit()

    assert dialog.scale_multiplier_spin.value() == 1.0
    assert dialog.move_multiplier_spin.value() == 1.0
    assert dialog.rotate_multiplier_spin.value() == 1.0
    assert dialog.scale_multiplier_slider.value() == 100
    assert dialog.move_multiplier_slider.value() == 100
    assert dialog.rotate_multiplier_slider.value() == 100


def test_multiplier_slider_and_spin_track_each_other(dialog):
    """Two views of one number: whichever the user reaches for, the other
    has to follow, or the dialog shows two different answers at once."""
    dialog.scale_multiplier_slider.setValue(500)
    assert dialog.scale_multiplier_spin.value() == pytest.approx(5.0)

    dialog.move_multiplier_spin.setValue(3.0)
    assert dialog.move_multiplier_slider.value() == 300


def test_max_inline_subshapes_defaults_to_50_with_no_upper_bound(dialog):
    """50 matches config.MAX_INLINE_SUBSHAPES's own first-run default --
    raising it further is the user's own call (see the spin box's
    tooltip), so there's no ceiling on the widget itself."""
    assert dialog.max_inline_subshapes_spin.value() == 50
    assert dialog.max_inline_subshapes_spin.minimum() == 1
    assert dialog.max_inline_subshapes_spin.maximum() >= 1_000_000


def test_mirror_token_fields_default_empty(dialog):
    """Empty by default -- main_view.py treats a blank pair as "use only
    Mirror's built-in L/R patterns", so an empty default changes nothing
    for a rig that never touches this section."""
    assert dialog.mirror_left_token_edit.text() == ""
    assert dialog.mirror_right_token_edit.text() == ""
    assert dialog.mirror_left_token_edit.placeholderText() == "_L"
    assert dialog.mirror_right_token_edit.placeholderText() == "_R"


def test_mirror_detect_button_exists(dialog):
    """The Detect button main_view.py wires to the presenter's scene scan."""
    assert dialog.mirror_detect_tokens_btn.text() == "Detect from scene"


def test_center_token_is_optional_and_buttons_use_the_accent_style(dialog):
    assert dialog.mirror_center_token_edit.text() == ""
    assert dialog.mirror_center_token_edit.placeholderText()
    for btn in (dialog.mirror_detect_tokens_btn,
                dialog.scale_multiplier_reset_btn,
                dialog.move_multiplier_reset_btn,
                dialog.rotate_multiplier_reset_btn):
        assert btn.property("accentBtn") is True


def test_multipliers_share_one_group_with_one_title(dialog):
    """Scale and Move live in a single "Multipliers" box, a row each, not
    in two bordered groups titled after the tool."""
    from control_me.compat import QtWidgets

    titles = [g.title() for g in dialog.findChildren(QtWidgets.QGroupBox)]
    assert titles.count("Multipliers") == 1
    assert not {"Scale", "Move", "Rotate"} & set(titles)

    box = next(g for g in dialog.findChildren(QtWidgets.QGroupBox)
               if g.title() == "Multipliers")
    for widget in (dialog.scale_multiplier_spin, dialog.scale_multiplier_slider,
                   dialog.move_multiplier_spin, dialog.move_multiplier_slider,
                   dialog.rotate_multiplier_spin, dialog.rotate_multiplier_slider):
        assert box.isAncestorOf(widget)


def test_sides_colors_have_no_reset_button(dialog):
    """The Color column of Sides is just the three swatches."""
    assert not hasattr(dialog, "side_colors_reset_btn")
    assert not hasattr(dialog, "reset_side_colors")


def test_color_presets_have_no_reset_button(dialog):
    """The Color presets box only points at Control Settings, where each
    preset is changed with a right-click."""
    assert not hasattr(dialog, "reset_presets_btn")
