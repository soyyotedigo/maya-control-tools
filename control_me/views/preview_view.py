"""Rotatable wireframe preview of the selected library shape.

Sits below the outliner's search box (see groups_view.py's create_layout):
drag with the left mouse button to orbit, the same click-and-drag gesture
Maya's own viewport tumble uses. Pure QPainter, the same wireframe
technique the thumbnail grid uses (images_view.py's _render_shape_preview)
— no OpenGL, no live Maya scene needed, just a live rotation angle instead
of a fixed named projection.
"""
from __future__ import annotations

import math

from control_me.compat import QtCore, QtGui, QtWidgets
from control_me.model.shape_data import decode_color, decode_cv_data, shape_curves

# Matches images_view.py's own "Perspective" isometric default (30/45), so
# a shape looks the same the instant it's selected as it did in the grid,
# before any drag moves it.
_DEFAULT_PITCH = 30.0
_DEFAULT_YAW = 45.0

# Degrees of rotation per pixel of drag.
_DRAG_SENSITIVITY = 0.5


def orbit_icon() -> "QtGui.QIcon":
    """A small orbit glyph: a tilted ring with an arrowhead, like the
    tumble icon of a 3D viewport. Drawn so it matches the other glyphs of
    the panel instead of loading a raster."""
    box = 16
    pixmap = QtGui.QPixmap(box, box)
    pixmap.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    pen = QtGui.QPen(QtGui.QColor("#dddddd"))
    pen.setWidthF(1.3)
    pen.setCapStyle(QtCore.Qt.RoundCap)
    painter.setPen(pen)
    painter.translate(box / 2, box / 2)
    painter.rotate(-25)
    painter.drawArc(QtCore.QRectF(-6.5, -3.2, 13, 6.4), 30 * 16, 300 * 16)
    painter.drawLine(QtCore.QPointF(5.6, -1.4), QtCore.QPointF(6.9, 1.2))
    painter.drawLine(QtCore.QPointF(5.6, -1.4), QtCore.QPointF(3.2, -0.4))
    painter.setBrush(QtGui.QColor("#dddddd"))
    painter.drawEllipse(QtCore.QPointF(0, 0), 1.3, 1.3)
    painter.end()
    return QtGui.QIcon(pixmap)


def _rotate_project(points: list, pitch_deg: float, yaw_deg: float) -> list:
    """Rotate 3D points (pitch around X, then yaw around Y) and drop Z."""
    pitch = math.radians(pitch_deg)
    yaw = math.radians(yaw_deg)
    cosp, sinp = math.cos(pitch), math.sin(pitch)
    cosy, siny = math.cos(yaw), math.sin(yaw)
    result = []
    for x, y, z in points:
        y1 = y * cosp - z * sinp
        z1 = y * sinp + z * cosp
        x2 = x * cosy + z1 * siny
        result.append((x2, y1))
    return result


def _fit_to_box(pts2d: list, w: float, h: float, padding: float) -> list:
    """Scale/center projected points into a square area inscribed in the
    widget, uniformly on both axes.

    A single ``draw_size`` (not separate width/height draw areas) is what
    keeps the shape from stretching: the widget's box is rarely square
    (the outliner column is narrow, the fixed height is 243px), and
    dividing both axes by the same ``span`` but multiplying by two
    DIFFERENT draw extents scales X and Y by different factors -- the
    shape visibly deformed on every rotation and on every panel resize,
    reported live ("no deformar la forma... tanto al rotar como al
    cambiar el tamaño de la UI").
    """
    if not pts2d:
        return []
    xs = [p[0] for p in pts2d]
    ys = [p[1] for p in pts2d]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    x_span = max_x - min_x
    y_span = max_y - min_y
    span = max(x_span, y_span) or 1.0
    draw_size = min(w, h) - 2 * padding
    origin_x = (w - draw_size) / 2
    origin_y = (h - draw_size) / 2
    x_offset = (span - x_span) / 2
    y_offset = (span - y_span) / 2
    result = []
    for x, y in pts2d:
        px = origin_x + ((x - min_x + x_offset) / span) * draw_size
        py = origin_y + ((max_y + y_offset - y) / span) * draw_size
        result.append(QtCore.QPointF(px, py))
    return result


class ShapePreviewWidget(QtWidgets.QWidget):
    """Wireframe of the selected library shape, orbited by left-click drag."""

    # Emits (pitch, yaw) once a drag that actually changed the angle
    # releases -- lets main_view.py persist the shape's last-viewed
    # rotation (see set_shape's pitch/yaw params), requested live
    # ("cuando vuelvo a clickear el item, abre el preview en la misma
    # posicion que lo deje"). Not emitted on a plain click with no
    # movement, so browsing the library without ever dragging never
    # writes to the database.
    rotation_changed = QtCore.Signal(float, float)

    # (pitch, yaw) of the view as it is now, from the right-click menu's
    # "Use this view as thumbnail": main_view.py stores it on the shape so
    # the grid draws that shape from this angle.
    thumbnail_requested = QtCore.Signal(float, float)

    #: Starting height. It used to match Control Settings' own height
    #: (main_view.py's settings_group) so the two panels read as a pair;
    #: since that panel went to one row per operation it is about half
    #: as tall, and matching it would leave too small a preview to read a
    #: shape, so this keeps its own size. Only a STARTING point:
    #: groups_view.py puts this widget in a vertical QSplitter with the
    #: shape list above it, so a viewer can drag the boundary to resize
    #: it -- requested live ("poder estirarlo hacia arriba").
    DEFAULT_HEIGHT = 264

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        # A floor, not a fixed height: tall enough that dragging the
        # splitter down still leaves the wireframe and its "Preview"
        # caption legible, never a sliver.
        self.setMinimumHeight(80)
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred
        )
        self.setToolTip(
            "Shape preview\n\nDrag to orbit. Right-click to use this view\nas the shape's thumbnail."
        )
        self.setCursor(QtCore.Qt.OpenHandCursor)
        self._pitch = _DEFAULT_PITCH
        self._yaw = _DEFAULT_YAW
        self._curves: list[dict] = []
        self._color: tuple | None = None
        self._drag_origin: QtCore.QPoint | None = None
        # The (pitch, yaw) at the start of the current drag, or None
        # when not dragging -- compared against the current angle on
        # release so a plain click (press+release, no movement) never
        # fires rotation_changed. See mousePressEvent/mouseReleaseEvent.
        self._drag_start_rotation: tuple[float, float] | None = None
        # Curve indices to draw emphasized (others dimmed), or empty to
        # draw every curve normally -- mirrors the grid's own selection
        # highlight (see ImageView._set_highlighted_curves /
        # images_view.py's _render_shape_preview highlight_indices), so
        # selecting sub-shape row(s) highlights them here too, not just
        # in the parent's grid thumbnail. Selection-driven only, not hover
        # -- removed live ("el mouseover que me resalte la shape... no
        # va mas... solo cuando selecciono una shape se ve"). See
        # set_selected_indices.
        self._selected_indices: frozenset[int] = frozenset()

    def set_shape(
        self, cv_data_json, degree: int, color_json,
        pitch: float | None = None, yaw: float | None = None,
    ) -> None:
        """Load a new shape to preview.

        ``pitch``/``yaw``, when given (a shape with a previously saved
        rotation -- see main_view.py's _update_preview), restore the
        angle the shape was last left at instead of resetting to the
        default view. None for either (a shape with no saved rotation
        yet) falls back to the default, matching the grid's own
        thumbnail so a freshly selected shape reads the same in both
        places before it's ever dragged.
        """
        cv_data = decode_cv_data(cv_data_json)
        self._curves = shape_curves(cv_data, degree)
        self._color = decode_color(color_json)
        self._pitch = pitch if pitch is not None else _DEFAULT_PITCH
        self._yaw = yaw if yaw is not None else _DEFAULT_YAW
        self._selected_indices = frozenset()
        self.update()

    def clear_shape(self) -> None:
        """Show the empty placeholder — nothing selected."""
        self._curves = []
        self._selected_indices = frozenset()
        self.update()

    def set_selected_indices(self, indices) -> None:
        """Emphasize every curve index in ``indices`` (dimming the rest),
        for a click-based multi-selection of sub-shape rows -- several
        can be ctrl+click-selected at once. No-op repaint when the value
        doesn't actually change."""
        indices = frozenset(indices)
        if indices == self._selected_indices:
            return
        self._selected_indices = indices
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == QtCore.Qt.LeftButton and self._curves:
            self._drag_origin = event.pos()
            self._drag_start_rotation = (self._pitch, self._yaw)
            self.setCursor(QtCore.Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_origin is None:
            return
        delta = event.pos() - self._drag_origin
        self._drag_origin = event.pos()
        # Right = spin right, up = look from above -- Maya's own tumble.
        self._yaw += delta.x() * _DRAG_SENSITIVITY
        self._pitch = max(-89.0, min(89.0, self._pitch - delta.y() * _DRAG_SENSITIVITY))
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == QtCore.Qt.LeftButton:
            self._drag_origin = None
            self.setCursor(QtCore.Qt.OpenHandCursor)
            if (
                self._drag_start_rotation is not None
                and self._drag_start_rotation != (self._pitch, self._yaw)
            ):
                self.rotation_changed.emit(self._pitch, self._yaw)
            self._drag_start_rotation = None

    def contextMenuEvent(self, event) -> None:
        """Right-click: use the current view as the shape's grid thumbnail."""
        menu = QtWidgets.QMenu(self)
        use_view = menu.addAction(orbit_icon(), "Use this view as thumbnail")
        use_view.setEnabled(bool(self._curves))
        reset_view = menu.addAction("Reset view")
        reset_view.setEnabled(bool(self._curves))
        chosen = menu.exec_(event.globalPos())
        if chosen is use_view:
            self.thumbnail_requested.emit(self._pitch, self._yaw)
        elif chosen is reset_view:
            self._pitch, self._yaw = _DEFAULT_PITCH, _DEFAULT_YAW
            self.update()
            self.rotation_changed.emit(self._pitch, self._yaw)

    def paintEvent(self, event) -> None:
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.fillRect(self.rect(), QtGui.QColor("#2b2b2b"))

        # Caption in the corner, same role as a QGroupBox title (see
        # "Control Settings" beside it) -- this widget has no groupbox
        # border of its own to hang a title off, so it's drawn directly.
        painter.setPen(QtGui.QColor("#bbbbbb"))
        painter.drawText(
            self.rect().adjusted(6, 4, -6, -4),
            QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop,
            "Preview",
        )

        if not self._curves:
            painter.setPen(QtGui.QColor("#808080"))
            painter.drawText(
                self.rect(), QtCore.Qt.AlignCenter, "Select a shape to preview"
            )
            painter.end()
            return

        def _qpen(rgb: tuple | None) -> QtGui.QPen:
            if rgb:
                r, g, b = [int(c * 255) for c in rgb]
                pen = QtGui.QPen(QtGui.QColor(r, g, b))
            else:
                pen = QtGui.QPen(QtGui.QColor(200, 200, 200))
            pen.setWidthF(1.4)
            return pen

        default_pen = _qpen(self._color)
        painter.setPen(default_pen)

        w, h = float(self.width()), float(self.height())
        padding = min(w, h) * 0.18
        all_points = [p for c in self._curves for p in c["cv_positions"]]
        pts2d = _rotate_project(all_points, self._pitch, self._yaw)
        pts_px = _fit_to_box(pts2d, w, h, padding)

        idx = 0
        for curve_i, curve in enumerate(self._curves):
            count = len(curve["cv_positions"])
            pts = pts_px[idx:idx + count]
            idx += count
            if len(pts) < 2:
                continue
            path = QtGui.QPainterPath()
            path.moveTo(pts[0])
            for pt in pts[1:]:
                path.lineTo(pt)
            # form 2 (periodic) already repeats its first `degree` CVs at
            # the end of cv_positions -- closeSubpath() on top of that
            # draws a spurious extra chord back to CV 0, a visible "cut"
            # across the real arc. See images_view.py's own
            # _render_shape_preview for the full explanation (same fix,
            # same bug, reported live on a captured circle).
            if curve.get("form") == 1:
                path.closeSubpath()
            # A curve with its own color (see combine_shapes in
            # shape_service.py) draws in that instead of the shape's
            # overall one, so a combined shape's original per-source
            # colors stay distinguishable here too.
            curve_color = curve.get("color")
            pen = _qpen(curve_color) if curve_color else default_pen
            if self._selected_indices:
                pen = QtGui.QPen(pen)
                if curve_i in self._selected_indices:
                    pen.setWidthF(pen.widthF() + 0.8)
                else:
                    dimmed = QtGui.QColor(pen.color())
                    dimmed.setAlpha(round(dimmed.alpha() * 0.35))
                    pen.setColor(dimmed)
            painter.setPen(pen)
            painter.drawPath(path)

        painter.end()
