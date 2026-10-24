"""ControlMe's Settings window — a single-page counterpart to Rig
Picker's own Settings dialog.

Rig Picker's version uses a sidebar of categories over several pages,
matching Maya's own Preferences window — worth doing once a tool has
enough settings to organize that way. ControlMe has a handful today (two
multipliers), so this is one page, no sidebar; the point being matched
is "Settings opens a window", not the category chrome around it.

The multipliers are plain numbers with no QAction shape to bind to, so
they live here and main_view.py reads them directly. This dialog holds
no other state: the "Re-centre" checkboxes it used to carry were removed
once both behaviours became unconditional.

Non-modal and built once: closing it hides rather than destroys it, so
reopening shows the same window with whatever was last set, the same
"nothing to commit, nothing to discard" shape a live-applying settings
menu already had.
"""
from __future__ import annotations

from control_me.compat import QtCore, QtWidgets
from control_me.config import DEFAULT_SIDE_COLORS
from control_me.views.widgets import ColorSwatch

# Two-decimal spinboxes, so the slider works in hundredths internally --
# a QSlider only ever holds an int.
_SLIDER_RESOLUTION = 100


def _link_slider_to_spin(
    slider: QtWidgets.QSlider, spin: QtWidgets.QDoubleSpinBox
) -> None:
    """Two-way bind a slider to a spinbox's value, in hundredths.

    Dragging is the point of this pairing -- a big range (0.5x to 500x is
    a realistic edit) is exactly what a spinbox's type-a-number field
    already handles well, but it can't be dragged. The slider's own span
    is deliberately narrower than the spin's full range (see the ranges
    each is constructed with below): it covers what a drag is actually
    for -- the common middle -- while typing still reaches the extremes
    a slider that wide would make imprecise to drag to anyway.
    """
    slider.valueChanged.connect(
        lambda v: spin.setValue(v / _SLIDER_RESOLUTION)
        if abs(spin.value() - v / _SLIDER_RESOLUTION) > 1e-9
        else None
    )

    def _spin_changed(value: float) -> None:
        tick = int(round(value * _SLIDER_RESOLUTION))
        if slider.value() != tick:
            slider.blockSignals(True)
            # A value outside the slider's own (narrower) span just pins
            # the handle at whichever end is closest -- the spin is still
            # the source of truth, this is only the handle's own display.
            slider.setValue(max(slider.minimum(), min(slider.maximum(), tick)))
            slider.blockSignals(False)

    spin.valueChanged.connect(_spin_changed)
    _spin_changed(spin.value())


class SettingsDialog(QtWidgets.QDialog):
    # Created by _add_multiplier, one trio per tool.
    scale_multiplier_spin: QtWidgets.QDoubleSpinBox
    scale_multiplier_slider: QtWidgets.QSlider
    scale_multiplier_reset_btn: QtWidgets.QPushButton
    move_multiplier_spin: QtWidgets.QDoubleSpinBox
    move_multiplier_slider: QtWidgets.QSlider
    move_multiplier_reset_btn: QtWidgets.QPushButton
    rotate_multiplier_spin: QtWidgets.QDoubleSpinBox
    rotate_multiplier_slider: QtWidgets.QSlider
    rotate_multiplier_reset_btn: QtWidgets.QPushButton

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("ControlMe Settings")
        # Non-modal: must never block using the panel underneath, and
        # closing it should just hide it (Qt's default here) so every
        # field stays a live widget across repeated open/close instead of
        # being rebuilt each time.
        self.setModal(False)

        # One multiplier per section, replacing the min/max pair these used
        # to be. Two bounds asked the user to think about a range they
        # never actually wanted to cap -- what they wanted was "make the
        # same input do more". A multiplier says that in one number.
        #
        # These have no QAction equivalent -- unlike everything else in
        # this dialog -- so main_view.py reads them directly instead of
        # going through MainMenuBar. No up/down buttons: a multiplier
        # jumps by orders of magnitude (1x to 100x is a realistic edit),
        # so clicking an arrow one step at a time is the wrong gesture --
        # drag the slider beside it, or type the number.
        # 1x means "no amplification" for all three. Move used to default to
        # 3 because its base travel was one scene unit -- barely visible on
        # a normal rig -- so the multiplier was doing the base's job;
        # SLIDER_UNITS_PER_SPAN carries the 3 now.
        self._add_multiplier("scale", (
            "Amplifies the panel's Scale — both the slider and what you\n"
            "type. At 10x, typing 2 applies 20x, and the same slider drag\n"
            "scales far more than it would at 1x. Leave at 1x for none."
        ))
        self._add_multiplier("move", (
            "Multiplies the panel's Move distance — both what you type and\n"
            "how far one full slider drag travels, since they are the same\n"
            "distance shown two ways. A full drag is 3 units at 1x, so 10x\n"
            "makes it 30. Leave at 1x for none."
        ))
        self._add_multiplier("rotate", (
            "Multiplies how far one full Rotate slider drag turns: half a\n"
            "turn (180°) at 1x, so 2x makes it a full turn. Only the slider\n"
            "-- an angle you type is applied exactly as typed. Leave at 1x\n"
            "for none."
        ))

        # One box for every multiplier: a row per tool, so a new one is a
        # row, not another bordered group with its own title.
        multipliers_group = QtWidgets.QGroupBox("Multipliers")
        multipliers_grid = QtWidgets.QGridLayout(multipliers_group)
        for row, name in enumerate(("scale", "move", "rotate")):
            multipliers_grid.addWidget(QtWidgets.QLabel(name.title() + ":"), row, 0)
            multipliers_grid.addWidget(getattr(self, f"{name}_multiplier_spin"), row, 1)
            multipliers_grid.addWidget(getattr(self, f"{name}_multiplier_slider"), row, 2)
            multipliers_grid.addWidget(getattr(self, f"{name}_multiplier_reset_btn"), row, 3)
        multipliers_grid.setColumnStretch(2, 1)

        # Panel visibility -- main_view.py owns the actual show/hide and
        # persistence (these are plain QCheckBox with no state of their
        # own beyond what main_view restores into them), same split as
        # the multipliers above: this dialog is just where the control
        # lives.
        self.show_search_cb = QtWidgets.QCheckBox("Search bar")
        self.show_search_cb.setChecked(True)
        self.show_search_cb.setToolTip(
            "Show the outliner's search box and its list of controls.\n"
            "Unchecking it hides both but does not clear an active search."
        )
        self.show_preview_cb = QtWidgets.QCheckBox("Shape preview")
        self.show_preview_cb.setChecked(True)
        self.show_preview_cb.setToolTip(
            "Show the rotatable shape preview below the outliner's list."
        )
        self.show_control_settings_cb = QtWidgets.QCheckBox("Control Settings")
        self.show_control_settings_cb.setChecked(True)
        self.show_control_settings_cb.setToolTip(
            "Show the Control Settings panel (Scale/Move/Rotate/Tools) below the\n"
            "thumbnail grid."
        )

        panels_group = QtWidgets.QGroupBox("Panel visibility")
        panels_layout = QtWidgets.QVBoxLayout(panels_group)
        panels_layout.addWidget(self.show_search_cb)
        panels_layout.addWidget(self.show_preview_cb)
        panels_layout.addWidget(self.show_control_settings_cb)

        # How many sub-shapes/curves is reasonable to inline-expand (or
        # capture into one shape from a Maya selection) before Sub-shapes
        # refuses/warns instead -- see config.MAX_INLINE_SUBSHAPES's own
        # docstring for why the default is capped at all (a 5430-curve
        # accidental capture that made Expand All take 2+ seconds).
        # Raising it is a real request, not a bug: a legitimately large,
        # intentional multi-curve control (e.g. imported text/logo
        # geometry) can genuinely need more than 50 -- but it's still the
        # user's own call to make, since a much larger value brings back
        # the exact slowness this limit exists to avoid. No upper bound
        # on the spin box itself; the risk is explained instead of capped.
        self.max_inline_subshapes_spin = QtWidgets.QSpinBox()
        self.max_inline_subshapes_spin.setRange(1, 1_000_000)
        self.max_inline_subshapes_spin.setValue(50)
        self.max_inline_subshapes_spin.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self.max_inline_subshapes_spin.setToolTip(
            "Maximum sub-shapes/curves Sub-shapes will expand inline, or\n"
            "Create Control from Selection will capture, before warning\n"
            "or refusing. Default 50 is plenty for a normal control\n"
            "(FK/IK/Pole, that kind of thing).\n\n"
            "You can raise this at your own risk: a much larger value\n"
            "means expanding (or creating) a shape with that many curves\n"
            "can make the grid noticeably slow to render and Expand All\n"
            "take several seconds, since one thumbnail icon gets built\n"
            "per row. Only raise it if you actually intend to work with\n"
            "a shape that large."
        )
        subshapes_group = QtWidgets.QGroupBox("Sub-shapes")
        subshapes_layout = QtWidgets.QHBoxLayout(subshapes_group)
        subshapes_layout.addWidget(QtWidgets.QLabel("Inline-expand limit:"))
        subshapes_layout.addWidget(self.max_inline_subshapes_spin)
        subshapes_layout.addStretch()

        # Left/Right naming override for Mirror. Mirror already recognises
        # 8 built-in L/R patterns (mirror.py's _SIDE_TOKENS) -- this pair is
        # tried FIRST, and only falls through to those when it doesn't
        # match, so a rig with an unusual convention (e.g. "_izq"/"_der")
        # can still be mirrored without losing the built-in defaults.
        # Position-agnostic substring swap, like Rig Picker's own Mirror
        # Side fields -- no separate prefix/suffix/infix choice to make.
        self.mirror_left_token_edit = QtWidgets.QLineEdit()
        self.mirror_left_token_edit.setPlaceholderText("_L")
        self.mirror_left_token_edit.setToolTip(
            "Left-side naming token, tried before Mirror's built-in L/R\n"
            "patterns. Leave blank to use only the built-in patterns."
        )
        self.mirror_right_token_edit = QtWidgets.QLineEdit()
        self.mirror_right_token_edit.setPlaceholderText("_R")
        self.mirror_right_token_edit.setToolTip(
            "Right-side naming token, tried before Mirror's built-in L/R\n"
            "patterns. Leave blank to use only the built-in patterns."
        )
        self.mirror_detect_tokens_btn = QtWidgets.QPushButton("Detect")
        self.mirror_detect_tokens_btn.setToolTip(
            "Scan the scene's transform names and fill in the fields above\n"
            "with the L/R pair that has the most real counterparts in the\n"
            "scene. Still just fills in the fields -- edit them before\n"
            "closing if the guess is wrong."
        )

        # By side colours: one swatch per side, next to the token that names
        # that side. Centre's token is optional: blank means "every control
        # without a left/right token", filled means only names carrying it.
        self.side_color_swatches = {
            side: ColorSwatch(DEFAULT_SIDE_COLORS[side]) for side in ("l", "r", "c")
        }
        for side, name in (("l", "left"), ("r", "right"), ("c", "centre")):
            self.side_color_swatches[side].setToolTip(
                f"Colour the By side button gives {name} controls."
            )
        for swatch in self.side_color_swatches.values():
            swatch.setFixedSize(36, 28)
        self.mirror_center_token_edit = QtWidgets.QLineEdit()
        self.mirror_center_token_edit.setPlaceholderText("optional, e.g. C_")
        self.mirror_center_token_edit.setToolTip(
            "Centre naming token for By side. Leave blank and every control\n"
            "without a Left/Right token counts as centre. Fill it in and only\n"
            "controls whose name contains it are coloured as centre."
        )
        self.mirror_detect_tokens_btn.setText("Detect from scene")
        self.mirror_detect_tokens_btn.setProperty("accentBtn", True)

        mirror_group = QtWidgets.QGroupBox("Sides")
        mirror_grid = QtWidgets.QGridLayout(mirror_group)
        mirror_grid.setHorizontalSpacing(8)
        mirror_grid.setVerticalSpacing(8)

        def header(text):
            label = QtWidgets.QLabel(text.upper())
            label.setStyleSheet("color: #a8a8a8; font-size: 10px;")
            return label

        mirror_grid.addWidget(header("Side"), 0, 0)
        mirror_grid.addWidget(header("Name token"), 0, 1)
        mirror_grid.addWidget(header("Color"), 0, 2, QtCore.Qt.AlignRight)

        for row, (label, edit, side) in enumerate((
            ("Left", self.mirror_left_token_edit, "l"),
            ("Right", self.mirror_right_token_edit, "r"),
            ("Center", self.mirror_center_token_edit, "c"),
        ), start=1):
            mirror_grid.addWidget(QtWidgets.QLabel(label), row, 0)
            mirror_grid.addWidget(edit, row, 1)
            mirror_grid.addWidget(
                self.side_color_swatches[side], row, 2, QtCore.Qt.AlignRight
            )
        center_hint = QtWidgets.QLabel(
            "Blank: every control without a Left / Right token counts as "
            "center. Filled: only controls whose name has this token are colored."
        )
        center_hint.setWordWrap(True)
        center_hint.setMinimumHeight(46)  # three wrapped lines; a grid cell does not grow it
        center_hint.setStyleSheet("color: #a8a8a8; font-size: 11px;")
        mirror_grid.addWidget(center_hint, 4, 1, 1, 2)

        divider = QtWidgets.QFrame()
        divider.setFrameShape(QtWidgets.QFrame.HLine)
        divider.setStyleSheet("color: #555;")
        mirror_grid.addWidget(divider, 5, 0, 1, 3)
        buttons_row = QtWidgets.QHBoxLayout()
        buttons_row.addWidget(self.mirror_detect_tokens_btn)
        buttons_row.addStretch()
        mirror_grid.addLayout(buttons_row, 6, 0, 1, 3)
        mirror_grid.setColumnStretch(1, 1)

        # The eight one-click colours of Control Settings are edited there
        # (right-click one); this box only points at them.
        presets_group = QtWidgets.QGroupBox("Color presets")
        presets_layout = QtWidgets.QHBoxLayout(presets_group)
        hint = QtWidgets.QLabel("Right-click a preset in Control Settings to change it.")
        hint.setStyleSheet("color: #a8a8a8;")
        presets_layout.addWidget(hint, 1)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(multipliers_group)
        layout.addWidget(panels_group)
        layout.addWidget(subshapes_group)
        layout.addWidget(mirror_group)
        layout.addWidget(presets_group)
        layout.addStretch()

        close_row = QtWidgets.QHBoxLayout()
        close_row.addStretch()
        close_button = QtWidgets.QPushButton("Close")
        close_button.setProperty("accentBtn", True)
        close_button.clicked.connect(self.close)
        close_row.addWidget(close_button)
        layout.addLayout(close_row)

    def _add_multiplier(self, name: str, tooltip: str) -> None:
        """Create ``<name>_multiplier_spin`` / ``_slider`` / ``_reset_btn``.

        No up/down buttons on the spin: a multiplier jumps by orders of
        magnitude (1x to 100x is a realistic edit), so clicking an arrow
        one step at a time is the wrong gesture -- drag the slider beside
        it, or type the number. The slider's span (0.01x..20x) is narrower
        than the spin's on purpose: it covers what a drag is for, while
        typing still reaches the extremes. The reset button goes back to
        1x; setting the spin is enough, since the slider follows it and
        main_view.py already listens to valueChanged to push and persist.
        "R" is sized and labelled like the panel's own reset buttons so it
        means the same thing in both windows.
        """
        spin = QtWidgets.QDoubleSpinBox()
        spin.setRange(0.01, 1000.0)
        spin.setDecimals(2)
        spin.setValue(1.0)
        spin.setSuffix(" x")
        spin.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        spin.setToolTip(tooltip)

        slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        slider.setRange(1, 2000)  # 0.01x .. 20.00x
        _link_slider_to_spin(slider, spin)

        reset_btn = QtWidgets.QPushButton("R")
        reset_btn.setProperty("accentBtn", True)
        reset_btn.setProperty("compactBtn", True)
        reset_btn.setFixedSize(26, 24)
        reset_btn.setToolTip("Back to 1x — no amplification.")
        reset_btn.clicked.connect(lambda: spin.setValue(1.0))

        setattr(self, f"{name}_multiplier_spin", spin)
        setattr(self, f"{name}_multiplier_slider", slider)
        setattr(self, f"{name}_multiplier_reset_btn", reset_btn)

    def side_colors(self) -> dict:
        """The By side colours as ``{"l": rgb, "r": rgb, "c": rgb}``."""
        return {side: tuple(sw.color) for side, sw in self.side_color_swatches.items()}

    def set_side_colors(self, colors: dict) -> None:
        """Show *colors* on the swatches (silently; no change signal)."""
        for side, rgb in colors.items():
            if side in self.side_color_swatches:
                self.side_color_swatches[side].set_color(tuple(rgb))
