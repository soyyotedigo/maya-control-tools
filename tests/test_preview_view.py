"""Tests for ShapePreviewWidget's curve selection highlight -- no Maya
required.

Requested live: selecting a sub-shape row in the grid already highlights
that curve in its parent's own grid thumbnail; the same highlight should
also show in the outliner's rotatable preview underneath, not just the
grid. Selection-driven only, not hover -- a mouseover highlight was
removed live ("el mouseover que me resalte la shape... no va mas... solo
cuando selecciono una shape se ve").
"""
from __future__ import annotations

import json

from control_me.compat import QtCore
from control_me.views.preview_view import ShapePreviewWidget

_COMBO_CV_DATA = json.dumps({
    "v": 2,
    "shapes": [
        {"cv": [[0, 0, 0], [1, 0, 0]], "degree": 1, "color": [1.0, 0.0, 0.0]},
        {"cv": [[0, 1, 0], [1, 1, 0]], "degree": 1, "color": [0.0, 1.0, 0.0]},
    ],
})


def _widget(qapp) -> ShapePreviewWidget:
    widget = ShapePreviewWidget()
    widget.resize(200, 200)
    widget.set_shape(_COMBO_CV_DATA, 1, None)
    return widget


def test_set_selected_indices_changes_the_rendered_pixels(qapp):
    widget = _widget(qapp)
    before = widget.grab().toImage()

    widget.set_selected_indices({0})
    after = widget.grab().toImage()

    assert before != after


def test_set_selected_indices_empty_restores_the_plain_render(qapp):
    widget = _widget(qapp)
    plain = widget.grab().toImage()

    widget.set_selected_indices({1})
    widget.set_selected_indices(set())
    restored = widget.grab().toImage()

    assert restored == plain


def test_set_selected_indices_is_a_noop_when_unchanged(qapp):
    widget = _widget(qapp)
    widget.set_selected_indices({0})
    first = widget.grab().toImage()

    widget.set_selected_indices({0})
    second = widget.grab().toImage()

    assert first == second


def test_set_selected_indices_with_both_curves_differs_from_either_alone(qapp):
    """Selecting two sub-shape rows (ctrl+click) should keep both
    emphasized, not just the last one clicked."""
    widget = _widget(qapp)

    widget.set_selected_indices({0})
    one = widget.grab().toImage()

    widget.set_selected_indices({0, 1})
    both = widget.grab().toImage()

    plain_widget = _widget(qapp)
    plain = plain_widget.grab().toImage()

    assert both != one
    assert both != plain


def test_set_shape_and_clear_shape_reset_the_highlight(qapp):
    widget = _widget(qapp)
    widget.set_selected_indices({0})
    assert widget._selected_indices == {0}

    widget.set_shape(_COMBO_CV_DATA, 1, None)
    assert widget._selected_indices == frozenset()

    widget.set_selected_indices({1})
    widget.clear_shape()
    assert widget._selected_indices == frozenset()


# ---------------------------------------------------------------------------
# Rotation persistence -- requested live: "cuando vuelvo a clickear el item,
# abre el preview en la misma posicion que lo deje"
# ---------------------------------------------------------------------------

def test_set_shape_with_no_saved_rotation_uses_the_default(qapp):
    widget = _widget(qapp)
    assert widget._pitch == 30.0
    assert widget._yaw == 45.0


def test_set_shape_restores_a_saved_rotation(qapp):
    widget = ShapePreviewWidget()
    widget.resize(200, 200)

    widget.set_shape(_COMBO_CV_DATA, 1, None, pitch=12.5, yaw=-40.0)

    assert widget._pitch == 12.5
    assert widget._yaw == -40.0


def _drag(widget, dx: int, dy: int) -> None:
    from control_me.compat import QtGui

    start = QtCore.QPoint(50, 50)
    end = start + QtCore.QPoint(dx, dy)
    press = QtGui.QMouseEvent(
        QtCore.QEvent.MouseButtonPress, start, QtCore.Qt.LeftButton,
        QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
    )
    widget.mousePressEvent(press)
    move = QtGui.QMouseEvent(
        QtCore.QEvent.MouseMove, end, QtCore.Qt.LeftButton,
        QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
    )
    widget.mouseMoveEvent(move)
    release = QtGui.QMouseEvent(
        QtCore.QEvent.MouseButtonRelease, end, QtCore.Qt.LeftButton,
        QtCore.Qt.NoButton, QtCore.Qt.NoModifier,
    )
    widget.mouseReleaseEvent(release)


def test_dragging_emits_rotation_changed_with_the_new_angle(qapp):
    widget = _widget(qapp)
    received = []
    widget.rotation_changed.connect(lambda pitch, yaw: received.append((pitch, yaw)))

    _drag(widget, 20, 10)

    assert received == [(widget._pitch, widget._yaw)]
    assert received[0] != (30.0, 45.0)


def test_a_plain_click_with_no_movement_does_not_emit_rotation_changed(qapp):
    widget = _widget(qapp)
    received = []
    widget.rotation_changed.connect(lambda pitch, yaw: received.append((pitch, yaw)))

    _drag(widget, 0, 0)

    assert received == []


def test_periodic_curve_does_not_draw_a_spurious_closing_chord(qapp):
    """Same bug, same fix, as images_view.py's own
    test_periodic_curve_does_not_draw_a_spurious_closing_chord -- this
    widget has its own separate QPainter draw loop with the identical
    ``if curve.get("form"): path.closeSubpath()`` mistake. Reported
    live: a circle captured from the scene (periodic, form 2) rendered
    with "un corte" in the grid; this widget draws the same cv_data and
    had the same bug. Checks one pixel on the buggy chord (found by
    diffing a real render against this widget's own default 30/45 deg
    view with the bug toggled on) against the widget's own solid
    background color, since the retraced wrap segments make a strict
    whole-image comparison too strict (see the sibling test's own
    docstring for why).
    """
    unique = [
        [1.0, 0.0, 0.0], [0.71, 0.0, 0.71], [0.0, 0.0, 1.0], [-0.71, 0.0, 0.71],
        [-1.0, 0.0, 0.0], [-0.71, 0.0, -0.71], [0.0, 0.0, -1.0], [0.71, 0.0, -0.71],
    ]
    periodic_cv_data = json.dumps({
        "v": 2,
        "shapes": [{"cv": unique + unique[:3], "degree": 3, "form": 2}],
    })

    widget = ShapePreviewWidget()
    widget.resize(200, 200)
    widget.set_shape(periodic_cv_data, 1, None)
    img = widget.grab().toImage()

    assert img.pixelColor(147, 101).getRgb() == (43, 43, 43, 255)
