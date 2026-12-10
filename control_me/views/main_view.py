"""
Main window — wires together the outliner, image grid, toolbar, and Maya ops.
"""

from __future__ import annotations

import logging
import math
import os
from typing import Any

from control_me.compat import QtCore, QtGui, QtWidgets
from control_me.config import (
    AUTHOR,
    ICONS_DIR,
    MAX_INLINE_SUBSHAPES,
    MIN_HEIGHT,
    MIN_WIDTH,
    SETTINGS_KEY,
    VERSION,
    WINDOW_TITLE,
    WORKSPACE_CONTROL_NAME,
)
from control_me.logging_config import log, log_shutdown
from control_me.model.shape_data import (
    JoinCurvesResult,
    curve_count,
    decode_color,
    shape_labels,
)
from control_me.model.shape_service import LibraryChangedElsewhere, ShapeService
from control_me.presenter.control_presenter import (
    SLIDER_DEGREES_PER_SPAN,
    SLIDER_SPAN,
    ControlPresenter,
    slider_move_distance,
    slider_rotate_degrees,
    slider_scale_factor,
)
from control_me.views.base_shape_list import CURVE_ROLE, glyph_icon
from control_me.views.groups_view import OutlinerWidget
from control_me.views.images_view import ImageView
from control_me.views.maya_integration import (
    install_selection_watch,
    install_undo_watch,
    install_viewport_drop,
    maya_main_window,
    remove_selection_watch,
    remove_undo_watch,
    show_as_workspace_control,  # noqa: F401 — re-exported for launcher.py / install_control_me.py
    watches_alive,
)
from control_me.views.menu_bar import MainMenuBar
from control_me.views.settings_dialog import SettingsDialog
from control_me.views.toolbar_group import CollapsibleToolGroup
from control_me.views.widgets import ColorSwatch

# Hard limits on what a manual Scale/Move entry can ever apply, after the
# Settings multiplier is folded in. Deliberately NOT configurable: these
# exist only so a typo (or a multiplier left at 50x from yesterday) cannot
# silently apply an absurd transform. A value outside them is dropped, not
# clamped -- see _scale_apply_manual for why.
SCALE_LIMITS = (0.01, 1000.0)
MOVE_LIMITS = (-100_000.0, 100_000.0)
ROTATE_LIMITS = (-3600.0, 3600.0)

# Width of the row captions in Control Settings (Size, Rot 90°, Color...),
# so the buttons of every row start on the same vertical line.
_QUICK_LABEL_WIDTH = 46

# Axis letter colours (X red, Y green, Z blue) on the Rot 90° buttons.
_AXIS_TEXT_COLORS = {"X": "#f08a8a", "Y": "#8fd68f", "Z": "#8cbcf0"}

# One-click colours of the Control Settings colour row (name, 0-1 RGB).
_COLOR_PRESETS = (
    ("Red", (0.90, 0.29, 0.29)),
    ("Orange", (0.90, 0.54, 0.23)),
    ("Yellow", (0.90, 0.78, 0.29)),
    ("Green", (0.29, 0.78, 0.42)),
    ("Cyan", (0.29, 0.78, 0.90)),
    ("Blue", (0.29, 0.48, 0.90)),
    ("Purple", (0.60, 0.36, 0.90)),
    ("White", (0.93, 0.93, 0.93)),
)

# Toolbar buttons are icon-only; the tooltip carries the meaning.
# Sizes match Rig Picker's toolbar so the two tools read as one family.
_TOOLBAR_BTN_SIZE = QtCore.QSize(30, 30)
# 24x24 matches Maya's own status-line icon convention. These icons are
# hollow outlines where Rig Picker's are solid silhouettes, so they carry
# measurably less ink at the same size (mean alpha 68-85 against its 95)
# and read smaller regardless of the QSize picked here -- drawing them
# filled is the real fix for that gap, not the icon size.
_TOOLBAR_ICON_SIZE = QtCore.QSize(24, 24)
# Button height (30) plus the row's own 4px top and bottom margins. No
# allowance for a horizontal scrollbar: that bar is hidden, so reserving
# height for it just padded the row.
_TOOLBAR_ROW_HEIGHT = 38

# Create/Replace/Duplicate/Remove use the project's own bold PNGs (drawn to
# fill their canvas like Rig Picker's icons) instead of Maya's thin, heavily
# padded resource glyphs — those read noticeably smaller than Rig Picker's at
# the same QSize even though the icon/button dimensions match.
_ICON_DUPLICATE = ICONS_DIR / "controls" / "duplicate.png"
_ICON_REMOVE = ICONS_DIR / "controls" / "remove.png"
_ICON_COMBINE = ICONS_DIR / "controls" / "combine.png"


def _replace_name_icon() -> QtGui.QIcon:
    """Pencil glyph for "Replace name" -- drawn, not loaded from disk.

    A line pencil (light ink, like the other Control Settings glyphs) over
    a short underline: "writes a name". Replaced a filled amber pencil that
    clashed with the outline icons around it. Picked live from a sheet of
    variants; pairs with _replace_color_icon.
    """
    box = 24
    pixmap = QtGui.QPixmap(box, box)
    pixmap.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    pen = QtGui.QPen(QtGui.QColor("#dddddd"))
    pen.setWidthF(1.4)
    pen.setJoinStyle(QtCore.Qt.RoundJoin)
    pen.setCapStyle(QtCore.Qt.RoundCap)
    painter.setPen(pen)
    P = QtCore.QPointF
    painter.save()
    painter.translate(12, 11.5)
    painter.rotate(-45)
    # Body, tip and the ferrule line across the body's top.
    painter.drawRoundedRect(QtCore.QRectF(-2.2, -9, 4.4, 14), 1, 1)
    painter.drawPolygon(QtGui.QPolygonF([P(-2.2, 5), P(2.2, 5), P(0, 9)]))
    painter.drawLine(P(-2.2, -5.5), P(2.2, -5.5))
    painter.restore()
    painter.drawLine(P(14, 20.5), P(21, 20.5))
    painter.end()
    return QtGui.QIcon(pixmap)


def _replace_color_icon() -> QtGui.QIcon:
    """Three overlapping rings (red, green, blue) for "Replace color".

    Rings rather than a filled drop: the old drop was the panel's highlight
    blue, the very colour a checked toggle turns, so it vanished the moment
    it was switched on. The blue here is a lighter sky blue, and every ring
    stays readable on the highlight fill. See _replace_name_icon.
    """
    box = 24
    pixmap = QtGui.QPixmap(box, box)
    pixmap.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.setBrush(QtCore.Qt.NoBrush)
    for color, (x, y) in (
        ("#e8706a", (9.2, 9.4)),
        ("#6fbf73", (14.8, 9.4)),
        ("#6fb0e0", (12.0, 14.4)),
    ):
        pen = QtGui.QPen(QtGui.QColor(color))
        pen.setWidthF(1.6)
        painter.setPen(pen)
        painter.drawEllipse(QtCore.QPointF(x, y), 5.6, 5.6)
    painter.end()
    return QtGui.QIcon(pixmap)


def _option_icon(kind: str) -> QtGui.QIcon:
    """Small line glyph for an icon-only option toggle in Control Settings.

    ``"center"`` (a ring with a dot: pivot on the shape's own centroid),
    ``"together"`` (two overlapping squares: the selection as one group),
    ``"pivot"`` (a crosshair: snap the shape onto its pivot) or
    ``"pivot_to_shape"`` (a crosshair inside a dashed outline: bring the
    pivot to the shape instead). These
    replaced the "Scale from center"/"Scale together"/"Center on pivot"/
    "Rotate from center" labels so each operation fits on one row; the
    tooltip carries the name.
    """
    box = 16
    pixmap = QtGui.QPixmap(box, box)
    pixmap.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    pen = QtGui.QPen(QtGui.QColor("#dddddd"))
    pen.setWidthF(1.3)
    painter.setPen(pen)
    if kind == "center":
        painter.drawEllipse(QtCore.QRectF(2.5, 2.5, 11, 11))
        painter.setBrush(QtGui.QColor("#dddddd"))
        painter.drawEllipse(QtCore.QRectF(6.6, 6.6, 2.8, 2.8))
    elif kind == "together":
        painter.drawRect(QtCore.QRectF(2.5, 2.5, 7, 7))
        painter.drawRect(QtCore.QRectF(6.5, 6.5, 7, 7))
    elif kind == "copy_shape":
        # source ring -> arrow -> filled target
        painter.drawEllipse(QtCore.QRectF(1.5, 5.0, 6, 6))
        painter.drawLine(QtCore.QPointF(8.5, 8), QtCore.QPointF(11.0, 8))
        painter.drawLine(QtCore.QPointF(9.5, 6.4), QtCore.QPointF(11.2, 8))
        painter.drawLine(QtCore.QPointF(9.5, 9.6), QtCore.QPointF(11.2, 8))
        painter.setBrush(QtGui.QColor("#dddddd"))
        painter.drawEllipse(QtCore.QRectF(11.0, 6.0, 4, 4))
    elif kind == "match_size":
        # a small square growing into a big one
        painter.drawRect(QtCore.QRectF(1.5, 1.5, 13, 13))
        painter.setBrush(QtGui.QColor("#dddddd"))
        painter.drawRect(QtCore.QRectF(1.5, 8.5, 6, 6))
        painter.drawLine(QtCore.QPointF(8, 8), QtCore.QPointF(13, 3))
    elif kind == "by_side":
        # left half red, right half blue
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(*(round(c * 255) for c in _COLOR_PRESETS[0][1])))
        painter.drawPie(QtCore.QRectF(1.5, 1.5, 13, 13), 90 * 16, 180 * 16)
        painter.setBrush(QtGui.QColor(*(round(c * 255) for c in _COLOR_PRESETS[5][1])))
        painter.drawPie(QtCore.QRectF(1.5, 1.5, 13, 13), 270 * 16, 180 * 16)
    elif kind == "pivot_to_shape":
        dashed = QtGui.QPen(pen)
        dashed.setStyle(QtCore.Qt.DashLine)
        dashed.setDashPattern([2, 2])
        painter.setPen(dashed)
        painter.drawRect(QtCore.QRectF(1.5, 1.5, 13, 13))
        painter.setPen(pen)
        for a, b in (((8, 4.5), (8, 11.5)), ((4.5, 8), (11.5, 8))):
            painter.drawLine(QtCore.QPointF(*a), QtCore.QPointF(*b))
    else:  # "pivot"
        for a, b in (((8, 1.5), (8, 5)), ((8, 11), (8, 14.5)),
                     ((1.5, 8), (5, 8)), ((11, 8), (14.5, 8))):
            painter.drawLine(QtCore.QPointF(*a), QtCore.QPointF(*b))
        painter.drawEllipse(QtCore.QRectF(5.5, 5.5, 5, 5))
    painter.end()
    return QtGui.QIcon(pixmap)


class _JumpToClickSlider(QtWidgets.QSlider):
    """Jog bar: a slider whose rest position is the middle.

    Pressing anywhere on the groove picks the handle up and drags it from
    there, so a click that misses the handle is still the start of a
    gesture rather than a one-shot jump. It used to be the latter --
    press outside the handle synthesized press→setValue→release and
    swallowed the event, so the drag never began and the handle stopped
    following the mouse. The handle is 9px wide (measured in Maya 2026 --
    the 18 elsewhere in this file is its height), so missing it was easy,
    and the result read as the control slipping out from under the cursor.

    Press-and-release without moving still lands a single jump to the
    clicked value, which is the behaviour that replaced QSlider's default
    pageStep and is worth keeping.

    Within ``_GRAB_TOLERANCE`` of the handle the press grabs it where it
    already is instead of jumping: a near-miss means "drag this", not "go
    to exactly here". Beyond that the jump is clearly what was asked for.

    Once the press is taken, only the cursor's x matters -- straying
    vertically off a 20px-tall widget mid-drag is normal, and losing the
    gesture over it was part of the same complaint.

    ``paintEvent`` adds the detent marks under the groove. They are what
    tells the hand this control springs back: the handle leaves the notch
    and returns to it, so returning reads as the point rather than as the
    control losing your value. QSS cannot draw a tick at one position, so
    this has to be painted.
    """

    _DETENT_COLOR = "#616161"   # Maya's Light role
    _NEUTRAL = 0
    # Pixels either side of the handle that still count as grabbing it.
    _GRAB_TOLERANCE = 6

    def _neutral_x(self) -> int:
        """Pixel centre of the handle when the value is ``_NEUTRAL``.

        Not the widget's midpoint: the range is asymmetric (-90..200), so
        neutral sits near a third of the way across, and a detent drawn at
        50% would mark a value the handle never rests on.
        """
        opt = QtWidgets.QStyleOptionSlider()
        self.initStyleOption(opt)
        style = self.style()
        groove = style.subControlRect(
            QtWidgets.QStyle.CC_Slider, opt, QtWidgets.QStyle.SC_SliderGroove, self
        )
        handle = style.subControlRect(
            QtWidgets.QStyle.CC_Slider, opt, QtWidgets.QStyle.SC_SliderHandle, self
        )
        span = groove.width() - handle.width()
        offset = QtWidgets.QStyle.sliderPositionFromValue(
            self.minimum(), self.maximum(), self._NEUTRAL, span, opt.upsideDown
        )
        return groove.x() + offset + handle.width() // 2

    def paintEvent(self, event) -> None:
        # The detent goes down BEFORE the groove and handle, so the handle
        # covers it as it passes rather than being striped over.
        painter = QtGui.QPainter(self)
        painter.setPen(QtGui.QColor(self._DETENT_COLOR))
        mid_y = self.height() // 2
        x = self._neutral_x()
        painter.drawLine(x, mid_y - 7, x, mid_y + 7)
        painter.end()
        super().paintEvent(event)

    def _handle_rect(self):
        """The handle's current rectangle, in widget coordinates."""
        opt = QtWidgets.QStyleOptionSlider()
        self.initStyleOption(opt)
        return self.style().subControlRect(
            QtWidgets.QStyle.CC_Slider,
            opt,
            QtWidgets.QStyle.SC_SliderHandle,
            self,
        )

    def _value_at(self, x: int) -> int:
        """The slider value whose handle centre sits at pixel ``x``.

        Measured against the groove minus the handle's own width, not the
        widget's full width: the handle centre can only travel between
        half a handle in from each end, so the naive full-width mapping
        this replaces landed every click slightly off -- worst at the
        ends, where it could not reach the extremes at all.
        """
        opt = QtWidgets.QStyleOptionSlider()
        self.initStyleOption(opt)
        style = self.style()
        groove = style.subControlRect(
            QtWidgets.QStyle.CC_Slider, opt, QtWidgets.QStyle.SC_SliderGroove, self
        )
        handle = style.subControlRect(
            QtWidgets.QStyle.CC_Slider, opt, QtWidgets.QStyle.SC_SliderHandle, self
        )
        span = groove.width() - handle.width()
        return QtWidgets.QStyle.sliderValueFromPosition(
            self.minimum(),
            self.maximum(),
            x - groove.x() - handle.width() // 2,
            span,
            opt.upsideDown,
        )

    def mousePressEvent(self, event) -> None:
        # Vertical jog bars don't exist in this panel; if one ever does,
        # Qt's own behaviour is a better answer than untested geometry.
        if (
            event.button() != QtCore.Qt.LeftButton
            or self.orientation() != QtCore.Qt.Horizontal
        ):
            super().mousePressEvent(event)
            return

        handle = self._handle_rect()
        grab = handle.adjusted(-self._GRAB_TOLERANCE, 0, self._GRAB_TOLERANCE, 0)
        # Inside the grab zone the handle comes along at its current
        # offset from the cursor, so it does not twitch on pick-up.
        self._drag_offset = (
            event.pos().x() - (handle.x() + handle.width() // 2)
            if grab.contains(event.pos())
            else 0
        )
        self._dragging = True
        # Down first, THEN the position: sliderPressed is what opens the
        # undo chunk and captures the value the gesture is measured from
        # (see _scale_slider_pressed), so a value change ahead of it would
        # be applied against the wrong baseline.
        self.setSliderDown(True)
        self.setSliderPosition(self._value_at(event.pos().x() - self._drag_offset))
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if getattr(self, "_dragging", False):
            self.setSliderPosition(self._value_at(event.pos().x() - self._drag_offset))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if getattr(self, "_dragging", False) and event.button() == QtCore.Qt.LeftButton:
            self._dragging = False
            # Emits sliderReleased, which closes the undo chunk and runs
            # the end-stop re-centre.
            self.setSliderDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)


def _finite(value: float) -> float:
    """``float()`` accepts "nan" and "inf"; as a slider multiplier either
    would poison every move, so treat them as unreadable."""
    if not math.isfinite(value):
        raise ValueError(f"not a finite number: {value!r}")
    return value


class ControlMe(QtWidgets.QWidget):
    """Main ControlMe window — works inside Maya or standalone."""

    def __init__(self, parent=None, docked=False, service=None):
        log.info("ControlMe.__init__ starting (docked=%s)", docked)
        try:
            super().__init__(parent or maya_main_window())
            self.setWindowTitle(f"{WINDOW_TITLE}  v{VERSION}")
            self.setWindowIcon(QtGui.QIcon(str(ICONS_DIR / "controls_tool.png")))
            # When docked inside a workspaceControl the Qt.Window flag must be
            # absent — the workspace panel is already a proper window.
            # The 500x400 floor is for the floating window only. Docked,
            # Maya's workspaceControl takes the widget's minimum as the
            # dock's own: reported live, a docked panel could be widened
            # but never dragged back narrower than 500px. Docked, the
            # layouts' own minimums are the floor instead.
            if not docked:
                self.setWindowFlags(QtCore.Qt.Window)
                self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)

            self._settings = QtCore.QSettings(AUTHOR, SETTINGS_KEY)
            # The presenter owns Maya orchestration, library access and
            # transient state (CV snapshots, drag session, selection-sync
            # guard). The view only renders state and forwards gestures.
            self._presenter = ControlPresenter(
                service if service is not None else ShapeService(history=True), parent=self
            )
            self._presenter.library_replaced.connect(self._load_shapes)

            self._presenter.initialize_library()

            # Guards _save_settings; see the note there.
            self._settings_restored = False
            # Whether the CURRENT Maya selection has any curve shape to
            # act on -- gates Rotate/Scale/Move/Center-on-pivot (see
            # _on_scene_selection_changed). True until the first real
            # check runs (right after the scriptJob installs below), so
            # construction-time defaults aren't second-guessed here.
            self._scene_has_curves = True
            self.create_widgets()
            self.create_layout()
            self.create_connections()
            self._load_shapes()
            self._restore_settings()
            self._setup_viewport_drop()
            self._watch_parent = WORKSPACE_CONTROL_NAME if docked else None
            # Every live scriptJob id, updated in place when they are
            # reinstalled (see _ensure_scene_watches).
            self._watch_ids: list[int] = []
            self._install_scene_watches()
            # A scriptJob outlives the widget that made it, and this widget is
            # usually destroyed without a close (workspaceControl repopulation
            # does setParent(None) + deleteLater). Bind the LIST by value, not
            # self, so the slot never touches a half-deleted self.
            _ids = self._watch_ids
            self.destroyed.connect(lambda *_: remove_undo_watch(list(_ids)))
            # Set the correct initial enabled/disabled state for whatever
            # is (or isn't) already selected in Maya when the panel opens
            # -- the scriptJob just installed above only fires on a
            # FUTURE selection change, not for the selection already
            # live right now.
            self._on_scene_selection_changed()
            self._sync_toolbar_min_width()

            from control_me.styles import load_stylesheet

            self.setStyleSheet(load_stylesheet())

            log.info("ControlMe.__init__ complete — v%s", VERSION)
        except Exception:
            log.exception("ControlMe.__init__ FAILED — window may not appear")
            raise

    # ------------------------------------------------------------------
    # Build UI
    # ------------------------------------------------------------------

    def create_widgets(self):
        self.menu_bar = MainMenuBar()
        # Built once, non-modal, never destroyed on close (Qt's default) --
        # see settings_dialog.py's module docstring for why.
        self.settings_dialog = SettingsDialog(parent=self)
        self._build_main_panels()
        self._build_toolbar_actions()
        self._build_scale_widgets()
        self._build_move_widgets()
        self._build_rotate_widgets()
        self._build_viewport_color_widgets()
        self._build_replace_option_widgets()
        self._build_settings_group()
        # Right pane container: previews on top, scale panel flush below.
        # Plain VBox (no splitter) so the bottom group always hugs the
        # preview — no draggable handle and no stale persisted sizes.
        self.right_pane = QtWidgets.QWidget()
        self._build_library_buttons()

    def _build_main_panels(self) -> None:
        """Splitter holding the outliner and the thumbnail grid."""
        self.splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.splitter.setHandleWidth(1)

        self.outliner = OutlinerWidget()
        self.image_view = ImageView()

    def _make_tool_button(
        self, icon: QtGui.QIcon, name: str, description: str
    ) -> QtWidgets.QPushButton:
        """Return a flat, icon-only toolbar button.

        ``toolButton`` tags it for the flat rules in ``controlme.qss`` — the
        global QPushButton style paints a raised box that would fight the
        borderless look.
        """
        btn = QtWidgets.QPushButton()
        btn.setIcon(icon)
        btn.setIconSize(_TOOLBAR_ICON_SIZE)
        btn.setFixedSize(_TOOLBAR_BTN_SIZE)
        btn.setFlat(True)
        btn.setProperty("toolButton", True)
        btn.setToolTip(f"{name}\n\n{description}")
        return btn

    def _build_toolbar_actions(self) -> None:
        """Create, CV-rotation and mirror widgets for the toolbar."""
        # Create used to sit inside its own "Control" chevron group, but
        # Replace Control's removal left that group holding this one button
        # alone -- a chevron whose only job is folding away something
        # already smaller than the chevron itself. Standalone now, and
        # given real QPushButton chrome (text, not the flat toolButton
        # look every icon-only button around it uses) so it still reads
        # as its own thing rather than one more anonymous icon at the
        # head of the row -- see create_layout for where it sits.
        self.create_ctrl_btn = QtWidgets.QPushButton("Create")
        self.create_ctrl_btn.setObjectName("createSelectionBtn")
        self.create_ctrl_btn.setFixedHeight(_TOOLBAR_BTN_SIZE.height())
        self.create_ctrl_btn.setToolTip(
            "Create Control from Selection\n\n"
            "Build a new control shape from the current Maya selection:\n"
            "• NURBS curve transform(s) — used as-is\n"
            "• Mesh edges — traced directly into a curve\n"
            "• Mesh faces or vertices — converted to their boundary edges first\n"
            "• A whole mesh object — every edge on it is used\n"
            "• A NURBS surface — its isoparms (the wireframe Maya draws on it),\n"
            "  or only the isoparms you selected\n\n"
            "Curves take priority when both curves and mesh components are "
            "selected. You'll be prompted to name the new shape, which is "
            "then added to the library."
        )
        # Rotate-90 buttons (CV rotation in object space): a "-" and a "+"
        # per axis. Right-click still reverses a button, as it always did.
        _rot_tip = (
            "Rotate {ax} {sign}90°\n\n"
            "Rotate the selected Maya control's curve CVs {sign}90° around the {ax} axis. "
            "Each click adds another 90°. Works in object space — pivot and "
            "connections untouched. Right-click: the opposite direction."
        )
        self.rot_x_btn = QtWidgets.QPushButton("X+")
        self.rot_y_btn = QtWidgets.QPushButton("Y+")
        self.rot_z_btn = QtWidgets.QPushButton("Z+")
        self.rot_x_neg_btn = QtWidgets.QPushButton("X−")
        self.rot_y_neg_btn = QtWidgets.QPushButton("Y−")
        self.rot_z_neg_btn = QtWidgets.QPushButton("Z−")
        # Axis letters rather than icons: Maya ships no per-axis rotate
        # glyph, and a letter names the axis more directly than any icon.
        for btn, ax, sign in [
            (self.rot_x_btn, "X", "+"), (self.rot_x_neg_btn, "X", "-"),
            (self.rot_y_btn, "Y", "+"), (self.rot_y_neg_btn, "Y", "-"),
            (self.rot_z_btn, "Z", "+"), (self.rot_z_neg_btn, "Z", "-"),
        ]:
            btn.setFixedSize(26, 22)
            btn.setToolTip(_rot_tip.format(ax=ax, sign=sign))
            btn.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
            btn.setStyleSheet(f"QPushButton {{ color: {_AXIS_TEXT_COLORS[ax]}; }}")

        # Quick size steps and the shape tools of the Control Settings panel.
        self.size_down_btn = QtWidgets.QPushButton("× 0.8")
        self.size_down_btn.setToolTip(
            "Shrink the selected controls to 80%.\n\n"
            "Uniform on all axes. Uses the Scale row's From center\n"
            "option (under Fine adjust)."
        )
        self.size_up_btn = QtWidgets.QPushButton("× 1.25")
        self.size_up_btn.setToolTip(
            "Grow the selected controls by 25%.\n\n"
            "Uniform on all axes. Uses the Scale row's From center\n"
            "option (under Fine adjust)."
        )
        self.match_size_btn = QtWidgets.QPushButton("Match")
        self.match_size_btn.setToolTip(
            "Match size\n\n"
            "Select the controls to resize first and the reference control\n"
            "LAST. Each one is scaled (about its own centre) to the size of\n"
            "the last-selected control."
        )
        self.copy_shape_btn = QtWidgets.QPushButton("Copy shape")
        self.copy_shape_btn.setToolTip(
            "Copy shape\n\n"
            "Select the controls to change first and the source control\n"
            "LAST. Each one takes the source's curve shape. Names, custom\n"
            "attributes, connections, colour and pivot are kept."
        )

        # Mirror — axis picker + button. Mirrors a control onto its opposite
        # (L<->R by name) across the chosen world axis, or flips the control's
        # own CVs in place when no counterpart is found.
        self.mirror_axis_combo = QtWidgets.QComboBox()
        self.mirror_axis_combo.addItems(["X", "Y", "Z"])
        self.mirror_axis_combo.setFixedWidth(48)
        self.mirror_axis_combo.setToolTip("Axis/plane to mirror across.")
        self.mirror_btn = QtWidgets.QPushButton("Mirror")
        self.mirror_btn.setToolTip(
            "Mirror\n\n"
            "Mirror the selected control(s) across the chosen axis. If an "
            "opposite-side control exists (L<->R by name), its shape is mirrored "
            "onto it; otherwise the control's own CVs are flipped in place. "
            "Object connections are preserved."
        )

    def _build_scale_widgets(self) -> None:
        """Scale jog bar, manual spinbox and the axis gates."""
        # The jog bar reads how far the selection has been scaled since it
        # was selected: the centre detent is "unchanged", and the handle
        # STAYS where you leave it. It re-centres when the Maya selection
        # changes, or when a drag runs into an end — that second rule is
        # what removes the ceiling, since the travel then starts over and
        # the accumulated factor keeps multiplying.
        #
        # Travel maps exponentially (see slider_scale_factor): half a span
        # doubles, a full span quadruples, and the same distance the other
        # way halves and quarters. A symmetric range is what puts the detent
        # in the true middle.
        self.scale_slider = _JumpToClickSlider(QtCore.Qt.Horizontal)
        self.scale_slider.setRange(-SLIDER_SPAN, SLIDER_SPAN)
        self.scale_slider.setValue(0)
        self.scale_slider.setTickPosition(QtWidgets.QSlider.NoTicks)
        # Room for the 18px handle plus the detent either side of it.
        self.scale_slider.setFixedHeight(20)
        self.scale_slider.setSingleStep(1)
        self.scale_slider.setPageStep(10)
        self.scale_slider.setToolTip(
            "Scale\n\n"
            "Drag to scale the selected controls (one Ctrl+Z per drag). The "
            "notch is their size when you selected them; half way out doubles "
            "or halves, the end quadruples or quarters. The handle stays where "
            "you leave it and re-centres when you change selection — push past "
            "an end to keep going further."
        )

        self.scale_spin = QtWidgets.QDoubleSpinBox()
        # Generous and fixed on purpose. This widget also passively
        # mirrors the live factor while the jog slider is dragged (see
        # _sync_spin_to_slider), and that mirror must never be clamped:
        # when this range was briefly user-configurable, a min left at
        # 41.01 made every live value below it collapse to that same
        # number on screen, reading as "scale always applies the same
        # amount" even though the applied factor was fine. Absurd values
        # are caught by SCALE_LIMITS at apply time instead.
        self.scale_spin.setRange(0.0001, 1_000_000.0)
        self.scale_spin.setDecimals(2)
        self.scale_spin.setSingleStep(0.1)
        self.scale_spin.setValue(1.0)
        self.scale_spin.setSuffix(" x")
        self.scale_spin.setAlignment(QtCore.Qt.AlignCenter)
        self.scale_spin.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self.scale_spin.setFixedWidth(58)
        self.scale_spin.setToolTip(
            "Type a scale multiplier and press Enter to apply it directly.\n"
            "1.00x = no change, below 1 shrinks, above 1 grows.\n"
            "After applying, the field snaps back to 1.00x.\n"
            "Settings has a separate multiplier that amplifies this field\n"
            "and the slider beside it, not a range."
        )

        self.scale_reset_btn = QtWidgets.QPushButton("R")
        self.scale_reset_btn.setFixedSize(22, 22)
        self.scale_reset_btn.setToolTip(
            "Reset selected controls to their original CV size.\n"
            "Original positions are captured the first time you scale a control."
        )

        # Axis gates — the single scale slider/spinbox/reset above act only on
        # the object-space axes whose checkbox is ticked. All on by default,
        # so the slider behaves as a uniform scale until the user narrows it.
        self.scale_axis_cbs = {}
        for ax in ("x", "y", "z"):
            cb = QtWidgets.QPushButton(ax.upper())
            cb.setCheckable(True)
            cb.setChecked(True)
            cb.setFixedSize(22, 22)
            # Dynamic property, not a subclass -- see the matching
            # QPushButton[axisToggle="true"]:checked rule in controlme.qss.
            # Independent toggles (not a QButtonGroup): any combination of
            # axes can be gated on at once, unlike Move's exclusive picker.
            cb.setProperty("axisToggle", True)
            cb.setToolTip(
                f"Include the {ax.upper()} axis when scaling.\n"
                "Untick to leave this axis unchanged; the slider and reset\n"
                "then only affect the ticked axes."
            )
            self.scale_axis_cbs[ax] = cb

        # Scale-from-center gate — when ticked, each control scales about the
        # centroid of its own CVs instead of its transform pivot, so the shape
        # resizes in place even if the pivot sits off-shape.
        self.scale_center_cb = self._option_toggle("center")
        # On by default: growing a shape in place is what is almost always
        # wanted; a saved choice still wins (see _restore_settings).
        self.scale_center_cb.setChecked(True)
        self.scale_center_cb.setToolTip(
            "Scale from center\n\n"
            "Scale each control around the centroid of its CVs instead of its\n"
            "transform pivot, so the shape grows/shrinks in place."
        )

    def _build_move_widgets(self) -> None:
        """Slider, distance field, reset and axis picker for offsetting CVs."""
        # Same jog-bar behaviour as the scale slider: the handle is a rate,
        # not a position, and pushing past an end re-centres it so a drag is
        # never capped by the width of the widget.
        #
        # Travel maps linearly here, unlike scale (see slider_move_distance):
        # a distance has no ratio to preserve, and an exponential map would
        # make the middle of the bar — where the small nudges this is for
        # happen — impossible to control.
        self.move_slider = _JumpToClickSlider(QtCore.Qt.Horizontal)
        self.move_slider.setRange(-SLIDER_SPAN, SLIDER_SPAN)
        self.move_slider.setValue(0)
        self.move_slider.setTickPosition(QtWidgets.QSlider.NoTicks)
        self.move_slider.setFixedHeight(20)
        self.move_slider.setSingleStep(1)
        self.move_slider.setPageStep(10)
        self.move_slider.setToolTip(
            "Move\n\n"
            "Drag to offset the selected controls along the chosen axis (one "
            "Ctrl+Z per drag). Only the CVs move — the transform, its pivot "
            "and everything driving it stay put. The notch is where they were "
            "when you selected them; push past an end to keep going further."
        )

        self.move_spin = QtWidgets.QDoubleSpinBox()
        # Wide enough that no Move multiplier can produce a live drag
        # distance this field would have to clamp. Clamping it is what
        # made a scale readout freeze at one number for every drag once
        # (see scale_spin's own note); MOVE_LIMITS handles the "absurd
        # typo" job instead, at apply time.
        self.move_spin.setRange(-1_000_000.0, 1_000_000.0)
        self.move_spin.setDecimals(2)
        self.move_spin.setSingleStep(0.1)
        self.move_spin.setValue(0.0)
        self.move_spin.setAlignment(QtCore.Qt.AlignCenter)
        self.move_spin.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self.move_spin.setFixedWidth(58)
        self.move_spin.setToolTip(
            "Type a distance in scene units and press Enter to offset by it.\n"
            "0 = no change, negative moves the other way.\n"
            "After applying, the field snaps back to 0."
        )

        self.move_reset_btn = QtWidgets.QPushButton("R")
        self.move_reset_btn.setFixedSize(22, 22)
        self.move_reset_btn.setToolTip(
            "Reset the ticked axes to their original CV positions.\n"
            "Originals are captured the first time you move or scale a control."
        )

        self.center_on_pivot_btn = QtWidgets.QPushButton("Center on pivot")
        self.center_on_pivot_btn.setToolTip(
            "Center on pivot\n\n"
            "Move the selected controls' shapes onto their own pivots, so a\n"
            "shape drawn or nudged off its transform sits back on it.\n\n"
            "Moves the SHAPE, not the pivot: on a rigged control the pivot is\n"
            "what the animator rotates around and is usually constrained, so\n"
            "it is the half that cannot move. Deliberately offset shapes (an\n"
            "eye control in front of the face) will be pulled onto the joint —\n"
            "Ctrl+Z, or Reset, puts them back.\n\n"
            "All three axes, regardless of the axis gates above."
        )

        # The inverse of Center on pivot, beside it: the shape stays and the
        # pivot comes to it. Both use the CV centroid, so one undoes the
        # other.
        self.center_pivot_on_shape_btn = QtWidgets.QPushButton("Pivot to shape")
        self.center_pivot_on_shape_btn.setToolTip(
            "Pivot to shape\n\n"
            "Move the selected controls' pivots onto the centre of their own\n"
            "shapes. Only the pivot moves: the shape stays where it is on\n"
            "screen and the transform's translate/rotate/scale are untouched.\n"
            "The opposite of Center on pivot.\n\n"
            "Saved with Save Scene Controls and restored by Load."
        )

        # Axis gates — independent toggles, exactly like the scale row
        # above. These were an exclusive QButtonGroup at first, on the
        # reasoning that a diagonal nudge is rarely what you want when
        # pulling a control off a joint. Two pickers that look identical
        # but answer clicks differently turned out to be the bigger
        # surprise, so both behave the same now: tick any combination.
        #
        # Only X starts on, though, unlike scale's all-three: an untouched
        # scale slider scaling uniformly is what you'd expect, while an
        # untouched move slider dragging diagonally through all three is
        # not.
        self.move_axis_btns = {}
        for ax in ("x", "y", "z"):
            btn = QtWidgets.QPushButton(ax.upper())
            btn.setCheckable(True)
            btn.setFixedSize(22, 22)
            # See the matching scale_axis_cbs property above and the
            # QPushButton[axisToggle="true"]:checked rule in controlme.qss.
            btn.setProperty("axisToggle", True)
            btn.setToolTip(
                f"Include the {ax.upper()} axis when moving.\n"
                "Object space, so this follows the control's own orientation\n"
                "rather than the world's — the same as scale and rotate."
            )
            self.move_axis_btns[ax] = btn
        self.move_axis_btns["x"].setChecked(True)

    def _build_rotate_widgets(self) -> None:
        """Slider, angle field, reset and axis picker for turning CVs."""
        # Same jog bar as Move's, mapped linearly to degrees (see
        # slider_rotate_degrees): the notch is where the CVs were when you
        # selected them, a full drag turns half a revolution, and pushing
        # past an end re-centres so there is no ceiling.
        self.rotate_slider = _JumpToClickSlider(QtCore.Qt.Horizontal)
        self.rotate_slider.setRange(-SLIDER_SPAN, SLIDER_SPAN)
        self.rotate_slider.setValue(0)
        self.rotate_slider.setTickPosition(QtWidgets.QSlider.NoTicks)
        self.rotate_slider.setFixedHeight(20)
        self.rotate_slider.setSingleStep(1)
        self.rotate_slider.setPageStep(10)
        self.rotate_slider.setToolTip(
            "Rotate\n\n"
            "Drag to turn the selected controls' shapes around the chosen axis "
            "(one Ctrl+Z per drag). Only the CVs move — the transform, its "
            "pivot and everything driving it stay put. The notch is where they "
            "were when you selected them; each end is 180°, push past it to "
            "keep going."
        )

        self.rotate_spin = QtWidgets.QDoubleSpinBox()
        # Wide for the same reason move_spin is: it mirrors the live drag
        # angle and must never clamp it. ROTATE_LIMITS catches typos.
        self.rotate_spin.setRange(-1_000_000.0, 1_000_000.0)
        self.rotate_spin.setDecimals(1)
        self.rotate_spin.setSingleStep(5.0)
        self.rotate_spin.setValue(0.0)
        self.rotate_spin.setSuffix("°")
        self.rotate_spin.setAlignment(QtCore.Qt.AlignCenter)
        self.rotate_spin.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self.rotate_spin.setFixedWidth(58)
        self.rotate_spin.setToolTip(
            "Type an angle in degrees and press Enter to turn by it.\n"
            "0 = no change, negative turns the other way.\n"
            "After applying, the field snaps back to 0."
        )

        self.rotate_reset_btn = QtWidgets.QPushButton("R")
        self.rotate_reset_btn.setFixedSize(22, 22)
        self.rotate_reset_btn.setToolTip(
            "Reset the selected controls to their original CV positions.\n"
            "All three axes: a rotation moves every coordinate at once.\n"
            "Originals are captured the first time you rotate, move or scale\n"
            "a control, so this also undoes those."
        )

        # Independent toggles, like Scale's and Move's: any combination
        # ("zy", "xyz") turns around each picked axis in X, Y, Z order.
        # This was an exclusive one-axis picker at first; requested live
        # to combine axes and to untick them like the other two rows.
        self.rotate_axis_btns = {}
        for ax in ("x", "y", "z"):
            btn = QtWidgets.QPushButton(ax.upper())
            btn.setCheckable(True)
            btn.setFixedSize(22, 22)
            btn.setProperty("axisToggle", True)
            btn.setToolTip(
                f"Include the {ax.upper()} axis when rotating. Several axes turn\n"
                "around each in X, Y, Z order.\n"
                "Object space, so this follows the control's own orientation\n"
                "rather than the world's — the same as scale and move."
            )
            self.rotate_axis_btns[ax] = btn
        self.rotate_axis_btns["y"].setChecked(True)

        self.rotate_center_cb = self._option_toggle("center")
        self.rotate_center_cb.setChecked(True)
        self.rotate_center_cb.setToolTip(
            "Rotate from center\n\n"
            "Turn each control around the centroid of its CVs instead of its\n"
            "transform pivot, so the shape spins in place."
        )

    def _build_viewport_color_widgets(self) -> None:
        """Colour swatch and reset acting on the live Maya selection."""
        # Viewport control colour — applies an override colour to every control
        # selected in the Maya viewport. It is the only colour control on
        # screen; the library's colour is edited from a shape's context menu.
        # Picking a colour applies it immediately.
        self.viewport_color_swatch = ColorSwatch()
        self.viewport_color_swatch.setToolTip(
            "Viewport color\n\n"
            "Pick a colour to apply to ALL controls selected in the Maya\n"
            "viewport. It recolours the live controls only; to change a\n"
            "library shape's colour, right-click the shape > Color..."
        )
        self.viewport_color_reset_btn = QtWidgets.QPushButton("R")
        self.viewport_color_reset_btn.setFixedSize(22, 22)
        self.viewport_color_reset_btn.setToolTip(
            "Reset viewport color\n\n"
            "Clear the colour override on the selected viewport controls,\n"
            "restoring their default (layer/draw) colour. Library shapes\n"
            "are not affected."
        )

        # One-click colours: the swatch above stays as the free picker.
        self.color_preset_btns = []
        for _name, rgb in _COLOR_PRESETS:
            btn = QtWidgets.QPushButton()
            btn.setFixedSize(20, 20)
            btn.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
            self._set_preset_color(btn, rgb)
            self.color_preset_btns.append(btn)
        self.color_by_side_btn = QtWidgets.QPushButton(" By side")
        self.color_by_side_btn.setIcon(_option_icon("by_side"))
        self.color_by_side_btn.setToolTip(
            "By side\n\n"
            "Colour each selected control by the side in its name (the same\n"
            "L / R tokens Mirror uses) with the colours chosen in\n"
            "Settings > Sides (left red, right blue, centre yellow by default)."
        )
        # Line width: 1-5 apply straight away; R restores Maya's default.
        self.line_width_btns = {}
        for width in (1, 2, 3, 4, 5):
            btn = QtWidgets.QPushButton(str(width))
            btn.setFixedSize(22, 22)
            btn.setToolTip(f"Line width {width}\n\nSet the selected controls' curve width.")
            self.line_width_btns[width] = btn
        self.line_width_reset_btn = QtWidgets.QPushButton("R")
        self.line_width_reset_btn.setFixedSize(22, 22)
        self.line_width_reset_btn.setToolTip(
            "Reset line width\n\nRestore Maya's default curve width on the selected controls."
        )

    def _build_replace_option_widgets(self) -> None:
        """Persisted icon toggles controlling what a replace overwrites.

        Used to live behind a "Replace options" disclosure button next to
        the (now-removed) Replace Control toolbar button -- one click away,
        but easy to forget entirely since nothing on the visible toolbar
        hinted they existed. Then moved to the image grid's own toolbar,
        beside the thumbnail-size slider. Now folded into the top toolbar's
        Library group instead, alongside Duplicate/Remove -- Replace itself
        no longer has a dedicated button (double-click and the context menu
        already cover it; see _replace_control_in_viewport's connections),
        so these two options read more naturally as library actions than as
        image-grid chrome.

        Plain QPushButton, checkable, ``toolButton``-styled (same flat
        icon-only chrome as Create/Duplicate/Remove -- see _make_tool_button,
        whose sizing these match for a consistent row) so the checked state
        reads as a solid accent fill rather than a native checkbox tick.

        The pair has its own collapsible "Replace" group in the toolbar (see
        create_layout), the group's own "Replace:" caption naming them --
        they used to sit inside Library behind a loose label of their own.
        Their icons are drawn glyphs
        (_replace_name_icon/_replace_color_icon) rather than the old
        replace_name_control.png / replace_control_color.png pair -- those
        rendered as near-identical blue-circle-with-badge silhouettes at
        toolbar size, which was the actual problem a caption alone
        wouldn't have fixed.
        """
        self.replace_name_cb = QtWidgets.QPushButton()
        self.replace_name_cb.setCheckable(True)
        self.replace_name_cb.setFlat(True)
        self.replace_name_cb.setProperty("toolButton", True)
        self.replace_name_cb.setIcon(_replace_name_icon())
        self.replace_name_cb.setIconSize(_TOOLBAR_ICON_SIZE)
        self.replace_name_cb.setFixedSize(_TOOLBAR_BTN_SIZE)
        self.replace_name_cb.setToolTip(
            "Replace name\n\n"
            "When replacing a control, rename the Maya transform to match\n"
            "the library shape label."
        )
        self.replace_color_cb = QtWidgets.QPushButton()
        self.replace_color_cb.setCheckable(True)
        self.replace_color_cb.setFlat(True)
        self.replace_color_cb.setProperty("toolButton", True)
        self.replace_color_cb.setIcon(_replace_color_icon())
        self.replace_color_cb.setIconSize(_TOOLBAR_ICON_SIZE)
        self.replace_color_cb.setFixedSize(_TOOLBAR_BTN_SIZE)
        self.replace_color_cb.setChecked(True)
        self.replace_color_cb.setToolTip(
            "Replace color\n\n"
            "When checked, apply the library shape's color to the replaced\n"
            "control. When unchecked, the original scene color is preserved."
        )

        # Butted right against each other -- the Library group's own
        # QHBoxLayout spaces every member evenly, which read as too loose
        # for a pair meant to be read as one two-state control (name/color
        # toggle, not two unrelated actions). This sub-row overrides that
        # spacing to near-zero for just these two; everything else in
        # Library keeps the group's normal spacing.
        self.replace_btns_row = QtWidgets.QWidget()
        replace_btns_layout = QtWidgets.QHBoxLayout(self.replace_btns_row)
        replace_btns_layout.setContentsMargins(0, 0, 0, 0)
        replace_btns_layout.setSpacing(1)
        replace_btns_layout.addWidget(self.replace_name_cb)
        replace_btns_layout.addWidget(self.replace_color_cb)

    @staticmethod
    def _option_toggle(kind: str) -> QtWidgets.QPushButton:
        """A 22px icon-only checkable option, lit like the axis chips when on
        (same ``axisToggle`` QSS rule). Same toggled/isChecked API as the
        QCheckBox it replaced, so every caller and saved setting carries over.
        """
        btn = QtWidgets.QPushButton()
        btn.setCheckable(True)
        btn.setIcon(_option_icon(kind))
        btn.setFixedSize(22, 22)
        btn.setProperty("axisToggle", True)
        return btn

    def _build_settings_group(self) -> None:
        """Assemble the Control Settings group from the widgets above.

        Two layers: one-click rows on top (Size, Rot 90°, Color, Width,
        Shape) and, folded behind the "Fine adjust" chevron, the
        original Scale / Move / Rotate jog-slider grid -- one row per
        operation (name, slider, value field, reset, axes, options).
        """
        self.settings_group = QtWidgets.QGroupBox("Control Settings")
        settings_layout = QtWidgets.QVBoxLayout(self.settings_group)
        settings_layout.setContentsMargins(6, 4, 6, 6)
        settings_layout.setSpacing(4)

        def row(label, *widgets):
            line = QtWidgets.QHBoxLayout()
            line.setSpacing(3)
            if label is not None:
                caption = QtWidgets.QLabel(label)
                caption.setFixedWidth(_QUICK_LABEL_WIDTH)
                line.addWidget(caption)
            for widget in widgets:
                if isinstance(widget, int):
                    line.addSpacing(widget)
                else:
                    line.addWidget(widget)
            line.addStretch()
            return line

        # Layer 1 -- one-click steps, always visible, each in its own titled
        # frame (the same look as the Control Settings frame around them).
        # Size & Rotate sits beside Color & Width; Shape has the full width
        # underneath.
        grid = QtWidgets.QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        settings_layout.addLayout(grid)

        def section(title, row_, col, col_span=1):
            box = QtWidgets.QGroupBox(title)
            layout = QtWidgets.QVBoxLayout(box)
            layout.setContentsMargins(6, 2, 6, 4)
            layout.setSpacing(5)
            grid.addWidget(box, row_, col, 1, col_span)
            return layout

        size_box = section("Size && Rotate", 0, 0)
        size_box.addLayout(row(
            "Size", self.size_down_btn, self.size_up_btn, self.match_size_btn
        ))
        size_box.addLayout(row(
            "Rot 90°",
            self.rot_x_neg_btn, self.rot_x_btn, 4,
            self.rot_y_neg_btn, self.rot_y_btn, 4,
            self.rot_z_neg_btn, self.rot_z_btn,
        ))
        color_box = section("Color && Width", 0, 1)
        color_box.addLayout(row(None, *self.color_preset_btns))
        color_box.addLayout(row(
            None, self.viewport_color_swatch, self.viewport_color_reset_btn, 4,
            self.color_by_side_btn,
        ))
        color_box.addLayout(row(
            "Width", *self.line_width_btns.values(), 2,
            self.line_width_reset_btn,
        ))
        shape_box = section("Shape", 1, 0, 2)
        shape_box.addLayout(row(
            None, self.copy_shape_btn, 4, self.mirror_btn, self.mirror_axis_combo, 4,
            self.center_on_pivot_btn, self.center_pivot_on_shape_btn,
        ))

        for btn in (
            self.viewport_color_reset_btn, self.line_width_reset_btn,
            *self.line_width_btns.values(),
            self.rot_x_btn, self.rot_y_btn, self.rot_z_btn,
            self.rot_x_neg_btn, self.rot_y_neg_btn, self.rot_z_neg_btn,
        ):
            # See the QPushButton[compactBtn="true"] rule in controlme.qss.
            btn.setProperty("compactBtn", True)
        # Text buttons keep a little side padding so their labels never clip.
        for btn in (self.size_down_btn, self.size_up_btn, self.match_size_btn,
                    self.copy_shape_btn, self.color_by_side_btn, self.mirror_btn,
                    self.center_on_pivot_btn, self.center_pivot_on_shape_btn):
            btn.setFixedHeight(22)
            btn.setProperty("textBtn", True)
        for btn in (self.rot_x_btn, self.rot_y_btn, self.rot_z_btn,
                    self.rot_x_neg_btn, self.rot_y_neg_btn, self.rot_z_neg_btn):
            btn.setFixedHeight(22)
        self.mirror_axis_combo.setFixedSize(42, 22)

        # Layer 2 -- the Scale / Move / Rotate jog sliders, folded away.
        self.fine_adjust_btn = QtWidgets.QPushButton(" Fine adjust")
        self.fine_adjust_btn.setFlat(True)
        self.fine_adjust_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.fine_adjust_btn.setStyleSheet(
            "QPushButton { text-align: left; border: none; padding: 2px 0;"
            " font-weight: bold; }"
        )
        self.fine_adjust_btn.setToolTip(
            "Fine adjust\n\nScale, Move and Rotate sliders for precise, "
            "continuous edits of the selected controls."
        )
        settings_layout.addWidget(self.fine_adjust_btn)

        self.fine_adjust_container = QtWidgets.QWidget()
        fine_layout = QtWidgets.QVBoxLayout(self.fine_adjust_container)
        fine_layout.setContentsMargins(0, 0, 0, 0)
        fine_layout.setSpacing(6)

        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)

        def chips(buttons, spacing):
            line = QtWidgets.QHBoxLayout()
            line.setSpacing(spacing)
            for btn in buttons:
                line.addWidget(btn)
            line.addStretch()
            return line

        # Axis chips 4px apart, and their column never narrower than three
        # of them: at 2px they read as one block, and squeezed they closed
        # up further when the panel narrowed (reported live).
        axis_gap = 4
        grid.setColumnMinimumWidth(4, 3 * 22 + 2 * axis_gap)

        rows = [
            ("Scale", self.scale_slider, self.scale_spin, self.scale_reset_btn,
             [self.scale_axis_cbs[ax] for ax in ("x", "y", "z")], axis_gap,
             [self.scale_center_cb]),
            ("Move", self.move_slider, self.move_spin, self.move_reset_btn,
             [self.move_axis_btns[ax] for ax in ("x", "y", "z")], axis_gap, []),
            ("Rotate", self.rotate_slider, self.rotate_spin, self.rotate_reset_btn,
             [self.rotate_axis_btns[ax] for ax in ("x", "y", "z")], axis_gap,
             [self.rotate_center_cb]),
        ]
        for r, (name, slider, spin, reset, axes, axis_spacing, options) in enumerate(rows):
            # Still draggable at the panel's narrowest; QSlider's own
            # minimum (~15px) let it collapse to a sliver.
            slider.setMinimumWidth(40)
            grid.addWidget(QtWidgets.QLabel(name), r, 0)
            grid.addWidget(slider, r, 1)
            grid.addWidget(spin, r, 2)
            grid.addWidget(reset, r, 3)
            grid.addLayout(chips(axes, axis_spacing), r, 4)
            grid.addLayout(chips(options, 2), r, 5)
        fine_layout.addLayout(grid)
        settings_layout.addWidget(self.fine_adjust_container)

        for btn in (self.scale_reset_btn, self.move_reset_btn,
                    self.rotate_reset_btn):
            btn.setProperty("compactBtn", True)
        # Every R (reset) button wears the same accent border as Create.
        for btn in (self.scale_reset_btn, self.move_reset_btn,
                    self.rotate_reset_btn, self.viewport_color_reset_btn,
                    self.line_width_reset_btn):
            btn.setProperty("accentBtn", True)

        self._set_fine_adjust_expanded(False)

    def _set_fine_adjust_expanded(self, expanded: bool) -> None:
        """Show or fold the Scale / Move / Rotate sliders."""
        self._fine_adjust_expanded = bool(expanded)
        self.fine_adjust_container.setVisible(self._fine_adjust_expanded)
        self.fine_adjust_btn.setIcon(
            glyph_icon("▾" if self._fine_adjust_expanded else "▸")
        )

    def _build_library_buttons(self) -> None:
        """Duplicate/Remove and the library colour swatch."""
        self.duplicate_btn = self._make_tool_button(
            QtGui.QIcon(str(_ICON_DUPLICATE)),
            "Duplicate",
            "Duplicate the selected shape in the library.",
        )
        self.remove_btn = self._make_tool_button(
            QtGui.QIcon(str(_ICON_REMOVE)),
            "Remove",
            "Delete the selected shape from the library.",
        )

        # No Color group here any more: the library colour lives in the shape
        # context menu (Color... / Reset Color) and the grid picker, so the
        # only colour control left on screen is Control Settings' viewport
        # one. A toolbar swatch beside it, acting on the LIBRARY, was the
        # constant mix-up (requested live: "color del viewport / color de la
        # librería").
        self.combine_btn = self._make_tool_button(
            QtGui.QIcon(str(_ICON_COMBINE)),
            "Combine",
            "Merge 2 or more selected library shapes' curves into one new "
            "shape.",
        )
        # Always present, disabled until 2+ shapes are selected -- same
        # convention as the context menu's own Combine entry (see
        # _show_context_menu), so the toolbar doesn't reflow every time the
        # selection crosses that threshold.
        self.combine_btn.setEnabled(False)

    def create_layout(self):
        # Each group's header doubles as its collapse handle, so groups are
        # separated by that header rather than by a rule or extra spacing —
        # the same arrangement Rig Picker's toolbar uses.
        toolbar = QtWidgets.QHBoxLayout()
        toolbar.setContentsMargins(6, 4, 6, 4)
        # Create sits directly in the row, no chevron -- see
        # _build_toolbar_actions for why (Replace Control's removal left
        # its old "Control" group with nothing else to fold away).
        toolbar.addWidget(self.create_ctrl_btn)

        # Expanded by default only where the group earns its width every
        # session; the rest start folded so the row fits a docked panel.
        # Whatever the user last chose wins over these — see _restore_settings.
        self.tool_groups = {}
        for key, title, expanded, group in (
            (
                "library", "Library", False,
                [
                    self.duplicate_btn, self.remove_btn, self.combine_btn,
                ],
            ),
            # What Replace overwrites (name / colour), in a chevron group of
            # its own rather than loose inside Library.
            ("replace", "Replace", False, [self.replace_btns_row]),
        ):
            widget = CollapsibleToolGroup(title, group, expanded=expanded)
            widget.toggled.connect(self._save_settings)
            # Direct as well as through eventFilter: a panel not shown yet
            # gets no LayoutRequest, and settings can toggle groups then.
            widget.toggled.connect(lambda _e: self._sync_toolbar_min_width())
            self.tool_groups[key] = widget
            toolbar.addWidget(widget)
        toolbar.addStretch()
        self._toolbar_layout = toolbar

        # The row keeps every group at full size and scrolls sideways when the
        # dock is narrower than the expanded groups need. Without this the
        # groups are squeezed into each other and overlap.
        toolbar_body = QtWidgets.QWidget()
        toolbar_body.setLayout(toolbar)
        # Every change to what the buttons need (a group opening or folding,
        # the style applied when the panel is first shown, a font change)
        # reaches the body as a LayoutRequest; see eventFilter.
        toolbar_body.installEventFilter(self)
        self.toolbar_scroll = QtWidgets.QScrollArea()
        self.toolbar_scroll.setWidget(toolbar_body)
        self.toolbar_scroll.setWidgetResizable(True)
        self.toolbar_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.toolbar_scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        # Never scrolls on its own: the row asks for the full width of its
        # buttons (see _sync_toolbar_min_width), so once they meet the size
        # slider it is the panel's own scroll area (the dock's, see
        # maya_integration.wrap_in_scroll_area) that takes over.
        self.toolbar_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.toolbar_scroll.setSizePolicy(
            QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed
        )
        self.toolbar_scroll.setFixedHeight(_TOOLBAR_ROW_HEIGHT)

        # The thumbnail-size slider lives at the right end of this row and
        # never scrolls away: only the buttons to its left scroll.
        self.size_cluster = QtWidgets.QWidget()
        cluster = QtWidgets.QHBoxLayout(self.size_cluster)
        cluster.setContentsMargins(8, 0, 6, 0)
        cluster.setSpacing(6)
        self.image_view.size_slider.setFixedWidth(110)
        cluster.addWidget(self.image_view.size_slider_small_icon)
        cluster.addWidget(self.image_view.size_slider)
        cluster.addWidget(self.image_view.size_slider_large_icon)
        self.size_cluster.setFixedHeight(_TOOLBAR_ROW_HEIGHT)
        toolbar_row = QtWidgets.QHBoxLayout()
        toolbar_row.setContentsMargins(0, 0, 0, 0)
        toolbar_row.setSpacing(0)
        toolbar_row.addWidget(self.toolbar_scroll, 1)
        toolbar_row.addWidget(self.size_cluster, 0, QtCore.Qt.AlignTop)
        self._sync_toolbar_min_width()

        # Right pane: preview grid on top, scale panel flush below.
        right_layout = QtWidgets.QVBoxLayout(self.right_pane)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(4)
        right_layout.addWidget(self.image_view, 1)
        right_layout.addWidget(self.settings_group, 0)

        self.splitter.addWidget(self.outliner)
        self.splitter.addWidget(self.right_pane)
        self.splitter.setSizes([150, 350])

        main = QtWidgets.QVBoxLayout(self)
        main.setContentsMargins(6, 6, 6, 6)
        main.setSpacing(4)
        main.setMenuBar(self.menu_bar)
        # Stretch factors: without them the free height is shared with this
        # row, and the toolbar grew a tall empty band above the buttons.
        main.addLayout(toolbar_row, 0)
        main.addWidget(self.splitter, 1)

    def create_connections(self):
        # Sync full multi-selection between outliner and image grid
        self.image_view.list_widget.itemSelectionChanged.connect(
            self._sync_outliner_from_image_selection
        )
        self.outliner.list_widget.itemSelectionChanged.connect(
            self._sync_image_from_outliner_selection
        )

        # Combine toolbar button -- enabled/disabled on every selection
        # change in either panel; it stays in the Library group at all
        # times so the row doesn't reflow when the selection changes.
        self.image_view.list_widget.itemSelectionChanged.connect(
            self._update_combine_btn_visibility
        )
        self.outliner.list_widget.itemSelectionChanged.connect(
            self._update_combine_btn_visibility
        )
        self.combine_btn.clicked.connect(self._combine_selected_shapes)

        # Create Control from edge selection
        self.create_ctrl_btn.clicked.connect(self._create_control_from_selection)

        # Replace Control in Maya viewport (context menus, double-click --
        # no dedicated toolbar button: it was a third way to trigger the
        # same action already covered by these two).
        self.outliner.replace_action.triggered.connect(
            self._replace_control_in_viewport
        )
        self.image_view.replace_action.triggered.connect(
            self._replace_control_in_viewport
        )
        self.outliner.apply_requested.connect(self._replace_control_in_viewport)
        self.image_view.apply_requested.connect(self._replace_control_in_viewport)
        self.outliner.search_changed.connect(self.image_view.apply_filter)

        # Duplicate from context menus and toolbar
        self.outliner.duplicate_action.triggered.connect(self._duplicate_shape)
        self.image_view.duplicate_action.triggered.connect(self._duplicate_shape)
        self.duplicate_btn.clicked.connect(self._duplicate_shape)

        # Remove from context menus and toolbar
        self.outliner.remove_action.triggered.connect(self._delete_shape)
        self.image_view.remove_action.triggered.connect(self._delete_shape)
        self.remove_btn.clicked.connect(self._delete_shape)

        # Reset color from context menus
        self.outliner.reset_color_action.triggered.connect(self._reset_color)
        self.image_view.reset_color_action.triggered.connect(self._reset_color)

        # Set color from the outliner's context menu -- ImageView's own
        # Color... opens its own picker (it has shape dicts to seed the
        # initial color from); the outliner has none, so this fetches the
        # current color from the presenter instead.
        self.outliner.color_action.triggered.connect(self._pick_color_for_selection)

        # Rename
        self.image_view.shape_renamed.connect(self._rename_shape)
        self.outliner.shape_renamed.connect(self._rename_shape)

        # Combine
        self.image_view.combine_requested.connect(self._combine_shapes)
        self.outliner.combine_requested.connect(self._combine_shapes)
        self.image_view.join_requested.connect(self._join_shapes)
        self.outliner.join_requested.connect(self._join_shapes)

        # Rotatable preview: persist the angle a drag leaves it at.
        self.outliner.preview.rotation_changed.connect(self._on_preview_rotated)

        # Sub-shapes submenu -- rebuilt right before each menu opens, since
        # neither view holds the presenter needed to read the selected
        # shape's own curves (same split as the outliner's Color... above).
        self.outliner.context_menu_about_to_show.connect(
            lambda: self._populate_sub_shapes_menu(self.outliner)
        )
        self.image_view.context_menu_about_to_show.connect(
            lambda: self._populate_sub_shapes_menu(self.image_view)
        )
        # Thumbnail angle: set from the preview's right-click, undone by
        # "Reset Thumbnail", which only shows for a shape that has one.
        self.outliner.preview.thumbnail_requested.connect(self._set_thumbnail_from_preview)
        self.outliner.reset_thumbnail_action.triggered.connect(self._reset_thumbnail)
        self.image_view.reset_thumbnail_action.triggered.connect(self._reset_thumbnail)
        self.outliner.context_menu_about_to_show.connect(
            lambda: self._update_reset_thumbnail_action(self.outliner)
        )
        self.image_view.context_menu_about_to_show.connect(
            lambda: self._update_reset_thumbnail_action(self.image_view)
        )

        # Inline expand/collapse -- the arrow (outliner) / thumbnail
        # corner badge (grid) toggled for a combined shape, and a curve
        # row's own right-click, opened as a small ad-hoc menu instead of
        # the shape-level context_menu.
        self.outliner.expand_toggle_requested.connect(
            lambda key: self._toggle_sub_shapes(self.outliner, key)
        )
        self.image_view.expand_toggle_requested.connect(
            lambda key: self._toggle_sub_shapes(self.image_view, key)
        )
        self.outliner.curve_context_menu_requested.connect(self._open_curve_menu)
        self.image_view.curve_context_menu_requested.connect(self._open_curve_menu)

        # Drag-to-reorder (outliner only — see groups_view.py's module docstring)
        self.outliner.order_changed.connect(self._reorder_shapes)

        # Rotate 90° (a "+" and a "-" per axis; right-click reverses either)
        for ax, plus, minus in (
            ("x", self.rot_x_btn, self.rot_x_neg_btn),
            ("y", self.rot_y_btn, self.rot_y_neg_btn),
            ("z", self.rot_z_btn, self.rot_z_neg_btn),
        ):
            plus.clicked.connect(lambda _=False, a=ax: self._rotate_cvs(a, 90))
            minus.clicked.connect(lambda _=False, a=ax: self._rotate_cvs(a, -90))
            plus.customContextMenuRequested.connect(
                lambda _, a=ax: self._rotate_cvs(a, -90)
            )
            minus.customContextMenuRequested.connect(
                lambda _, a=ax: self._rotate_cvs(a, 90)
            )

        # Quick size / shape / colour / line-width actions
        self.size_down_btn.clicked.connect(lambda: self._scale_quick(0.8))
        self.size_up_btn.clicked.connect(lambda: self._scale_quick(1.25))
        self.match_size_btn.clicked.connect(self._match_size)
        self.copy_shape_btn.clicked.connect(self._copy_shape)
        self.color_by_side_btn.clicked.connect(self._color_by_side)
        for btn in self.color_preset_btns:
            btn.clicked.connect(
                lambda _=False, b=btn: self._set_viewport_color(b.property("rgb"))
            )
            btn.customContextMenuRequested.connect(
                lambda _pos, b=btn: self._edit_color_preset(b)
            )
        for width, btn in self.line_width_btns.items():
            btn.clicked.connect(lambda _=False, w=width: self._set_line_width(w))
        self.line_width_reset_btn.clicked.connect(lambda: self._set_line_width(0))
        self.fine_adjust_btn.clicked.connect(self._toggle_fine_adjust)

        # Mirror selected controls across the chosen axis.
        self.mirror_btn.clicked.connect(self._mirror_controls)

        # Scale controls (CV-level scale of selected Maya controls)
        # Slider: pressed → open undo chunk, valueChanged → apply incremental
        # factor, released → close chunk + snap back to 100%. The X/Y/Z axis
        # checkboxes gate which object-space axes every scale gesture touches.
        self.scale_slider.sliderPressed.connect(self._scale_slider_pressed)
        self.scale_slider.valueChanged.connect(self._scale_slider_changed)
        self.scale_slider.sliderReleased.connect(self._scale_slider_released)
        # returnPressed (not editingFinished) so focus loss does not apply.
        self.scale_spin.lineEdit().returnPressed.connect(self._scale_apply_manual)
        self.scale_reset_btn.clicked.connect(self._scale_reset)
        for cb in self.scale_axis_cbs.values():
            cb.toggled.connect(self._on_scale_axis_changed)
        # Catches clicks on the slider while every axis gate is off -- see
        # eventFilter and _set_axis_gate/_on_scale_axis_changed.
        self.scale_slider.installEventFilter(self)

        # Move controls — same drag lifecycle as scale, on one axis at a time.
        self.move_slider.sliderPressed.connect(self._move_slider_pressed)
        self.move_slider.valueChanged.connect(self._move_slider_changed)
        self.move_slider.sliderReleased.connect(self._move_slider_released)
        self.move_spin.lineEdit().returnPressed.connect(self._move_apply_manual)
        self.move_reset_btn.clicked.connect(self._move_reset)
        self.center_on_pivot_btn.clicked.connect(self._center_on_pivot)
        self.center_pivot_on_shape_btn.clicked.connect(self._center_pivot_on_shape)
        for btn in self.move_axis_btns.values():
            btn.toggled.connect(self._on_move_axis_changed)
        self.move_slider.installEventFilter(self)

        # Rotate controls — same drag lifecycle again. Its axis picker is
        # exclusive, so there is always an axis and no gate to install.
        self.rotate_slider.installEventFilter(self)
        self.rotate_slider.sliderPressed.connect(self._rotate_slider_pressed)
        self.rotate_slider.valueChanged.connect(self._rotate_slider_changed)
        self.rotate_slider.sliderReleased.connect(self._rotate_slider_released)
        # Through a lambda: bound straight to the method, PySide6 printed
        # "Slot 'ImageView::' not found" while tearing the panel down at
        # interpreter exit (seen in the offscreen test run).
        self.rotate_spin.lineEdit().returnPressed.connect(
            lambda: self._rotate_apply_manual()
        )
        self.rotate_reset_btn.clicked.connect(self._rotate_reset)
        for btn in self.rotate_axis_btns.values():
            btn.toggled.connect(self._on_rotate_axis_changed)
        self.rotate_center_cb.toggled.connect(self._save_settings)

        # Both start with every default axis ticked (Scale) or X ticked
        # (Move), so both start enabled -- these just make that explicit
        # rather than relying on QWidget's own default enabled state.
        self._set_axis_gate(self.scale_slider, bool(self._checked_axes()))
        self._set_axis_gate(self.move_slider, bool(self._checked_move_axes()))
        self._set_axis_gate(self.rotate_slider, bool(self._checked_rotate_axes()))

        # Settings dialog — the Scale/Move/Rotate multipliers.
        self.settings_dialog.scale_multiplier_spin.valueChanged.connect(
            self._on_scale_multiplier_changed
        )
        self.settings_dialog.move_multiplier_spin.valueChanged.connect(
            self._on_move_multiplier_changed
        )
        self.settings_dialog.rotate_multiplier_spin.valueChanged.connect(
            self._on_rotate_multiplier_changed
        )
        self.settings_dialog.max_inline_subshapes_spin.valueChanged.connect(
            self._on_max_inline_subshapes_changed
        )

        # Settings dialog — panel visibility toggles.
        self.settings_dialog.show_search_cb.toggled.connect(
            self.outliner.search_frame.setVisible
        )
        self.settings_dialog.show_preview_cb.toggled.connect(
            self.outliner.preview.setVisible
        )
        self.settings_dialog.show_control_settings_cb.toggled.connect(
            self.settings_group.setVisible
        )
        self.settings_dialog.show_search_cb.toggled.connect(self._save_settings)
        self.settings_dialog.show_preview_cb.toggled.connect(self._save_settings)
        self.settings_dialog.show_search_cb.toggled.connect(
            lambda _on: self._update_outliner_visibility()
        )
        self.settings_dialog.show_preview_cb.toggled.connect(
            lambda _on: self._update_outliner_visibility()
        )
        self.settings_dialog.show_control_settings_cb.toggled.connect(self._save_settings)

        # View > Panel View -- same three toggles, kept in sync with the
        # Settings dialog's checkboxes both ways. setChecked() only emits
        # toggled when the value actually changes, so this pair of
        # connections settles in one step each way without looping.
        self.menu_bar.show_search_action.toggled.connect(
            self.settings_dialog.show_search_cb.setChecked
        )
        self.settings_dialog.show_search_cb.toggled.connect(
            self.menu_bar.show_search_action.setChecked
        )
        self.menu_bar.show_preview_action.toggled.connect(
            self.settings_dialog.show_preview_cb.setChecked
        )
        self.settings_dialog.show_preview_cb.toggled.connect(
            self.menu_bar.show_preview_action.setChecked
        )
        self.menu_bar.show_control_settings_action.toggled.connect(
            self.settings_dialog.show_control_settings_cb.setChecked
        )
        self.settings_dialog.show_control_settings_cb.toggled.connect(
            self.menu_bar.show_control_settings_action.setChecked
        )

        # Settings dialog — Mirror's L/R naming override.
        self.settings_dialog.mirror_detect_tokens_btn.clicked.connect(
            self._detect_mirror_tokens
        )
        self.settings_dialog.mirror_left_token_edit.editingFinished.connect(
            self._save_settings
        )
        self.settings_dialog.mirror_right_token_edit.editingFinished.connect(
            self._save_settings
        )
        self.settings_dialog.mirror_center_token_edit.editingFinished.connect(
            self._save_settings
        )
        for swatch in self.settings_dialog.side_color_swatches.values():
            swatch.color_changed.connect(lambda _rgb: self._save_settings())

        # Viewport control colour — pick applies live, R clears the override.
        self.viewport_color_swatch.color_changed.connect(self._set_viewport_color)
        self.viewport_color_reset_btn.clicked.connect(self._reset_viewport_color)

        # Color
        self.image_view.color_picked.connect(self._on_grid_color_picked)

        # Menu bar
        self.menu_bar.export_db_action.triggered.connect(self._export_db)
        self.menu_bar.import_db_action.triggered.connect(self._import_db)
        self.menu_bar.save_scene_ctrls_action.triggered.connect(self._save_scene_controls)
        self.menu_bar.save_selected_ctrls_action.triggered.connect(self._save_selected_controls)
        self.menu_bar.load_scene_ctrls_action.triggered.connect(self._load_scene_controls)
        self.menu_bar.open_log_action.triggered.connect(self._open_log)
        self.menu_bar.about_action.triggered.connect(self._show_about)

        # Library Undo/Redo. The menu reads the labels when it opens; the
        # shortcuts only fire with focus in the library list or grid, so
        # Ctrl+Z anywhere else (the viewport, Control Settings) is still
        # Maya's own scene undo.
        self.menu_bar.edit_menu.aboutToShow.connect(self._refresh_library_undo_actions)
        self.menu_bar.undo_library_action.triggered.connect(self._undo_library)
        self.menu_bar.redo_library_action.triggered.connect(self._redo_library)
        # QShortcut lives in QtGui on PySide6, QtWidgets on PySide2.
        shortcut_cls = getattr(QtGui, "QShortcut", None) or QtWidgets.QShortcut
        self._library_shortcuts = []
        for widget in (self.outliner, self.image_view):
            # Spelled out rather than QKeySequence.Undo/.Redo: Redo's
            # standard binding IS Ctrl+Shift+Z on Linux/macOS, and the same
            # key bound twice is ambiguous, so neither would fire.
            for keys, slot in (
                ("Ctrl+Z", self._undo_library),
                ("Ctrl+Y", self._redo_library),
                ("Ctrl+Shift+Z", self._redo_library),
            ):
                shortcut = shortcut_cls(QtGui.QKeySequence(keys), widget)
                shortcut.setContext(QtCore.Qt.WidgetWithChildrenShortcut)
                shortcut.activated.connect(slot)
                self._library_shortcuts.append(shortcut)
        self.menu_bar.settings_action.triggered.connect(self._open_settings_dialog)
        self.menu_bar.expand_all_action.triggered.connect(self._expand_all_sub_shapes)
        self.menu_bar.collapse_all_action.triggered.connect(self._collapse_all_sub_shapes)

        # Persist settings immediately — closeEvent may not fire in Maya
        # workspace control mode when the panel is hidden/closed.
        self.image_view.size_slider.valueChanged.connect(self._save_settings)
        self.replace_name_cb.toggled.connect(self._save_settings)
        self.replace_color_cb.toggled.connect(self._save_settings)
        self.scale_center_cb.toggled.connect(self._save_settings)
        self.mirror_axis_combo.currentTextChanged.connect(self._save_settings)

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------

    def _load_shapes(self) -> None:
        """Load all shapes from the database and populate both panels."""
        all_shapes = self._presenter.list_shapes()  # full shape dicts
        self._shape_labels = shape_labels(all_shapes)
        self.outliner.populate(self._shape_labels)
        self.image_view.populate(all_shapes)
        # Which rows get the Sub-shapes arrow -- decided from cv_data
        # already in hand, no extra presenter round trip per shape.
        combined = {
            s["name"] for s in all_shapes
            if curve_count(s.get("cv_data"), s.get("degree", 1)) >= 2
        }
        self.outliner.mark_combined(combined)
        self.image_view.mark_combined(combined)

    def _current_key(self) -> str | None:
        """Return the selected shape's key -- including when what's
        actually selected is one of its expanded curve rows, so the
        preview and double-click-to-replace keep working on the parent
        control instead of going blank (curve rows carry no UserRole,
        by design -- see _current_curve_selection)."""
        key = self.image_view.selected_key() or self.outliner.selected_key()
        if key:
            return key
        curve = self._current_curve_selection()
        return curve[0] if curve else None

    def _selected_keys(self) -> list:
        """Return all selected shape keys from image view or outliner."""
        keys = self.image_view.selected_keys()
        if not keys:
            keys = self.outliner.selected_keys()
        return keys

    def _insert_shape_ui(
        self, key: str, label: str, after_key: str | None = None, select: bool = False
    ) -> None:
        """Insert one shape into both UI panels and local labels cache.

        Appended at the end by default. Pass ``after_key`` to place it
        right next to that shape instead of at the end of a long library —
        used when duplicating, since the database already orders the copy
        that way.

        ``select`` scrolls both panels to the new shape and selects it --
        passed from Create Control so a shape appended to the end of a
        long library is actually visible, not just added off-screen.
        Also passed by Combine and Join, so the result they just made is the
        selection. Left off for Duplicate (not asked for there);
        Duplicate in particular can insert several shapes in one pass,
        where re-selecting on every single one would just leave the last
        one highlighted for no clear reason.
        """
        shape = self._presenter.get_shape(key)
        if not shape:
            return
        self._shape_labels[key] = label
        self.image_view.add_shape_item(shape, after_key=after_key, select=select)
        self.outliner.add_shape_item(key, label, after_key=after_key, select=select)

    def _sync_outliner_from_image_selection(self) -> None:
        """Mirror the image grid's full selection → outliner. Ctrl+click safe."""
        with self._presenter.selection_sync() as acquired:
            if not acquired:
                return
            self._mirror_selection(
                source=self.image_view, target=self.outliner
            )

    def _sync_image_from_outliner_selection(self) -> None:
        """Mirror the outliner's full selection → image grid. Ctrl+click safe."""
        with self._presenter.selection_sync() as acquired:
            if not acquired:
                return
            self._mirror_selection(
                source=self.outliner, target=self.image_view
            )

    def _mirror_selection(self, source, target) -> None:
        """Shared mirror logic: copy ``source``'s selection into ``target``."""
        keys = set(source.selected_keys())
        current_key = source.selected_key()
        curve = self._current_curve_selection()
        if not current_key:
            current_key = curve[0] if curve else None
            # A curve row carries no Qt.UserRole (see base_shape_list.py),
            # so on its own it never lands in ``keys`` below -- the target
            # panel's list_widget ended up with NOTHING selected, even
            # though a sub-shape row was clearly selected in the source.
            # Selecting the parent row here at least shows *something*
            # selected on both sides, even when the target has this
            # shape's sub-shapes collapsed and so has nowhere to mirror
            # the curve row itself. Reported live ("cuando seleccion en
            # grid una shape no se seleccion en la lista").
            if current_key:
                keys.add(current_key)
        # Every selected curve row belonging to current_key, so a
        # ctrl+click multi-selection of sub-shape rows mirrors as a
        # whole, not just the last one clicked.
        source_curve_indices = {
            c[1]
            for c in (item.data(CURVE_ROLE) for item in source.list_widget.selectedItems())
            if c is not None and current_key is not None and c[0] == current_key
        }
        lw = target.list_widget
        lw.clearSelection()
        current_curve_item = None
        for i in range(lw.count()):
            item = lw.item(i)
            if not item:
                continue
            k = item.data(QtCore.Qt.UserRole)
            if k in keys:
                item.setSelected(True)
            if k == current_key:
                lw.setCurrentItem(item, QtCore.QItemSelectionModel.NoUpdate)
            # Mirror the sub-shape row itself too, not just its parent --
            # only possible when this shape is ALSO expanded in the
            # target panel, which is why the parent fallback above still
            # matters on its own. Reported live ("cuando seleccion en la
            # lista se selecciona en la grid si los controles pero no
            # las shapes").
            curve_data = item.data(CURVE_ROLE)
            if (
                curve_data is not None
                and curve_data[0] == current_key
                and curve_data[1] in source_curve_indices
            ):
                item.setSelected(True)
                if curve is not None and curve_data == curve:
                    current_curve_item = item
        if current_curve_item is not None:
            lw.setCurrentItem(current_curve_item, QtCore.QItemSelectionModel.NoUpdate)
        if current_key:
            self._update_preview(current_key)
            # Selecting sub-shape row(s) highlights them in the preview --
            # otherwise the click-to-select highlight instantly vanished,
            # since _update_preview's set_shape() above always resets it.
            # Every selected curve row for this shape gets emphasized, not
            # just the last one clicked -- ctrl+click-selecting two
            # sub-shape rows used to leave only one highlighted. Reported
            # live ("si seleccion dos shapes queda resalta una sola,
            # tendria que quedar resaltadas las dos seleccionadas").
            self.outliner.preview.set_selected_indices(
                self._selected_curve_indices(current_key)
            )
        else:
            self.outliner.preview.clear_shape()

    def _selected_curve_indices(self, key: str) -> set:
        """Every curve index selected, in either panel, that belongs to
        ``key`` -- covers ctrl+click-selecting several sub-shape rows of
        the same combined control at once."""
        indices = set()
        for view in (self.image_view, self.outliner):
            for item in view.list_widget.selectedItems():
                curve = item.data(CURVE_ROLE)
                if curve is not None and curve[0] == key:
                    indices.add(curve[1])
        return indices

    def _update_preview(self, key: str) -> None:
        """Sync the outliner's rotatable preview to the selected shape,
        restoring the angle it was last left at (see
        _on_preview_rotated) rather than always resetting to the
        default view."""
        shape = self._presenter.get_shape(key)
        if not shape:
            self.outliner.preview.clear_shape()
            return
        self.outliner.preview.set_shape(
            shape.get("cv_data"), shape.get("degree", 1), shape.get("color"),
            pitch=shape.get("preview_pitch"), yaw=shape.get("preview_yaw"),
        )

    def _set_thumbnail_from_preview(self, pitch: float, yaw: float) -> None:
        """Draw the current shape's grid thumbnail from the preview's view."""
        key = self._current_key()
        if not key:
            return
        self._presenter.set_thumbnail_rotation(key, pitch, yaw)
        self._refresh_shape_display(key)

    def _reset_thumbnail(self) -> None:
        """Back to the default thumbnail for every selected shape."""
        keys = self._selected_keys()
        if not keys:
            return
        with self._presenter.library_step("Reset Thumbnail"):
            for key in keys:
                self._presenter.reset_thumbnail(key)
        for key in keys:
            self._refresh_shape_display(key)

    def _update_reset_thumbnail_action(self, view) -> None:
        """Show "Reset Thumbnail" only when a selected shape's thumbnail was
        set from the preview."""
        keys = self._selected_keys()
        view.reset_thumbnail_action.setVisible(
            any(self.image_view.has_custom_thumbnail(k) for k in keys)
        )

    def _on_preview_rotated(self, pitch: float, yaw: float) -> None:
        """Persist the rotatable preview's angle onto whichever shape it's
        currently showing, so re-selecting that shape later opens the
        preview at the same angle it was left at. Reported live
        ("cuando vuelvo a clickear el item, abre el preview en la misma
        posicion que lo deje")."""
        key = self._current_key()
        if key:
            self._presenter.update_preview_rotation(key, pitch, yaw)

    # ------------------------------------------------------------------
    # Shape operations
    # ------------------------------------------------------------------

    def _duplicate_shape(self) -> None:
        """Duplicate all selected shapes with granular UI update."""
        keys = self._selected_keys()
        if not keys:
            return
        # Simplest correct behaviour, not worth preserving through: a
        # duplicated combined shape is itself a new key, so there is no
        # single "still the same expanded shape" to restore afterward.
        self.outliner.collapse_all()
        self.image_view.collapse_all()
        source_combined_keys = self.outliner.combined_keys()
        new_combined = set()
        for source_key, new_name, label in self._presenter.duplicate_shapes(keys):
            self._insert_shape_ui(new_name, label, after_key=source_key)
            # A duplicate copies its source's cv_data byte for byte, so
            # "was the source combined" is enough to know the copy is
            # too -- same gap _create_control_from_selection just had:
            # _insert_shape_ui only adds the row, nothing else marks a
            # freshly inserted one expandable.
            if source_key in source_combined_keys:
                new_combined.add(new_name)
        if new_combined:
            combined = self.outliner.combined_keys() | new_combined
            self.outliner.mark_combined(combined)
            self.image_view.mark_combined(combined)

    def _combine_shapes(self, keys: list[str]) -> None:
        """Merge the given shapes' curves into one new library shape."""
        self.outliner.collapse_all()
        self.image_view.collapse_all()
        result = self._presenter.combine_shapes(keys)
        if result:
            new_name, label = result
            # Select the new shape (and scroll to it): it lands at the end of
            # the library, and the selection used to stay on the sources.
            self._insert_shape_ui(new_name, label, select=True)
            combined = self.outliner.combined_keys() | {new_name}
            self.outliner.mark_combined(combined)
            self.image_view.mark_combined(combined)

    def _join_shapes(self, keys: list[str], tolerance: float | None = None) -> None:
        """Weld the given shapes' geometry end-to-end into one new curve.

        Unlike _combine_shapes, the result is never a combined (multi-
        curve) shape -- join_shapes always produces exactly one curve --
        so there's no mark_combined bookkeeping to update afterward."""
        self.outliner.collapse_all()
        self.image_view.collapse_all()
        result = self._presenter.join_shapes(keys, tolerance=tolerance)
        if isinstance(result, JoinCurvesResult):
            self._offer_join_retry(result, lambda new_tol: self._join_shapes(keys, new_tol))
        elif result:
            new_name, label = result
            self._insert_shape_ui(new_name, label, select=True)

    def _offer_join_retry(self, result: JoinCurvesResult, retry) -> None:
        """Show a Join failure, and -- only when it was specifically
        "some curves are too far apart" (see JoinCurvesResult.
        suggested_tolerance) -- offer to retry THIS ONE attempt with a
        looser tolerance instead of just failing outright.

        Deliberately a one-off retry, not a Settings value: requested
        live specifically so a bigger tolerance never silently applies
        to some OTHER, unrelated join later -- the exact distance is
        shown so the user can judge whether it still looks like a real
        gap or is quietly bridging pieces that were never meant to
        touch (see shape_data.join_curves' own docstring for a real
        example of both).
        """
        if result.suggested_tolerance is None:
            QtWidgets.QMessageBox.warning(self, "Join", result.error)
            return
        if self._confirm(
            "Join",
            f"{result.error}\n\n"
            f"Retry allowing gaps up to {result.suggested_tolerance:.4g} units?",
            "Retry", default_action=True,
        ):
            retry(result.suggested_tolerance)

    def _combine_selected_shapes(self) -> None:
        """Combine toolbar button handler -- combines the current selection.

        The context menu's Combine passes its own keys straight to
        _combine_shapes (see combine_requested above); this button has no
        such payload, so it reads the current selection itself. Only
        visible with 2+ shapes selected (_update_combine_btn_visibility),
        so the len() guard here is a safety net, not the normal path.
        """
        keys = self._selected_keys()
        if len(keys) >= 2:
            self._combine_shapes(keys)

    def _update_combine_btn_visibility(self) -> None:
        """Enable the Combine toolbar button only while it would do something."""
        self.combine_btn.setEnabled(len(self._selected_keys()) >= 2)

    def _reorder_shapes(self, ordered_keys: list[str]) -> None:
        """Persist a drag reorder from the outliner and mirror it in the grid."""
        self._presenter.reorder_shapes(ordered_keys)
        self.image_view.reorder_to(ordered_keys)

    def _rename_shape(self, old_key: str, new_label: str) -> None:
        """Rename a shape in the database and update views in-place."""
        # Collapse first: a child row's own identity is (parent_key,
        # index), and old_key is about to stop existing -- rename_shape_item
        # already migrates _combined_keys/_expanded's bookkeeping to
        # new_key, but the child rows themselves still need re-inserting
        # under whatever curves new_key now has (rename can't otherwise
        # change curve count, but this keeps the two paths -- rename and
        # everything else that collapses first -- consistent).
        self.outliner.collapse(old_key)
        self.image_view.collapse(old_key)
        new_key = self._presenter.rename_shape(old_key, new_label)
        self._shape_labels.pop(old_key, None)
        self._shape_labels[new_key] = new_label
        self.image_view.rename_shape_item(old_key, new_key, new_label)
        self.outliner.rename_shape_item(old_key, new_key, new_label)

    def _choose(
        self,
        title: str,
        text: str,
        choices: list[tuple[str, QtWidgets.QMessageBox.ButtonRole]],
        default: str | None = None,
        info: str | None = None,
        destructive: bool = False,
    ) -> str | None:
        """Ask a question in the panel's own dialog style and return the
        label of the chosen button, or None for Cancel.

        One button per ``(label, role)`` in *choices*, then Cancel, which
        Escape presses. *default* names the button Enter presses; None
        makes it Cancel, so a stray Enter never destroys anything.
        """
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(title)
        box.setIcon(
            QtWidgets.QMessageBox.Warning if destructive
            else QtWidgets.QMessageBox.Question
        )
        box.setText(text)
        if info:
            box.setInformativeText(info)
        labels = {box.addButton(label, role): label for label, role in choices}
        cancel_btn = box.addButton("Cancel", QtWidgets.QMessageBox.RejectRole)
        box.setDefaultButton(
            next((b for b, label in labels.items() if label == default), cancel_btn))
        box.setEscapeButton(cancel_btn)
        box.exec_()
        return labels.get(box.clickedButton())

    def _confirm(
        self,
        title: str,
        text: str,
        action: str,
        info: str | None = None,
        destructive: bool = False,
        default_action: bool = False,
    ) -> bool:
        """Ask a yes/no question in the panel's own dialog style.

        Two clearly named buttons ("Remove" / "Cancel" rather than Yes / No).
        Cancel is the default unless ``default_action`` says otherwise, so a
        stray Enter never destroys anything. Returns True when ``action``
        was chosen.
        """
        role = (QtWidgets.QMessageBox.DestructiveRole if destructive
                else QtWidgets.QMessageBox.AcceptRole)
        return self._choose(
            title, text, [(action, role)],
            default=action if default_action else None,
            info=info, destructive=destructive,
        ) == action

    def _delete_shape(self) -> None:
        """Delete all selected shapes from the database."""
        keys = self._selected_keys()
        if not keys:
            return
        count = len(keys)
        if count == 1:
            label = self._shape_labels.get(keys[0], keys[0])
            msg = f'Remove "{label}" from the library?'
        else:
            msg = f"Remove {count} shapes from the library?"
        if not self._confirm(
            "Remove shape", msg, "Remove",
            info="Edit > Undo (Ctrl+Z in the library) brings it back.",
            destructive=True,
        ):
            return
        self._presenter.delete_shapes(keys)
        for key in keys:
            self._shape_labels.pop(key, None)
        self.image_view.remove_shape_items(keys)
        self.outliner.remove_shape_items(keys)

    def _pick_color_for_selection(self) -> None:
        """Open the compact color picker for the outliner's Color... action.

        Seeds the dialog from the presenter's stored color for the first
        selected key (ImageView's own picker does the equivalent lookup
        against its cached shape dicts) and applies through the same
        _set_color path the toolbar swatch and ImageView's picker use.
        """
        from control_me.views.widgets import _CompactColorDialog

        keys = self._selected_keys()
        if not keys:
            return
        shape = self._presenter.get_shape(keys[0])
        initial = (decode_color(shape.get("color")) if shape else None) or (1.0, 1.0, 0.0)
        dlg = _CompactColorDialog(initial_rgb=initial, parent=self)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        self._set_color(dlg.result_rgb())

    def _current_curve_selection(self) -> tuple[str, int] | None:
        """(parent_key, curve_index) for a currently selected curve row in
        either panel, or None.

        Curve rows carry no ``Qt.UserRole`` on purpose (see
        base_shape_list.py's module docstring), which is exactly why
        _selected_keys() -- and so the toolbar's Color swatch/Reset
        Color -- never saw them at all: selecting "Shape 1" under a
        combined control and hitting the toolbar's Reset Color silently
        did nothing, since _selected_keys() came back empty. Checked
        here specifically, ahead of the whole-shape path.
        """
        for view in (self.image_view, self.outliner):
            item = view.list_widget.currentItem()
            if item is not None and item.isSelected():
                curve = item.data(CURVE_ROLE)
                if curve is not None:
                    return curve
        return None

    def _on_grid_color_picked(self, shape_name: str, rgb: tuple) -> None:
        """The grid's own inline Color... context action -- always
        applies to the exact shape whose menu was opened, never
        "whatever happens to be selected" the way _set_color (the
        toolbar swatch's own handler, which intentionally IS selection-
        based for its own multi-select support) does.

        Reported live: right-clicking a shape's Color... while it
        wasn't also the current selection visibly recolored its
        thumbnail (ImageView.update_shape_color already does that
        locally, before this signal even fires) but silently never
        reached the database -- _set_color's selection-based path found
        no selected keys (or the WRONG ones, under multi-select) to
        apply to, and just returned. The thumbnail then quietly lied
        about what was actually saved until the next fresh fetch (e.g.
        dragging that shape into the viewport) showed the old color
        again.
        """
        self._presenter.set_shapes_color([shape_name], rgb)
        self._refresh_shape_display(shape_name)

    def _set_color(self, rgb: tuple) -> None:
        curve = self._current_curve_selection()
        if curve is not None:
            key, index = curve
            self._presenter.set_curve_color(key, index, rgb)
            self._refresh_shape_display(key)
            return
        keys = self._selected_keys()
        if not keys:
            return
        self._presenter.set_shapes_color(keys, rgb)
        for key in keys:
            self._refresh_shape_display(key)

    def _reset_color(self) -> None:
        curve = self._current_curve_selection()
        if curve is not None:
            key, index = curve
            self._presenter.reset_curve_color(key, index)
            self._refresh_shape_display(key)
            return
        keys = self._selected_keys()
        if not keys:
            return
        self._presenter.reset_shapes_color(keys)
        for key in keys:
            self._refresh_shape_display(key)

    # ------------------------------------------------------------------
    # Sub-shapes context menu — per-curve rename/color for a combined shape
    # ------------------------------------------------------------------

    def _populate_sub_shapes_menu(self, view) -> None:
        """Rebuild ``view.sub_shapes_menu`` right before it's shown.

        Disabled with anything other than exactly one shape selected, or a
        selected shape with fewer than 2 curves -- Sub-shapes only means
        something for a single combined control, and combine_action's own
        "2+ shapes selected" guard is a different question (combining whole
        shapes vs. editing one shape's own curves).
        """
        menu = view.sub_shapes_menu
        menu.clear()
        keys = view.selected_keys()
        if len(keys) != 1:
            menu.menuAction().setEnabled(False)
            return
        key = keys[0]
        curves = self._presenter.get_shape_curves(key)
        if len(curves) < 2:
            menu.menuAction().setEnabled(False)
            return
        menu.menuAction().setEnabled(True)
        for i, curve in enumerate(curves):
            label = curve.get("name") or f"Shape {i + 1}"
            curve_menu = menu.addMenu(label)
            curve_menu.addAction("Rename...").triggered.connect(
                lambda _=None, k=key, idx=i: self._rename_sub_curves([(k, idx)])
            )
            curve_menu.addAction("Color...").triggered.connect(
                lambda _=None, k=key, idx=i: self._pick_sub_curve_color([(k, idx)])
            )
            curve_menu.addAction("Reset Color").triggered.connect(
                lambda _=None, k=key, idx=i: self._reset_sub_curve_color([(k, idx)])
            )
            curve_menu.addSeparator()
            curve_menu.addAction("Remove").triggered.connect(
                lambda _=None, k=key, idx=i: self._remove_sub_curves([(k, idx)])
            )

    def _rename_sub_curves(self, curves: list[tuple[str, int]]) -> None:
        """Rename one or more selected sub-shape (curve) rows.

        A single curve gets Qt's normal text-prompt dialog, seeded with its
        current name. With several selected, prompt once for a base name
        and number each curve from it (Name 1, Name 2, ...) -- same
        collision-avoiding convention BaseShapeList._on_rename_action
        already uses for multi-selected whole shapes.
        """
        if len(curves) == 1:
            key, index = curves[0]
            shape_curves = self._presenter.get_shape_curves(key)
            current = shape_curves[index].get("name") if index < len(shape_curves) else None
            new_name, ok = QtWidgets.QInputDialog.getText(
                self, "Rename Sub-shape", "Name:", text=current or f"Shape {index + 1}"
            )
            new_name = new_name.strip()
            if not ok or not new_name:
                return
            self._presenter.rename_curve(key, index, new_name)
            self._refresh_shape_display(key)
            return

        base, ok = QtWidgets.QInputDialog.getText(
            self, "Rename Sub-shapes", "New base name:"
        )
        base = base.strip()
        if not ok or not base:
            return
        with self._presenter.library_step("Rename Sub-shapes"):
            for i, (key, index) in enumerate(curves, start=1):
                self._presenter.rename_curve(key, index, f"{base} {i}")
        for key in {k for k, _ in curves}:
            self._refresh_shape_display(key)

    def _pick_sub_curve_color(self, curves: list[tuple[str, int]]) -> None:
        """Open one color picker and apply it to every curve in *curves*."""
        from control_me.views.widgets import _CompactColorDialog

        key0, index0 = curves[0]
        shape_curves = self._presenter.get_shape_curves(key0)
        initial = (shape_curves[index0].get("color") if index0 < len(shape_curves) else None) or (1.0, 1.0, 0.0)
        dlg = _CompactColorDialog(initial_rgb=initial, parent=self)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        rgb = dlg.result_rgb()
        with self._presenter.library_step("Sub-shape Color"):
            for key, index in curves:
                self._presenter.set_curve_color(key, index, rgb)
        for key in {k for k, _ in curves}:
            self._refresh_shape_display(key)

    def _reset_sub_curve_color(self, curves: list[tuple[str, int]]) -> None:
        with self._presenter.library_step("Reset Sub-shape Color"):
            for key, index in curves:
                self._presenter.reset_curve_color(key, index)
        for key in {k for k, _ in curves}:
            self._refresh_shape_display(key)

    def _remove_sub_curves(self, curves: list[tuple[str, int]]) -> None:
        """Remove one or more selected sub-shape (curve) rows from their
        combined shape(s). Confirms once, like _delete_shape does for
        whole shapes.

        Removed highest-index-first per shape so an earlier index in the
        same batch doesn't shift out from under a later delete. The
        presenter/db side silently refuses to remove a shape's last
        remaining curve (see ShapeService.remove_curve) -- a shape needs
        at least one curve to have any geometry left.
        """
        count = len(curves)
        msg = "Remove this sub-shape?" if count == 1 else f"Remove {count} sub-shapes?"
        if not self._confirm(
            "Remove sub-shape", msg, "Remove",
            info="Edit > Undo (Ctrl+Z in the library) brings it back.",
            destructive=True,
        ):
            return
        by_key: dict[str, list[int]] = {}
        for key, index in curves:
            by_key.setdefault(key, []).append(index)
        with self._presenter.library_step("Remove Sub-shapes"):
            for key, indices in by_key.items():
                for index in sorted(indices, reverse=True):
                    self._presenter.remove_curve(key, index)
        for key in by_key:
            self._refresh_shape_display(key)
            # A shape that drops to its last curve is no longer "combined"
            # -- collapse it and drop its Sub-shapes arrow, same bookkeeping
            # _combine_shapes/_duplicate_shape already do when curve count
            # changes elsewhere (mark_combined is otherwise only recomputed
            # on a full _load_shapes()).
            if len(self._presenter.get_shape_curves(key)) < 2:
                self.outliner.collapse(key)
                self.image_view.collapse(key)
                remaining = self.outliner.combined_keys() - {key}
                self.outliner.mark_combined(remaining)
                self.image_view.mark_combined(remaining)

    def _join_sub_curves(
        self, curves: list[tuple[str, int]], tolerance: float | None = None
    ) -> None:
        """Weld 2+ selected sub-shape (curve) rows of ONE combined shape
        end-to-end into a single curve, replacing them in place.

        Every row must belong to the same shape -- there's no single
        shape to rewrite otherwise (Join Shapes on the shape-level
        context menu covers curves from different shapes, by producing a
        brand new one instead of editing either in place).
        """
        keys = {key for key, _ in curves}
        if len(keys) != 1:
            QtWidgets.QMessageBox.warning(
                self, "Join Sub-shapes",
                "Select sub-shapes from a single combined shape to join.",
            )
            return
        key = keys.pop()
        indices = [index for _, index in curves]
        result = self._presenter.join_curves(key, indices, tolerance=tolerance)
        if result is not None:
            self._offer_join_retry(
                result, lambda new_tol: self._join_sub_curves(curves, new_tol)
            )
            return
        self._refresh_shape_display(key)
        # A shape that drops to its last curve is no longer "combined" --
        # same bookkeeping _remove_sub_curves already does when curve
        # count changes.
        if len(self._presenter.get_shape_curves(key)) < 2:
            self.outliner.collapse(key)
            self.image_view.collapse(key)
            remaining = self.outliner.combined_keys() - {key}
            self.outliner.mark_combined(remaining)
            self.image_view.mark_combined(remaining)

    def _refresh_shape_display(self, key: str) -> None:
        """Re-render whatever currently shows ``key``'s (now stale) cv_data
        or curve list -- the grid thumbnail, the rotating preview, and
        either view's inline-expanded child rows if this shape is
        currently expanded there. Deliberately does NOT collapse -- e.g.
        the whole point of editing a curve is usually several edits in a
        row with the row left open (see plan doc).

        Used after ANY edit that can change ``key``'s cv_data/color --
        per-curve rename/color, but also a whole-shape Reset Color from
        the toolbar, which also strips every curve's own color in the DB
        (see database/manager.py's update_shape_color) but previously
        only ever re-rendered the parent's own icon, leaving an already-
        expanded child row showing its old, now-wrong color until the
        next collapse/re-expand.
        """
        shape = self._presenter.get_shape(key)
        if shape:
            self.image_view.refresh_shape_data(key, shape)
        if self.outliner.selected_key() == key:
            self._update_preview(key)
        for view in (self.outliner, self.image_view):
            if view.is_expanded(key):
                view.set_expanded_curves(key, self._presenter.get_shape_curves(key))

    def _toggle_sub_shapes(self, view, key: str) -> None:
        """Arrow/badge clicked for ``key`` in ``view`` -- expand or
        collapse it there, whichever it isn't right now, AND mirror the
        same change onto the other panel, so a control expanded in the
        outliner shows expanded in the grid too, and vice versa."""
        other = self.image_view if view is self.outliner else self.outliner
        if view.is_expanded(key):
            view.collapse(key)
            other.collapse(key)
            return
        curves = self._presenter.get_shape_curves(key)
        if len(curves) > self._presenter.max_inline_subshapes:
            self._warn_too_many_subshapes([key])
            return
        view.set_expanded_curves(key, curves)
        other.set_expanded_curves(key, curves)

    def _warn_too_many_subshapes(self, keys: list[str]) -> None:
        """Tell the user why one or more shapes didn't expand inline.

        Reported live: a shape saved with 5430 curves (almost certainly
        an accidental dense-mesh capture, not an intentional control)
        made View > Expand All Sub-shapes take over 2 seconds -- nearly
        all of it rendering that one shape's rows in the grid, which
        nobody could usefully browse row-by-row anyway. Refusing to
        inline-expand past the limit (Settings > Sub-shapes, 50 by
        default -- raisable at the user's own risk) keeps the normal
        case (a handful of curves) exactly as fast as before, and
        explains the skip instead of just silently doing nothing.
        """
        labels = ", ".join(f'"{self._shape_labels.get(k, k)}"' for k in keys)
        QtWidgets.QMessageBox.information(
            self,
            "Sub-shapes",
            f"{labels} — too many sub-shapes to expand inline "
            f"(limit {self._presenter.max_inline_subshapes}, "
            "see Settings > Sub-shapes to raise it).",
        )

    def _expand_all_sub_shapes(self) -> None:
        """View > Expand All Sub-shapes -- expand every combined control
        in both panels at once, mirroring _toggle_sub_shapes' per-key
        behaviour for the whole library in one go. Shapes over the
        configured limit are skipped (see _warn_too_many_subshapes)
        rather than expanded."""
        keys = self.outliner.combined_keys() | self.image_view.combined_keys()
        skipped: list[str] = []
        for key in keys:
            if self.outliner.is_expanded(key) and self.image_view.is_expanded(key):
                continue
            curves = self._presenter.get_shape_curves(key)
            if len(curves) > self._presenter.max_inline_subshapes:
                skipped.append(key)
                continue
            self.outliner.set_expanded_curves(key, curves)
            self.image_view.set_expanded_curves(key, curves)
        if skipped:
            self._warn_too_many_subshapes(skipped)

    def _collapse_all_sub_shapes(self) -> None:
        """View > Collapse All Sub-shapes -- the inverse of Expand All."""
        self.outliner.collapse_all()
        self.image_view.collapse_all()

    def _open_curve_menu(self, curves: list, global_pos) -> None:
        """One or more curve rows' own right-click -- a small ad-hoc menu,
        not the shape-level context_menu, reusing the same handlers the
        Sub-shapes submenu's per-curve entries already call. ``curves`` is
        every currently-selected curve row (base_shape_list.py's
        _show_context_menu), so Rename/Color/Reset Color/Remove all apply
        to the whole selection, not just the row the click landed on."""
        menu = QtWidgets.QMenu(self)
        menu.addAction("Rename...").triggered.connect(
            lambda: self._rename_sub_curves(curves)
        )
        menu.addAction("Color...").triggered.connect(
            lambda: self._pick_sub_curve_color(curves)
        )
        menu.addAction("Reset Color").triggered.connect(
            lambda: self._reset_sub_curve_color(curves)
        )
        menu.addSeparator()
        # Only meaningful with 2+ curve rows from the SAME shape selected
        # -- curves from different shapes have no one shape to update in
        # place (Join Shapes on the shape-level context menu covers that
        # case instead, by producing a brand new shape).
        join_action = menu.addAction("Join...")
        join_action.setEnabled(len(curves) >= 2 and len({key for key, _ in curves}) == 1)
        join_action.triggered.connect(lambda: self._join_sub_curves(curves))
        menu.addSeparator()
        menu.addAction("Remove").triggered.connect(
            lambda: self._remove_sub_curves(curves)
        )
        menu.exec_(global_pos)

    # ------------------------------------------------------------------
    # Create Control from Maya edge selection
    # ------------------------------------------------------------------

    def _create_control_from_selection(self) -> None:
        """Convert the current Maya selection into a new library control shape.

        Accepts NURBS curve transforms (captured directly), or mesh edges /
        faces / vertices / whole objects (converted via edge-to-curve).
        Wraps all Maya calls in a single undo chunk.
        """
        selection_error = self._presenter.check_selection_for_create()
        if selection_error is not None:
            QtWidgets.QMessageBox.warning(
                self, "No Valid Selection", selection_error
            )
            return

        # Reported live: selecting far more mesh geometry than intended
        # (a dense mesh instead of an edge loop) saved a shape with 5430
        # curves to the library, almost certainly by accident -- nothing
        # warned beforehand, and the mistake only surfaced later as
        # Sub-shapes actions on that one shape running slow (see the
        # configurable limit at Settings > Sub-shapes). Checked before
        # the name prompt, so cancelling here costs nothing already
        # committed.
        size = self._presenter.estimate_create_size()
        if size > self._presenter.max_inline_subshapes:
            if not self._confirm(
                "Large Selection",
                f"This selection has {size} curves/edges and will create "
                f"a shape with that many sub-shapes.\n\n"
                "That's a lot more than a typical control -- did you mean "
                "to select this much? Continue anyway?",
                "Continue",
            ):
                return

        label, ok = QtWidgets.QInputDialog.getText(
            self, "Create Control", "Control name:", text="my_control"
        )
        if not ok or not label.strip():
            return

        result = self._presenter.create_control_from_selection(label)
        if not result.ok:
            QtWidgets.QMessageBox.critical(
                self, "Conversion Failed", result.error
            )
            return

        self._insert_shape_ui(result.key, result.label, select=True)
        # A control with 2+ curve shapes gets saved as a combined shape
        # (create_control_from_curves already captures every one of
        # them -- see Control.get_all_shapes_data), but _insert_shape_ui
        # only adds the row; nothing else marks it expandable. Without
        # this it silently looked like a plain single-curve shape until
        # the next full library reload (_load_shapes), which is the only
        # other place that computes curve_count and calls mark_combined.
        shape = self._presenter.get_shape(result.key)
        if shape and curve_count(shape.get("cv_data"), shape.get("degree", 1)) >= 2:
            combined = self.outliner.combined_keys() | {result.key}
            self.outliner.mark_combined(combined)
            self.image_view.mark_combined(combined)

    # ------------------------------------------------------------------
    # Replace Control in Maya viewport
    # ------------------------------------------------------------------

    def _replace_control_in_viewport(self) -> None:
        """Swap the curve shape of every selected Maya control with the
        currently selected library shape, preserving size and orientation.
        """
        key = self._current_key()
        if not key:
            QtWidgets.QMessageBox.warning(
                self, "Replace Control", "Select a shape in the library first."
            )
            return

        shape = self._presenter.get_shape(key)
        if not shape:
            return

        if self._presenter.replace_control_shape(
            shape,
            replace_name=self.replace_name_cb.isChecked(),
            replace_color=self.replace_color_cb.isChecked(),
        ) == 0:
            QtWidgets.QMessageBox.warning(
                self,
                "Replace Control",
                "Select one or more controls in the Maya viewport first.",
            )

    # ------------------------------------------------------------------
    # Orientation helpers
    # ------------------------------------------------------------------

    def _rotate_cvs(self, axis: str, degrees: float) -> None:
        """Rotate the CVs of every selected Maya control by *degrees* around *axis*.

        Left-click the X / Y / Z buttons for +90°, right-click for -90°.
        Each click is its own undo chunk, so Ctrl+Z undoes one step at a time.
        """
        if self._presenter.rotate_cvs(axis, degrees) == 0:
            log.debug("_rotate_cvs: nothing selected")

    def _mirror_user_tokens(self) -> tuple[str, str] | None:
        """The (left, right) side tokens typed in Settings, or None."""
        left = self.settings_dialog.mirror_left_token_edit.text().strip()
        right = self.settings_dialog.mirror_right_token_edit.text().strip()
        return (left, right) if left and right else None

    def _mirror_controls(self) -> None:
        """Mirror selected controls across the axis chosen in the combo.

        Opposite-side (L<->R) controls get the mirrored shape; controls with
        no counterpart are flipped in place. Reports skips (ambiguous name or
        topology mismatch) so they don't go unnoticed.
        """
        axis = self.mirror_axis_combo.currentText().lower()
        user_tokens = self._mirror_user_tokens()
        mirrored, flipped, skipped = self._presenter.mirror_controls(
            axis, user_tokens
        )
        if mirrored + flipped + skipped == 0:
            QtWidgets.QMessageBox.warning(
                self,
                "Mirror",
                "Select one or more controls in the Maya viewport first.",
            )
            return
        log.info("mirror: %d to opposite, %d flipped, %d skipped",
                 mirrored, flipped, skipped)
        if skipped:
            QtWidgets.QMessageBox.information(
                self,
                "Mirror",
                "Mirrored {} to opposite, flipped {} in place, skipped {}.\n"
                "Skipped controls had an ambiguous opposite-side name (more "
                "than one match), no curve shapes, or a deformed opposite "
                "(skin, cluster...) with a different curve structure, which "
                "a rebuild would disconnect.".format(
                    mirrored, flipped, skipped),
            )

    def _detect_mirror_tokens(self) -> None:
        """Guess the scene's L/R naming pair and fill in Settings' fields.

        Only fills in the text fields -- doesn't commit anything on its own,
        same as typing the tokens by hand. The user can still edit the guess
        before it's picked up by the next Mirror click.
        """
        tokens = self._presenter.detect_mirror_tokens()
        if tokens is None:
            QtWidgets.QMessageBox.information(
                self,
                "Mirror",
                "Could not detect a Left/Right naming pattern in this "
                "scene. Type the tokens in manually instead.",
            )
            return
        left, right = tokens
        self.settings_dialog.mirror_left_token_edit.setText(left)
        self.settings_dialog.mirror_right_token_edit.setText(right)
        self._save_settings()
        log.info("mirror: detected side tokens %r / %r", left, right)

    # ------------------------------------------------------------------
    # Viewport control colour
    # ------------------------------------------------------------------

    @staticmethod
    def _set_preset_color(btn: QtWidgets.QPushButton, rgb: tuple) -> None:
        """Paint a colour-preset button and remember its colour on it."""
        rgb = tuple(rgb)
        hex_ = "#%02x%02x%02x" % tuple(round(c * 255) for c in rgb)
        btn.setProperty("rgb", rgb)
        btn.setToolTip(
            f"Color preset {hex_}\n\n"
            "Left-click: colour the selected controls.\n"
            "Right-click: change this preset's colour."
        )
        btn.setStyleSheet(
            "QPushButton { background: %s; border: 1px solid #1e1e1e;"
            " border-radius: 10px; padding: 0; }"
            "QPushButton:hover { border: 2px solid #ffffff; }" % hex_
        )

    def _edit_color_preset(self, btn: QtWidgets.QPushButton) -> None:
        """Right-click on a preset: pick a new colour for it (kept in Settings)."""
        from control_me.views.widgets import _CompactColorDialog

        dlg = _CompactColorDialog(initial_rgb=tuple(btn.property("rgb")), parent=self)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        self._set_preset_color(btn, dlg.result_rgb())
        self._save_settings()

    def _set_viewport_color(self, rgb: tuple) -> None:
        """Apply the picked colour to every control selected in the viewport."""
        if self._presenter.set_viewport_color(rgb) == 0:
            QtWidgets.QMessageBox.warning(
                self,
                "Control Color",
                "Select one or more controls in the Maya viewport first.",
            )

    def _reset_viewport_color(self) -> None:
        """Clear the colour override on the selected viewport controls."""
        if self._presenter.reset_viewport_color() == 0:
            QtWidgets.QMessageBox.warning(
                self,
                "Control Color",
                "Select one or more controls in the Maya viewport first.",
            )

    def _color_by_side(self) -> None:
        """Colour the selected controls left red / right blue / centre yellow."""
        if self._presenter.set_viewport_color_by_side(
            self._mirror_user_tokens(),
            self.settings_dialog.side_colors(),
            self.settings_dialog.mirror_center_token_edit.text().strip() or None,
        ) == 0:
            QtWidgets.QMessageBox.warning(
                self,
                "Control Color",
                "Select one or more controls in the Maya viewport first.",
            )

    def _set_line_width(self, width: int) -> None:
        """Set (or, for 0, reset) the selected controls' curve line width."""
        if self._presenter.set_line_width(width) == 0:
            QtWidgets.QMessageBox.warning(
                self,
                "Line Width",
                "Select one or more controls in the Maya viewport first.",
            )

    # ------------------------------------------------------------------
    # Quick size / shape actions
    # ------------------------------------------------------------------

    def _scale_quick(self, factor: float) -> None:
        """One-click uniform scale of the selected controls by *factor*."""
        if self._presenter.scale_apply_manual(
            factor,
            axes="xyz",
            from_center=self.scale_center_cb.isChecked(),
        ) == 0:
            QtWidgets.QMessageBox.warning(
                self,
                "Size",
                "Select one or more controls in the Maya viewport first.",
            )

    def _match_size(self) -> None:
        """Scale the selected controls to the last-selected one's size."""
        if self._presenter.match_size_to_active() == 0:
            QtWidgets.QMessageBox.warning(
                self,
                "Match size",
                "Select two or more controls in the Maya viewport. The LAST "
                "one selected is the reference size.",
            )

    def _copy_shape(self) -> None:
        """Copy the last-selected control's shape onto the other selected ones."""
        copied, skipped = self._presenter.copy_shape_to_selected()
        if copied + skipped == 0:
            QtWidgets.QMessageBox.warning(
                self,
                "Copy shape",
                "Select two or more controls in the Maya viewport. The LAST "
                "one selected is the shape to copy.",
            )
        elif skipped:
            QtWidgets.QMessageBox.information(
                self,
                "Copy shape",
                "Copied onto {}, skipped {}.\n"
                "Skipped controls are deformed (skin, cluster...) and have a "
                "different curve structure: rebuilding them would disconnect "
                "the deformer. See the Script Editor for which ones.".format(
                    copied, skipped),
            )

    def _toggle_fine_adjust(self) -> None:
        self._set_fine_adjust_expanded(not self._fine_adjust_expanded)
        self._save_settings()

    # ------------------------------------------------------------------
    # Scale — CV-level scale of selected Maya controls
    # ------------------------------------------------------------------
    # A single slider/spinbox/reset drives the scale; the X/Y/Z checkboxes
    # decide which object-space axes each gesture touches (all on = uniform).

    def _checked_axes(self) -> str:
        """Return the ticked axes as a string, e.g. ``"xyz"`` or ``"xz"``."""
        return "".join(
            ax for ax in ("x", "y", "z") if self.scale_axis_cbs[ax].isChecked()
        )

    def _set_axis_gate(self, slider: QtWidgets.QSlider, has_axis: bool) -> None:
        """Enable/disable a Scale or Move slider based on its own axis
        gate AND the current Maya selection (see
        _on_scene_selection_changed).

        Shared by both rows (see _on_scale_axis_changed / _on_move_axis_changed)
        since the same rule applies either side: with no ticked axis, or
        nothing selected with a curve to act on, a drag has nothing to do.
        """
        slider.setEnabled(has_axis and self._scene_has_curves)

    def _shake_widget(self, widget: QtWidgets.QWidget) -> None:
        """Brief left-right wiggle -- the "no" for a click that can't do
        anything right now (a disabled Scale/Move slider; see eventFilter).

        Animates ``pos`` directly rather than anything layout-aware: the
        wiggle only lasts ~250ms and nothing else re-lays-out the toolbar
        in that window, so there's no fight with the QHBoxLayout it sits
        in to worry about in practice.
        """
        start = widget.pos()
        anim = QtCore.QPropertyAnimation(widget, b"pos", widget)
        anim.setDuration(260)
        offsets = (0, -6, 6, -4, 4, -2, 0)
        for i, dx in enumerate(offsets):
            anim.setKeyValueAt(i / (len(offsets) - 1), QtCore.QPoint(start.x() + dx, start.y()))
        anim.start(QtCore.QAbstractAnimation.DeleteWhenStopped)
        # Kept alive off the widget itself (not just this method's local
        # var) so it isn't garbage-collected mid-flight; DeleteWhenStopped
        # above is what actually cleans it up once done.
        widget._axis_gate_shake_anim = anim

    def _warn_axis_gate(self, slider: QtWidgets.QSlider, row_name: str) -> None:
        """Shake + tooltip feedback for clicking a slider gated off on every axis."""
        self._shake_widget(slider)
        QtWidgets.QToolTip.showText(
            QtGui.QCursor.pos(),
            f"Tick at least one axis (X/Y/Z) to {row_name.lower()}.",
            slider,
        )

    def eventFilter(self, obj, event) -> bool:
        if (
            event.type() == QtCore.QEvent.LayoutRequest
            and obj is self.toolbar_scroll.widget()
        ):
            self._sync_toolbar_min_width()
            return False
        if (
            event.type() == QtCore.QEvent.MouseButtonPress
            and not obj.isEnabled()
            and obj in (self.scale_slider, self.move_slider, self.rotate_slider)
        ):
            names = {self.scale_slider: "Scale", self.move_slider: "Move",
                     self.rotate_slider: "Rotate"}
            self._warn_axis_gate(obj, names[obj])
            return True
        return super().eventFilter(obj, event)

    def _on_scale_axis_changed(self, _checked: bool) -> None:
        """Grey out the Scale slider once every axis gate is off.

        Untick X/Y/Z and a drag has no axis left to touch -- previously a
        silent no-op (_checked_axes() just came back empty and every
        downstream consumer treated that as "scale nothing"). Disabling
        the slider makes that visible instead of leaving it looking live.
        """
        self._set_axis_gate(self.scale_slider, bool(self._checked_axes()))

    def _scale_slider_pressed(self) -> None:
        """Start a slider-drag gesture. Opens one undo chunk for the gesture."""
        anim = getattr(self, "_scale_snap_anim", None)
        if anim is not None and anim.state() == QtCore.QAbstractAnimation.Running:
            anim.stop()
        value = self.scale_slider.value()
        self._presenter.scale_drag_start(
            value,
            axes=self._checked_axes(),
            from_center=self.scale_center_cb.isChecked(),
        )
        # Mirror the slider value into the spinbox during drag (read-only feel).
        self._sync_spin_to_slider(value)

    def _scale_slider_changed(self, value: int) -> None:
        """Apply the incremental factor between the previous and current slider value."""
        self._presenter.scale_drag_apply(value)
        self._sync_spin_to_slider(value)

    def _scale_slider_released(self) -> None:
        """End the drag, leaving the handle where the user dropped it.

        The one exception is an end stop: the scale already applied is kept,
        the travel starts over from the detent, and the next drag multiplies
        on top of it — which is what lets the bar scale without a ceiling.
        """
        self._presenter.scale_drag_end()
        if abs(self.scale_slider.value()) >= SLIDER_SPAN:
            self._recentre_scale_slider()

    def _sync_spin_to_slider(self, value: int) -> None:
        """Mirror the slider's live scale factor into the spinbox.

        ``value`` is the jog bar's own -SLIDER_SPAN..SLIDER_SPAN position,
        converted through the same exponential map the drag itself uses
        (see slider_scale_factor) so the spinbox always reads the actual
        multiplier that's about to apply, not the raw tick. Position 0
        maps to 1.0 (identity) — the same "reset to neutral" the manual
        apply and scale-reset paths already rely on this method for.
        """
        factor = slider_scale_factor(value, self._presenter.scale_multiplier)
        self.scale_spin.blockSignals(True)
        self.scale_spin.setValue(factor)
        self.scale_spin.blockSignals(False)

    def _recentre_scale_slider(self) -> None:
        """Animate the handle back to the detent WITHOUT scaling anything.

        Signals are blocked for the animation: the handle travelling home
        must not read as another scale gesture, or returning would undo the
        very change the user just made.
        """
        current = self.scale_slider.value()
        if current == 0:
            self._sync_spin_to_slider(0)
            return
        anim = getattr(self, "_scale_snap_anim", None)
        if anim is not None:
            anim.stop()
        self.scale_slider.blockSignals(True)
        anim = QtCore.QPropertyAnimation(self.scale_slider, b"value", self)
        anim.setDuration(180)
        anim.setStartValue(current)
        anim.setEndValue(0)
        anim.setEasingCurve(QtCore.QEasingCurve.OutCubic)
        anim.finished.connect(self._on_recentre_finished)
        anim.start()
        self._scale_snap_anim = anim
        self._sync_spin_to_slider(0)

    def _on_recentre_finished(self) -> None:
        self.scale_slider.blockSignals(False)

    def _on_scale_multiplier_changed(self, _value=None) -> None:
        """Push the Scale multiplier into the presenter, and remember it.

        Amplifies the slider (through slider_scale_factor) as well as the
        typed field, so "multiplier 20" means the same drag scales far
        more -- the whole point of the setting.
        """
        self._presenter.scale_multiplier = (
            self.settings_dialog.scale_multiplier_spin.value()
        )
        self._save_settings()

    def _on_move_multiplier_changed(self, _value=None) -> None:
        """Push the Move multiplier into the presenter, and remember it.

        Distance is one quantity shown two ways -- the number typed into
        move_spin and how far a full slider drag travels are the same
        scene units -- so multiplying it means multiplying both. That is
        exactly what move_units_per_span is (see slider_move_distance), so
        unlike the Scale multiplier -- which needs its own presenter field
        because an exponential map has no single distance to scale -- this
        one has nowhere else to go.
        """
        self._presenter.move_units_per_span = (
            self.settings_dialog.move_multiplier_spin.value()
        )
        self._save_settings()

    def _on_rotate_multiplier_changed(self, _value=None) -> None:
        """Push the Rotate multiplier into the presenter, and remember it.

        Like Move's, it scales the slider's own travel -- how many degrees
        a full drag covers -- and nothing else: an angle typed into the
        spinbox is an exact request and is applied as typed.
        """
        self._presenter.rotate_degrees_per_span = (
            SLIDER_DEGREES_PER_SPAN * self.settings_dialog.rotate_multiplier_spin.value()
        )
        self._save_settings()

    def _on_max_inline_subshapes_changed(self, _value=None) -> None:
        """Push the Sub-shapes inline-expand limit into the presenter,
        and remember it -- see ControlPresenter.max_inline_subshapes."""
        self._presenter.max_inline_subshapes = (
            self.settings_dialog.max_inline_subshapes_spin.value()
        )
        self._save_settings()

    def _on_scene_undo_redo(self) -> None:
        """Maya undid or redid something: forget the Reset buttons' originals."""
        self._presenter.invalidate_cv_snapshots()
        self._recentre_scale_slider()
        self._recentre_move_slider()
        self._recentre_rotate_slider()

    def _update_outliner_visibility(self) -> None:
        """Hide the whole left column when both of its parts (the list with
        its search, and the preview) are switched off, so the thumbnail grid
        takes the full width instead of leaving an empty band (seen live)."""
        dlg = self.settings_dialog
        self.outliner.setVisible(
            dlg.show_search_cb.isChecked() or dlg.show_preview_cb.isChecked()
        )

    def _sync_toolbar_min_width(self) -> None:
        """Make the toolbar row as wide as its buttons need, so they are never
        clipped or squeezed: narrower than that, the panel's own scroll area
        scrolls. Re-run on every LayoutRequest the toolbar body gets (see
        eventFilter): a group opening or folding, or the style applied when
        the panel is first shown, which widened the buttons by ~100 px while
        the row kept its pre-show width."""
        body = self.toolbar_scroll.widget()
        for group in self.tool_groups.values():
            group.layout().activate()
        body.layout().activate()
        width = body.minimumSizeHint().width()
        if width != self.toolbar_scroll.minimumWidth():
            self.toolbar_scroll.setMinimumWidth(width)

    def _install_scene_watches(self) -> None:
        """Install the scriptJobs that keep the panel in step with Maya:
        the selection (what is greyed out, the bars' readings) and undo/redo
        (Ctrl+Z can change the CVs behind the panel's back, so the Reset
        buttons' remembered originals are dropped)."""
        self._selection_job = install_selection_watch(
            self._on_scene_selection_changed, parent_ui=self._watch_parent)
        self._undo_jobs = install_undo_watch(
            self._on_scene_undo_redo, parent_ui=self._watch_parent)
        self._watch_ids[:] = [j for j in [self._selection_job, *self._undo_jobs]
                              if j is not None]

    def _ensure_scene_watches(self) -> None:
        """Reinstall the scriptJobs if the host deleted them under us.

        Seen live in Aztek: all three vanished while the panel stayed open,
        and nothing in ControlMe's log killed them. With no selection watch
        the panel never heard of a new selection, so Rot 90 and the Fine
        adjust bars stayed greyed out with a control selected. Checked each
        time the mouse comes into the panel -- just before it is used --
        and logged, so the cause can still be found.
        """
        if self._selection_job is None or watches_alive(self._watch_ids):
            return  # never installed / closed, or all there
        log.warning("scene watch scriptJobs %s are gone; reinstalling", self._watch_ids)
        for job_id in self._watch_ids:
            remove_selection_watch(job_id)  # any that did survive
        self._install_scene_watches()
        self._on_scene_selection_changed()

    def enterEvent(self, event) -> None:
        self._ensure_scene_watches()
        super().enterEvent(event)

    def _on_scene_selection_changed(self) -> None:
        """Maya's selection changed — both bars' readings are about the old one.

        Move recentres alongside Scale: its handle means "this far from
        where the CVs were when you selected them", which is a statement
        about the previous selection and meaningless against the new one.

        Also greys out Rotate/Scale/Move/Center-on-pivot when the new
        selection has no curve shape to act on -- every one of those
        ops used to just do nothing at all with an empty/invalid
        selection, logged at most, never shown. Reported live: "que
        cosas tiene que estar apagadas... que no sirven si tenes cierta
        cosa seleccionada".
        """
        self._recentre_scale_slider()
        self._recentre_move_slider()
        self._recentre_rotate_slider()
        self._scene_has_curves = self._presenter.scene_selection_has_curves()
        for btn in (self.rot_x_btn, self.rot_y_btn, self.rot_z_btn,
                    self.rot_x_neg_btn, self.rot_y_neg_btn, self.rot_z_neg_btn):
            btn.setEnabled(self._scene_has_curves)
        # Replace Control (context menus) needs a control selected in Maya
        # to act on; greyed out otherwise instead of failing with a dialog.
        # Double-click still reports it, since that has no greyed state.
        for view in (self.outliner, self.image_view):
            view.replace_action.setEnabled(self._scene_has_curves)
        self.scale_spin.setEnabled(self._scene_has_curves)
        self.scale_reset_btn.setEnabled(self._scene_has_curves)
        self.move_spin.setEnabled(self._scene_has_curves)
        self.move_reset_btn.setEnabled(self._scene_has_curves)
        self.center_on_pivot_btn.setEnabled(self._scene_has_curves)
        self.center_pivot_on_shape_btn.setEnabled(self._scene_has_curves)
        self.rotate_spin.setEnabled(self._scene_has_curves)
        self.rotate_reset_btn.setEnabled(self._scene_has_curves)
        # The sliders have their OWN gate too (an axis has to be ticked --
        # see _set_axis_gate) -- re-apply it now that _scene_has_curves
        # may have changed, so the two conditions combine correctly
        # instead of this method's own change overwriting that one's.
        self._set_axis_gate(self.scale_slider, bool(self._checked_axes()))
        self._set_axis_gate(self.move_slider, bool(self._checked_move_axes()))
        self._set_axis_gate(self.rotate_slider, bool(self._checked_rotate_axes()))

    def _scale_apply_manual(self) -> None:
        """Apply the typed factor times the Settings multiplier, then reset.

        The multiplier is what keeps big changes from needing big numbers
        typed every time: at 10x, typing 2 applies 20x. Ignored (rather
        than clamped) when the product lands outside SCALE_LIMITS -- a
        typo silently clamped to the ceiling would apply a scale nobody
        asked for and nobody saw coming.
        """
        value = self.scale_spin.value() * self.settings_dialog.scale_multiplier_spin.value()
        if not (SCALE_LIMITS[0] <= value <= SCALE_LIMITS[1]):
            self._sync_spin_to_slider(0)
            return
        self._presenter.scale_apply_manual(
            value,
            axes=self._checked_axes(),
            from_center=self.scale_center_cb.isChecked(),
        )
        self._sync_spin_to_slider(0)

    def _scale_reset(self) -> None:
        """Restore selected controls to original size on the ticked axes only."""
        self._presenter.scale_reset(axes=self._checked_axes())
        self._recentre_scale_slider()

    # ------------------------------------------------------------------
    # Move — offset CVs along one object-space axis
    # ------------------------------------------------------------------

    def _checked_move_axes(self) -> str:
        """The ticked axes as a string, e.g. ``"x"`` or ``"xz"``.

        Empty when nothing is ticked, which every consumer downstream
        already treats as "move nothing" — the same shape _checked_axes
        has for scale.
        """
        return "".join(
            ax for ax in ("x", "y", "z") if self.move_axis_btns[ax].isChecked()
        )

    def _move_slider_pressed(self) -> None:
        """Start a move gesture. Opens one undo chunk for the whole drag."""
        anim = getattr(self, "_move_snap_anim", None)
        if anim is not None and anim.state() == QtCore.QAbstractAnimation.Running:
            anim.stop()
        value = self.move_slider.value()
        self._presenter.move_drag_start(value, axes=self._checked_move_axes())
        self._sync_move_spin_to_slider(value)

    def _move_slider_changed(self, value: int) -> None:
        """Offset by the distance between the previous slider value and this."""
        self._presenter.move_drag_apply(value)
        self._sync_move_spin_to_slider(value)

    def _move_slider_released(self) -> None:
        """End the drag, re-centring at an end stop so travel starts over."""
        self._presenter.move_drag_end()
        if abs(self.move_slider.value()) >= SLIDER_SPAN:
            self._recentre_move_slider()

    def _sync_move_spin_to_slider(self, value: int) -> None:
        """Mirror the slider's distance into the spinbox without re-applying."""
        distance = slider_move_distance(value, self._presenter.move_units_per_span)
        self.move_spin.blockSignals(True)
        self.move_spin.setValue(distance)
        self.move_spin.blockSignals(False)

    def _recentre_move_slider(self) -> None:
        """Animate the handle home WITHOUT moving anything.

        Signals are blocked for the animation for the same reason the scale
        one blocks them: the handle travelling back must not read as another
        gesture, or returning would undo the offset just applied.
        """
        current = self.move_slider.value()
        if current == 0:
            self._sync_move_spin_to_slider(0)
            return
        anim = getattr(self, "_move_snap_anim", None)
        if anim is not None:
            anim.stop()
        self.move_slider.blockSignals(True)
        anim = QtCore.QPropertyAnimation(self.move_slider, b"value", self)
        anim.setDuration(180)
        anim.setStartValue(current)
        anim.setEndValue(0)
        anim.setEasingCurve(QtCore.QEasingCurve.OutCubic)
        anim.finished.connect(self._on_move_recentre_finished)
        anim.start()
        self._move_snap_anim = anim

    def _on_move_recentre_finished(self) -> None:
        self.move_slider.blockSignals(False)
        self._sync_move_spin_to_slider(0)

    def _on_move_axis_changed(self, _checked: bool) -> None:
        """Re-centre when the picked axes change, and remember the choice.

        The handle's position means "this far along the axes that were
        ticked at the time", so carrying it over to a different set would
        show an offset that was never applied there. Unticking counts:
        these are independent toggles now, so a release is as much a
        change of meaning as a press.
        """
        self._set_axis_gate(self.move_slider, bool(self._checked_move_axes()))
        self._recentre_move_slider()
        self._save_settings()

    def _move_apply_manual(self) -> None:
        """Apply the typed distance times the Settings multiplier, then reset.

        Ignored (not clamped) outside MOVE_LIMITS, for the same reason
        _scale_apply_manual is. The rule is the same for both panels and
        deliberately has no hidden state: whatever number is in the field
        gets multiplied. A drag reaches the presenter through
        move_units_per_span instead (see _on_move_multiplier_changed), so
        each path picks the multiplier up exactly once.
        """
        value = self.move_spin.value() * self.settings_dialog.move_multiplier_spin.value()
        if not (MOVE_LIMITS[0] <= value <= MOVE_LIMITS[1]):
            self._sync_move_spin_to_slider(0)
            return
        self._presenter.move_apply_manual(value, axes=self._checked_move_axes())
        self._sync_move_spin_to_slider(0)

    def _move_reset(self) -> None:
        """Restore the picked axis to its captured CV positions."""
        self._presenter.move_reset(axes=self._checked_move_axes())
        self._recentre_move_slider()

    def _center_on_pivot(self) -> None:
        """Put each selected control's shape back on its own pivot.

        Re-centres the Move bar afterwards for the same reason a selection
        change does: the handle reads "this far from where the CVs were",
        and the CVs just moved somewhere that reading no longer describes.
        """
        moved = self._presenter.center_cvs_on_pivot()
        log.info("Center on pivot: %d control(s) moved", moved)
        self._recentre_move_slider()

    def _center_pivot_on_shape(self) -> None:
        """Bring each selected control's pivot onto its own shape's centre.

        No slider to re-centre: the CVs did not move, so the Move bar's
        reading ("this far from where the CVs were") still holds.
        """
        moved = self._presenter.center_pivot_on_shape()
        log.info("Pivot to shape: %d control(s) changed", moved)

    # ------------------------------------------------------------------
    # Rotate — turn CVs around one object-space axis
    # ------------------------------------------------------------------

    def _checked_rotate_axes(self) -> str:
        """The ticked axes as a string, e.g. ``"y"`` or ``"yz"`` (empty when
        none is ticked, which every consumer treats as "rotate nothing")."""
        return "".join(
            ax for ax in ("x", "y", "z") if self.rotate_axis_btns[ax].isChecked()
        )

    def _rotate_slider_pressed(self) -> None:
        """Start a rotate gesture. Opens one undo chunk for the whole drag."""
        anim = getattr(self, "_rotate_snap_anim", None)
        if anim is not None and anim.state() == QtCore.QAbstractAnimation.Running:
            anim.stop()
        value = self.rotate_slider.value()
        self._presenter.rotate_drag_start(
            value,
            axes=self._checked_rotate_axes(),
            from_center=self.rotate_center_cb.isChecked(),
        )
        self._sync_rotate_spin_to_slider(value)

    def _rotate_slider_changed(self, value: int) -> None:
        """Turn by the angle between the previous slider value and this."""
        self._presenter.rotate_drag_apply(value)
        self._sync_rotate_spin_to_slider(value)

    def _rotate_slider_released(self) -> None:
        """End the drag, re-centring at an end stop so travel starts over."""
        self._presenter.rotate_drag_end()
        if abs(self.rotate_slider.value()) >= SLIDER_SPAN:
            self._recentre_rotate_slider()

    def _sync_rotate_spin_to_slider(self, value: int) -> None:
        """Mirror the slider's angle into the spinbox without re-applying."""
        self.rotate_spin.blockSignals(True)
        self.rotate_spin.setValue(
            slider_rotate_degrees(value, self._presenter.rotate_degrees_per_span)
        )
        self.rotate_spin.blockSignals(False)

    def _recentre_rotate_slider(self) -> None:
        """Animate the handle home WITHOUT turning anything -- signals are
        blocked for the same reason _recentre_move_slider blocks them."""
        current = self.rotate_slider.value()
        if current == 0:
            self._sync_rotate_spin_to_slider(0)
            return
        anim = getattr(self, "_rotate_snap_anim", None)
        if anim is not None:
            anim.stop()
        self.rotate_slider.blockSignals(True)
        anim = QtCore.QPropertyAnimation(self.rotate_slider, b"value", self)
        anim.setDuration(180)
        anim.setStartValue(current)
        anim.setEndValue(0)
        anim.setEasingCurve(QtCore.QEasingCurve.OutCubic)
        anim.finished.connect(self._on_rotate_recentre_finished)
        anim.start()
        self._rotate_snap_anim = anim

    def _on_rotate_recentre_finished(self) -> None:
        self.rotate_slider.blockSignals(False)
        self._sync_rotate_spin_to_slider(0)

    def _on_rotate_axis_changed(self, _checked: bool) -> None:
        """Re-centre when the ticked axes change, grey the slider out when
        none is left (same rule as Scale and Move), and remember the choice."""
        self._set_axis_gate(self.rotate_slider, bool(self._checked_rotate_axes()))
        self._recentre_rotate_slider()
        self._save_settings()

    def _rotate_apply_manual(self) -> None:
        """Turn by the typed angle, then reset the field.

        The Rotate multiplier (Settings) is not applied here, unlike Scale's
        and Move's: it only sets how far the slider turns, and an angle
        typed in degrees is exact. Ignored (not clamped) outside
        ROTATE_LIMITS, for the same reason _scale_apply_manual is.
        """
        value = self.rotate_spin.value()
        if not (ROTATE_LIMITS[0] <= value <= ROTATE_LIMITS[1]):
            self._sync_rotate_spin_to_slider(0)
            return
        self._presenter.rotate_apply_manual(
            value,
            axes=self._checked_rotate_axes(),
            from_center=self.rotate_center_cb.isChecked(),
        )
        self._sync_rotate_spin_to_slider(0)

    def _rotate_reset(self) -> None:
        """Restore the selection's captured CV positions."""
        self._presenter.rotate_reset()
        self._recentre_rotate_slider()

    # ------------------------------------------------------------------
    # Viewport drag-and-drop
    # ------------------------------------------------------------------

    def _setup_viewport_drop(self) -> None:
        """Install a drop event filter on every Maya model panel viewport.

        No-op when running outside Maya.
        """
        self._drop_filter = install_viewport_drop(
            self, self._create_control_from_drop
        )

    def _create_control_from_drop(self, payload: str) -> None:
        """Create one control per dragged shape key at world origin (0, 0, 0)
        — unless exactly one shape was dropped while a control is already
        selected in the viewport, in which case it replaces that control's
        shape instead, same as Replace Shape in the context menu.

        ``payload`` is a newline-separated list of shape keys — one key
        when a single item was dragged, multiple when several were selected.
        """
        keys = [k for k in payload.split("\n") if k]
        if not keys:
            return
        shapes = self._presenter.get_shapes(keys)
        shapes = [s for s in shapes if s]
        if not shapes:
            return

        # A single dragged shape onto an already-selected control reads as
        # "swap this control's shape", not "drop a second control on top of
        # it" -- replace_control_shape itself is a no-op (returns 0) when
        # nothing is selected, so it's safe to try first and fall back to
        # the normal create-at-origin path.
        if len(shapes) == 1:
            replaced = self._presenter.replace_control_shape(
                shapes[0],
                replace_name=self.replace_name_cb.isChecked(),
                replace_color=self.replace_color_cb.isChecked(),
            )
            if replaced:
                return

        self._presenter.create_controls_from_drop(shapes)

    # ------------------------------------------------------------------
    # Menu actions
    # ------------------------------------------------------------------

    def _export_db(self) -> None:
        dest, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export Database", "controlme.db", "SQLite Database (*.db)"
        )
        if not dest:
            return
        try:
            self._presenter.export_database(dest)
            log.info("DB exported to: %s", dest)
            QtWidgets.QMessageBox.information(
                self, "Export Database", f"Database exported to:\n{dest}"
            )
        except Exception as exc:
            log.exception("DB export failed")
            QtWidgets.QMessageBox.critical(self, "Export Failed", str(exc))

    def _ask_import_mode(self) -> str | None:
        """Ask how to import a library file: ``"merge"`` (add the shapes this
        library lacks), ``"replace"`` (the whole library), or None (cancel).

        Merge is the default button: it is the one that cannot lose a shape.
        """
        choice = self._choose(
            "Import Database",
            "How should the imported library be added?",
            [("Merge", QtWidgets.QMessageBox.AcceptRole),
             ("Replace library", QtWidgets.QMessageBox.DestructiveRole)],
            default="Merge",
            info="Merge adds the shapes your library doesn't have yet (by name) "
                 "and leaves every existing shape as it is. Built-ins you "
                 "deleted stay deleted.\n"
                 "Replace swaps your whole library for the imported one.\n\n"
                 "Edit > Undo (Ctrl+Z in the library) takes either back.",
        )
        return {"Merge": "merge", "Replace library": "replace"}.get(choice or "")

    def _import_db(self) -> None:
        src, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Import Database", "", "SQLite Database (*.db)"
        )
        if not src:
            return
        mode = self._ask_import_mode()
        if mode is None:
            return
        # Replace throws the whole library away: one more warning, with
        # Cancel as the default, before it goes.
        if mode == "replace" and not self._confirm(
            "Import Database",
            "This will replace your current library with the imported database.",
            "Replace library",
            info="Edit > Undo (Ctrl+Z in the library) takes the import back.",
            destructive=True,
        ):
            return
        try:
            # Both emit library_replaced -> _load_shapes.
            if mode == "merge":
                result = self._presenter.merge_database(src)
                log.info("DB merged from %s: added %s, skipped %s",
                         src, result.added, result.skipped)
                message = (
                    "Added {} shape(s). Skipped {}: already in your library, "
                    "or built-ins you deleted.".format(
                        len(result.added), len(result.skipped)))
            else:
                self._presenter.import_database(src)
                log.info("DB imported from: %s", src)
                message = "Database imported successfully."
            QtWidgets.QMessageBox.information(self, "Import Database", message)
        except Exception as exc:
            log.exception("DB import failed")
            QtWidgets.QMessageBox.critical(self, "Import Failed", str(exc))

    def _save_scene_controls(self) -> None:
        dest, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save Scene Controls", "scene_controls.json", "JSON (*.json)"
        )
        if not dest:
            return
        try:
            result = self._presenter.save_scene_snapshot(dest)
            log.info(
                "Scene controls snapshot saved (replaced=%d, added=%d) → %s",
                len(result.replaced), len(result.added), dest,
            )
            if not result.saved:
                msg = f"No curve controls in scene — file left untouched:\n{dest}"
            else:
                msg = (
                    f"Replaced {len(result.replaced)}, added {len(result.added)} "
                    f"controls in:\n{dest}"
                )
            QtWidgets.QMessageBox.information(self, "Save Scene Controls", msg)
        except Exception as exc:
            log.exception("Save scene controls failed")
            QtWidgets.QMessageBox.critical(self, "Save Failed", str(exc))

    def _save_selected_controls(self) -> None:
        dest, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save Selected Controls", "selected_controls.json", "JSON (*.json)"
        )
        if not dest:
            return
        try:
            result = self._presenter.save_selection_snapshot(dest)
            log.info(
                "Selected controls snapshot saved (replaced=%d, added=%d) → %s",
                len(result.replaced), len(result.added), dest,
            )
            if not result.saved:
                msg = f"No curve controls in selection — file left untouched:\n{dest}"
            else:
                msg = (
                    f"Replaced {len(result.replaced)}, added {len(result.added)} "
                    f"controls in:\n{dest}"
                )
            QtWidgets.QMessageBox.information(self, "Save Selected Controls", msg)
        except Exception as exc:
            log.exception("Save selected controls failed")
            QtWidgets.QMessageBox.critical(self, "Save Failed", str(exc))

    def _load_scene_controls(self) -> None:
        src, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Load Scene Controls", "", "JSON (*.json)"
        )
        if not src:
            return
        try:
            result = self._presenter.load_scene_snapshot(src)
        except Exception as exc:
            log.exception("Load scene controls failed")
            QtWidgets.QMessageBox.critical(self, "Load Failed", str(exc))
            return

        lines = [f"Replaced: {len(result.replaced)}"]
        if result.missing:
            lines.append(f"Missing in scene ({len(result.missing)}):")
            lines.append("  " + ", ".join(result.missing[:20])
                         + ("…" if len(result.missing) > 20 else ""))
        if result.ambiguous:
            lines.append(f"Ambiguous names ({len(result.ambiguous)}):")
            lines.append("  " + ", ".join(result.ambiguous[:20])
                         + ("…" if len(result.ambiguous) > 20 else ""))
        QtWidgets.QMessageBox.information(
            self, "Load Scene Controls", "\n".join(lines)
        )

    def _open_settings_dialog(self) -> None:
        """Show the (already-built, non-modal) Settings window."""
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()

    # ------------------------------------------------------------------
    # Library undo / redo
    # ------------------------------------------------------------------

    def _refresh_library_undo_actions(self) -> None:
        """Name the step each menu entry would take back or re-apply."""
        undo = self._presenter.library_undo_label()
        redo = self._presenter.library_redo_label()
        self.menu_bar.undo_library_action.setText(
            f"Undo Library: {undo}" if undo else "Undo Library")
        self.menu_bar.undo_library_action.setEnabled(undo is not None)
        self.menu_bar.redo_library_action.setText(
            f"Redo Library: {redo}" if redo else "Redo Library")
        self.menu_bar.redo_library_action.setEnabled(redo is not None)

    def _undo_library(self) -> None:
        self._step_library(self._presenter.undo_library, "Undo")

    def _redo_library(self) -> None:
        self._step_library(self._presenter.redo_library, "Redo")

    def _step_library(self, step, verb: str) -> None:
        try:
            label = step()  # reloads via library_replaced
        except LibraryChangedElsewhere as exc:
            log.warning("Library %s refused: changed outside the panel (%s)",
                        verb.lower(), exc)
            QtWidgets.QMessageBox.warning(
                self, f"{verb} Library",
                "The library was changed outside this window (a script or "
                "another Maya), so this step cannot be taken back without "
                "losing that change.\n\nThe library undo history has been "
                "cleared; your library is unchanged.")
            return
        if label:
            log.info("Library %s: %s", verb.lower(), label)

    def _open_log(self) -> None:
        import subprocess
        import sys

        from control_me.paths import get_log_path

        path = get_log_path()
        # Create the file if it doesn't exist yet so the OS can open it.
        if not os.path.exists(path):
            open(path, "a").close()
        try:
            if sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:
            log.exception("Could not open log file")
            QtWidgets.QMessageBox.critical(self, "Open Log", str(exc))

    def _show_about(self) -> None:
        from control_me.paths import get_db_path, get_log_path

        QtWidgets.QMessageBox.about(
            self,
            f"About {WINDOW_TITLE}",
            f"<b>{WINDOW_TITLE}</b><br>"
            f"Version: {VERSION}<br>"
            f"Author: {AUTHOR}<br><br>"
            f"<b>Database:</b><br>{get_db_path()}<br><br>"
            f"<b>Log file:</b><br>{get_log_path()}",
        )

    # ------------------------------------------------------------------
    # Settings persistence
    # ------------------------------------------------------------------

    # Settings that are one widget's value, stored under one key: each is
    # (key, widget, kind, default), kind being "bool", "text", "float" or
    # "int". Restore and save both walk this list, so a setting added here
    # cannot be saved and never read back, or the other way round. A
    # default of None leaves the widget as built when nothing is saved.
    def _simple_settings(self) -> list[tuple[str, Any, str, object]]:
        dlg = self.settings_dialog
        return [
            ("replace_name", self.replace_name_cb, "bool", None),
            ("replace_color", self.replace_color_cb, "bool", None),
            ("scale_from_center", self.scale_center_cb, "bool", None),
            ("rotate_from_center", self.rotate_center_cb, "bool", None),
            ("mirror_left_token", dlg.mirror_left_token_edit, "text", None),
            ("mirror_right_token", dlg.mirror_right_token_edit, "text", None),
            ("mirror_center_token", dlg.mirror_center_token_edit, "text", None),
            ("scale_multiplier", dlg.scale_multiplier_spin, "float", 1.0),
            ("move_multiplier", dlg.move_multiplier_spin, "float", 3.0),
            ("rotate_multiplier", dlg.rotate_multiplier_spin, "float", 1.0),
            ("max_inline_subshapes", dlg.max_inline_subshapes_spin, "int",
             MAX_INLINE_SUBSHAPES),
        ]

    _PARSERS = {
        "bool": lambda raw: str(raw).lower() == "true",
        "text": str,
        "float": lambda raw: _finite(float(raw)),
        "int": int,
    }

    def _setting(self, key: str, parse, default=None):
        """Read one saved setting through ``parse``; ``default`` when it is
        missing or unreadable. A preference left broken by a crash, a hand
        edit or another version used to raise out of ``__init__``, and the
        panel would not open at all."""
        raw = self._settings.value(key)
        if raw is None:
            return default
        try:
            return parse(raw)
        except (TypeError, ValueError, OverflowError):
            log.warning("Ignoring unreadable setting %s=%r; using %r", key, raw, default)
            return default

    def _restore_layout_state(self, key: str, restore) -> None:
        """``restoreGeometry``/``restoreState`` take a QByteArray and raise
        TypeError on anything else; a bad value just keeps the default."""
        raw = self._settings.value(key)
        if raw is None:
            return
        try:
            restore(raw)
        except TypeError:
            log.warning("Ignoring unreadable setting %s=%r", key, raw)

    def _restore_settings(self) -> None:
        self._restore_layout_state("geometry", self.restoreGeometry)
        self._restore_layout_state("splitter", self.splitter.restoreState)
        # Block signals while restoring so that valueChanged / currentTextChanged
        # do NOT fire _save_settings before the window has been shown.
        # Calling saveGeometry() from inside __init__ (before show()) returns
        # invalid data and would overwrite the correct saved geometry.
        thumb_size = self._setting("thumb_size", int)
        if thumb_size is not None:
            self.image_view.size_slider.blockSignals(True)
            self.image_view.size_slider.setValue(thumb_size)
            self.image_view.size_slider.blockSignals(False)
            self.image_view.set_thumbnail_size(thumb_size)

        for key, widget, kind, default in self._simple_settings():
            value = self._setting(key, self._PARSERS[kind], default)
            if value is None:
                continue
            widget.blockSignals(True)
            if kind == "bool":
                widget.setChecked(value)
            elif kind == "text":
                widget.setText(value)
            else:
                widget.setValue(value)
            widget.blockSignals(False)

        mirror_axis = self._settings.value("mirror_axis")
        if mirror_axis in ("X", "Y", "Z"):
            self.mirror_axis_combo.setCurrentText(mirror_axis)
        raw_presets = self._settings.value("color_presets")
        if raw_presets:
            for btn, chunk in zip(self.color_preset_btns, str(raw_presets).split(";")):
                try:
                    rgb = tuple(float(v) for v in chunk.split(","))
                except ValueError:
                    continue
                if len(rgb) == 3:
                    self._set_preset_color(btn, rgb)
        side_colors = {}
        for side in ("l", "r", "c"):
            raw = self._settings.value(f"side_color_{side}")
            try:
                rgb = tuple(float(v) for v in str(raw).split(","))
            except (TypeError, ValueError):
                continue
            if len(rgb) == 3:
                side_colors[side] = rgb
        self.settings_dialog.set_side_colors(side_colors)

        # Panel visibility -- blocked while restoring like everything else
        # here, then applied by hand, since the toggled signal that would
        # normally do it is blocked along with everything else.
        dlg = self.settings_dialog
        as_bool = self._PARSERS["bool"]
        show_search = self._setting("show_search", as_bool, True)
        dlg.show_search_cb.blockSignals(True)
        dlg.show_search_cb.setChecked(show_search)
        dlg.show_search_cb.blockSignals(False)
        self.menu_bar.show_search_action.blockSignals(True)
        self.menu_bar.show_search_action.setChecked(show_search)
        self.menu_bar.show_search_action.blockSignals(False)
        self.outliner.search_frame.setVisible(show_search)

        show_preview = self._setting("show_preview", as_bool, True)
        dlg.show_preview_cb.blockSignals(True)
        dlg.show_preview_cb.setChecked(show_preview)
        dlg.show_preview_cb.blockSignals(False)
        self.menu_bar.show_preview_action.blockSignals(True)
        self.menu_bar.show_preview_action.setChecked(show_preview)
        self.menu_bar.show_preview_action.blockSignals(False)
        self.outliner.preview.setVisible(show_preview)
        self._update_outliner_visibility()

        show_control_settings = self._setting("show_control_settings", as_bool, True)
        dlg.show_control_settings_cb.blockSignals(True)
        dlg.show_control_settings_cb.setChecked(show_control_settings)
        dlg.show_control_settings_cb.blockSignals(False)
        self.menu_bar.show_control_settings_action.blockSignals(True)
        self.menu_bar.show_control_settings_action.setChecked(show_control_settings)
        self.menu_bar.show_control_settings_action.blockSignals(False)
        self.settings_group.setVisible(show_control_settings)

        # "move_axes" holds a combination now ("x", "xz"); a value saved by
        # a build before multi-axis was a single letter, which parses the
        # same way, so an old preference restores as itself.
        move_axes = self._settings.value("move_axes")
        if move_axes is None:
            move_axes = self._settings.value("move_axis")
        if move_axes is not None and set(str(move_axes)) <= {"x", "y", "z"}:
            for ax, btn in self.move_axis_btns.items():
                btn.setChecked(ax in str(move_axes))

        # A combination now ("y", "zy"); a value saved while Rotate was one
        # axis at a time is a single letter, which parses the same way.
        rotate_axes = self._settings.value("rotate_axis")
        if rotate_axes is not None and set(str(rotate_axes)) <= {"x", "y", "z"}:
            for ax, btn in self.rotate_axis_btns.items():
                btn.setChecked(ax in str(rotate_axes))

        fine_adjust = self._setting("fine_adjust_expanded", as_bool)
        if fine_adjust is not None:
            self._set_fine_adjust_expanded(fine_adjust)

        for key, group in self.tool_groups.items():
            expanded = self._setting(f"group_{key}_expanded", as_bool)
            if expanded is not None:
                group.blockSignals(True)
                group.set_expanded(expanded)
                group.blockSignals(False)

        # Signals were blocked above, so push the multipliers by hand — the
        # Move multiplier IS the slider's travel distance (see
        # _on_move_multiplier_changed), and the presenter would otherwise
        # keep its own defaults and ignore what was just restored.
        self._presenter.scale_multiplier = dlg.scale_multiplier_spin.value()
        self._presenter.move_units_per_span = dlg.move_multiplier_spin.value()
        self._presenter.rotate_degrees_per_span = (
            SLIDER_DEGREES_PER_SPAN * dlg.rotate_multiplier_spin.value()
        )
        self._presenter.max_inline_subshapes = dlg.max_inline_subshapes_spin.value()

        self._settings_restored = True

    def _save_settings(self) -> None:
        # Nothing is worth saving until the restore has finished. Restoring
        # one widget makes it emit its own change signal, and several of
        # those are wired to this method -- so a save fired mid-restore
        # writes the *defaults* of every widget not yet restored, over the
        # values still waiting to be read. That is silent: the setting that
        # gets clobbered is whichever one happens to be restored later in
        # the method, so adding a setting can break an unrelated one.
        if not self._settings_restored:
            return
        self._settings.setValue("geometry", self.saveGeometry())
        self._settings.setValue("splitter", self.splitter.saveState())
        self._settings.setValue("thumb_size", self.image_view.size_slider.value())
        for key, widget, kind, _default in self._simple_settings():
            if kind == "bool":
                value = str(widget.isChecked()).lower()
            elif kind == "text":
                value = widget.text()
            else:
                value = widget.value()
            self._settings.setValue(key, value)
        self._settings.setValue("mirror_axis", self.mirror_axis_combo.currentText())
        self._settings.setValue(
            "color_presets",
            ";".join(
                ",".join(f"{c:.4f}" for c in btn.property("rgb"))
                for btn in self.color_preset_btns
            ),
        )
        for side, rgb in self.settings_dialog.side_colors().items():
            self._settings.setValue(
                f"side_color_{side}", ",".join(f"{c:.4f}" for c in rgb)
            )
        self._settings.setValue("move_axes", self._checked_move_axes())
        self._settings.setValue("rotate_axis", self._checked_rotate_axes())
        self._settings.setValue(
            "fine_adjust_expanded", str(self._fine_adjust_expanded).lower()
        )
        for key, group in self.tool_groups.items():
            self._settings.setValue(
                f"group_{key}_expanded", str(group.is_expanded()).lower()
            )
        self._settings.setValue(
            "show_search", str(self.settings_dialog.show_search_cb.isChecked()).lower()
        )
        self._settings.setValue(
            "show_preview", str(self.settings_dialog.show_preview_cb.isChecked()).lower()
        )
        self._settings.setValue(
            "show_control_settings",
            str(self.settings_dialog.show_control_settings_cb.isChecked()).lower(),
        )

    def closeEvent(self, event) -> None:
        log.info("closeEvent triggered — saving settings")
        if log.isEnabledFor(logging.DEBUG):
            import traceback

            # The call stack shows *what* triggered the close; only worth
            # its many lines when debugging an unexpected close.
            log.debug("closeEvent call stack:\n%s",
                      "".join(traceback.format_stack()[:-1]))
        # A slider drag closes its undo chunk on sliderReleased. Tearing the
        # panel down mid-drag means that event never fires, so close the
        # chunk here instead — an open chunk outlives the window and would
        # break Ctrl+Z for the rest of the Maya session. No-op when idle.
        try:
            self._presenter.scale_drag_end()
            self._presenter.move_drag_end()
            self._presenter.rotate_drag_end()
        except Exception:
            log.exception("closeEvent: failed to close an active slider drag")
        try:
            self._save_settings()
        except RuntimeError:
            # PySide raises this when the C++ side of a widget is already
            # gone — the case when Maya tears down a workspaceControl and we
            # close the stale ControlMe still hanging off it. There is
            # nothing left to read settings from, and the live panel saves
            # its own; the scriptJob below is what actually must be freed.
            log.warning("closeEvent: widget already destroyed, settings not saved")
        remove_selection_watch(self._selection_job)
        self._selection_job = None
        remove_undo_watch(self._undo_jobs)
        self._undo_jobs = []
        self._watch_ids.clear()
        log.info("closeEvent complete — window is closing")
        # Pairs with log_environment()'s startup banner. A log that ends
        # without this line says Maya went down with ControlMe open, which is
        # a different bug from one that reports an error and stops.
        log_shutdown()
        super().closeEvent(event)


# ``show_as_workspace_control`` is imported from ``control_me.views.maya_integration``
# at the top of this module so external callers (``launcher.py``,
# ``install_control_me.py``) can keep importing it from
# ``control_me.views.main_view``.
