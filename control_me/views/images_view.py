"""
Right panel — visual grid of control shape thumbnails.

Thumbnails are drawn procedurally with QPainter using 2D projections
of the shape CV points, so no Maya viewport or external images needed.
"""
from __future__ import annotations

import math
from functools import lru_cache

from control_me.compat import QAction, QtCore, QtGui, QtWidgets
from control_me.config import THUMBNAIL_CACHE_SIZE
from control_me.model.shape_data import (
    decode_color,
    decode_cv_data,
    encode_color,
    encode_cv_data,
    shape_curves,
)
from control_me.views.base_shape_list import CURVE_ROLE, BaseShapeList, InlineRenameDelegate
from control_me.views.preview_view import _rotate_project


def _arrow_zone_for(size: int) -> int:
    """Side length of the ▸/▾ badge for a thumbnail of ``size`` px.

    Reported live: the badge stayed a fixed 16px square while the size
    slider scaled the thumbnail itself from 64 to 192px -- barely
    visible at the largest setting, oversized at the smallest. Scaled
    proportionally instead, both the paint area (_overlay_arrow) and
    the click target (_DraggableList._is_arrow_hit) call this so they
    can never drift apart. size // 6 keeps the default 96px thumbnail's
    badge at the same 16px it always was; 12 is a floor so it stays
    clickable at the 64px setting.
    """
    return max(12, size // 6)


# The click target is NOT the drawn badge: that is a few pixels of triangle,
# too small to aim at when the thumbnails are small (reported live). It is a
# square at least this big, centred on the triangle.
ARROW_HIT_MIN = 28
ARROW_HIT_SLOP = 12


def _arrow_hit_rect(cell: "QtCore.QRect", size: int) -> "QtCore.QRect":
    """The square that toggles expand/collapse for an item whose cell is
    ``cell`` and whose thumbnail is ``size`` px.

    Horizontally centred on the drawn triangle (the badge sits in the
    THUMBNAIL's top-left corner, and the thumbnail is centred in a cell
    wider than it), running down from the cell's top edge -- centring it
    vertically too would hang half of it above the cell, where nothing
    can be clicked. Always at least ARROW_HIT_MIN square, whatever the
    thumbnail size; larger thumbnails get a proportionally larger one. The
    icon itself is unchanged -- only this target is bigger.
    """
    zone = _arrow_zone_for(size)
    hit = max(ARROW_HIT_MIN, zone + ARROW_HIT_SLOP)
    icon_left = cell.left() + (cell.width() - size) // 2
    cx = icon_left + zone // 2
    return QtCore.QRect(cx - hit // 2, cell.top(), hit, hit)


# MIME type used for drag-and-drop from the shape grid to Maya viewport.
_MIME_TYPE = "application/x-controlme-shape"

# Preview sizes for the slider steps
IMAGE_SIZES = {0: 64, 1: 96, 2: 128, 3: 192}

# Every thumbnail is drawn in perspective (the old Front / Top / Side picker
# is gone); a shape can override it with an angle taken from the preview.
_DEFAULT_PROJECTION = "Perspective"

# 2D projections _project_points understands.
# "Perspective" is handled specially in _project_points (isometric).
PROJECTIONS = {
    "Front":       lambda p: (p[0], p[1]),                          # XY
    "Top":         lambda p: (p[0], p[2]),                          # XZ
    "Side":        lambda p: (p[2], p[1]),                          # ZY
    "Perspective": None,                                            # isometric
}

# Muted, not full text color -- these sit beside the slider/combo as a
# quiet cue, not a label competing with the thumbnails below them.
_TOOLBAR_GLYPH_COLOR = "#909090"


def _grid_glyph(box: int, cell: float, gap: float) -> QtGui.QPixmap:
    """A tiny 2x2 rounded-square glyph marking one end of the size slider.

    Drawn, not loaded from disk -- at this size (11-17px) a raster asset
    would need its own @1x/@2x pair for no visual gain over four painted
    rects.
    """
    pixmap = QtGui.QPixmap(box, box)
    pixmap.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    pen = QtGui.QPen(QtGui.QColor(_TOOLBAR_GLYPH_COLOR))
    pen.setWidthF(1.2)
    painter.setPen(pen)
    offset = (box - (2 * cell + gap)) / 2
    for row in range(2):
        for col in range(2):
            x = offset + col * (cell + gap)
            y = offset + row * (cell + gap)
            painter.drawRoundedRect(QtCore.QRectF(x, y, cell, cell), 1, 1)
    painter.end()
    return pixmap


def _isometric_project(points: list) -> list:
    """Isometric projection that works for both flat and 3D shapes.

    Applies a ~30 deg rotation around X then ~45 deg around Y so that
    all three axes are visible — even when a shape is completely flat
    on one plane.
    """
    cos30 = math.cos(math.radians(30))
    sin30 = math.sin(math.radians(30))
    cos45 = math.cos(math.radians(45))
    sin45 = math.sin(math.radians(45))

    result = []
    for p in points:
        x, y, z = p[0], p[1], p[2]
        # Rotate around X axis by 30 deg
        y1 = y * cos30 - z * sin30
        z1 = y * sin30 + z * cos30
        # Rotate around Y axis by 45 deg
        x2 = x * cos45 + z1 * sin45
        # Project to 2D: (x2, y1)
        result.append((x2, y1))
    return result


@lru_cache(maxsize=THUMBNAIL_CACHE_SIZE)
def _cached_render(cv_data_json, degree: int, size: int,
                   projection: str, color_json,
                   rotation: tuple | None = None) -> "QtGui.QPixmap":
    """Thumbnail renderer with LRU cache keyed on content.

    All parameters must be hashable (strings, ints).  ``cv_data_json``
    and ``color_json`` are the raw DB JSON strings (or None).
    """
    cv_data = decode_cv_data(cv_data_json)
    color = decode_color(color_json)
    return _render_shape_preview(
        cv_data, degree, size, projection, color, rotation=rotation
    )


@lru_cache(maxsize=8)
def _cached_highlighted_render(
    cv_data_json, degree: int, size: int, projection: str, color_json,
    highlight_indices: frozenset, rotation: tuple | None = None,
) -> "QtGui.QPixmap":
    """Same as _cached_render, plus one or more curves to draw emphasized.

    A separate, much smaller cache: only ever needed for whichever ONE
    combined parent currently has sub-shape row(s) selected (see
    ImageView._set_highlighted_curves), never for the whole library at
    once the way _cached_render's own cache is sized for.
    """
    cv_data = decode_cv_data(cv_data_json)
    color = decode_color(color_json)
    return _render_shape_preview(
        cv_data, degree, size, projection, color,
        highlight_indices=highlight_indices, rotation=rotation,
    )


def _overlay_arrow(pixmap: "QtGui.QPixmap", expanded: bool) -> "QtGui.QPixmap":
    """Paint a ▸/▾ badge in a combined shape's thumbnail corner -- the
    only visual cue, and the click target (see _DraggableList.
    mousePressEvent), that a row can be expanded inline.

    Copies rather than mutates ``pixmap`` -- that same object is
    ``_cached_render``'s cached return value, shared by every other item
    with identical content; painting onto it directly would leak this
    combined-only badge onto any single-curve shape that happens to
    render byte-identical CVs/color.
    """
    out = QtGui.QPixmap(pixmap)
    painter = QtGui.QPainter(out)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(QtGui.QColor(230, 230, 230))
    # A drawn triangle, not the "▸"/"▾" text glyphs -- confirmed live,
    # those render blocky/jagged at this pixel size (font hinting breaks
    # down well before a normal text size), while a plain polygon stays
    # crisp at any size.
    zone = _arrow_zone_for(out.width())
    cx, cy, r = zone / 2, zone / 2, zone * 0.22
    if expanded:
        # pointing down
        points = [QtCore.QPointF(cx - r, cy - r * 0.6),
                  QtCore.QPointF(cx + r, cy - r * 0.6),
                  QtCore.QPointF(cx, cy + r * 0.8)]
    else:
        # pointing right
        points = [QtCore.QPointF(cx - r * 0.6, cy - r),
                  QtCore.QPointF(cx - r * 0.6, cy + r),
                  QtCore.QPointF(cx + r * 0.8, cy)]
    painter.drawPolygon(QtGui.QPolygonF(points))
    painter.end()
    return out


def _overlay_shape_tag(pixmap: "QtGui.QPixmap") -> "QtGui.QPixmap":
    """Paint a plain white "SHAPE" label into a curve's own thumbnail,
    pinned to its top edge.

    Generic and un-numbered on purpose -- it marks "this is one of the
    shapes that make up a combined control", not which one; the curve's
    own name (or "Shape N" fallback) already does the telling-apart in
    the label below the thumbnail. Painted into the icon itself rather
    than added as a row above the cell, so it needs no taller grid row
    -- every cell in the grid already renders at the same fixed size
    (see _render_icon's own docstring on why child and parent share
    one size). A soft drop shadow, not a filled background, keeps it
    legible over whatever color the curve underneath happens to be.
    """
    out = QtGui.QPixmap(pixmap)
    painter = QtGui.QPainter(out)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    font = QtGui.QFont()
    font.setPixelSize(max(7, round(out.width() * 0.09)))
    font.setBold(True)
    font.setLetterSpacing(QtGui.QFont.AbsoluteSpacing, 0.5)
    painter.setFont(font)
    rect = QtCore.QRect(0, 2, out.width(), font.pixelSize() + 4)
    painter.setPen(QtGui.QColor(0, 0, 0, 165))
    painter.drawText(rect.translated(0, 1), QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop, "SHAPE")
    painter.setPen(QtGui.QColor(255, 255, 255))
    painter.drawText(rect, QtCore.Qt.AlignHCenter | QtCore.Qt.AlignTop, "SHAPE")
    painter.end()
    return out


# Accent colors for _overlay_group_border -- the combined parent gets
# the app's own blue accent (matches the Highlight color in
# controlme.qss, #5285a6), while each of its child cells gets a warm
# amber instead of a dimmer version of that same blue: a same-hue-less-
# alpha border read as "the same thing, just fainter" rather than "a
# different kind of row," which is exactly the distinction being drawn
# here between the whole control and its individual curves.
_GROUP_BORDER_COLOR = QtGui.QColor(90, 160, 220)
_GROUP_BORDER_COLOR_CHILD = QtGui.QColor(214, 158, 74)


def _overlay_group_border(
    pixmap: "QtGui.QPixmap",
    connect_left: bool = False,
    connect_right: bool = False,
    is_parent: bool = False,
) -> "QtGui.QPixmap":
    """Frame a thumbnail -- painted on an expanded parent and every one
    of its child cells alike, since the grid's wrap can put a child on a
    different visual row than its parent with nothing else to show
    they're part of the same shape.

    ``is_parent`` picks a heavier border in the app's blue accent for
    the combined control, and a thinner amber one for each of its
    curves, so the two are visually distinguishable, not just
    "connected."

    ``connect_left``/``connect_right`` add a short stub reaching past the
    border toward whichever neighbor sits there in the group's left-to-
    right order (parent, then each curve). The grid's own cell spacing
    means this can't become one continuous line all the way to the next
    cell without replacing QListWidget's built-in layout -- an
    approximation the user explicitly chose over that bigger, riskier
    change. It still reads as "reaches toward its neighbor" rather than
    a border floating with no connection at all.
    """
    out = QtGui.QPixmap(pixmap)
    painter = QtGui.QPainter(out)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    color = _GROUP_BORDER_COLOR if is_parent else _GROUP_BORDER_COLOR_CHILD
    width = 3 if is_parent else 1
    pen = QtGui.QPen(color)
    pen.setWidth(width)
    painter.setPen(pen)
    inset = width / 2
    painter.drawRect(
        QtCore.QRectF(inset, inset, out.width() - 2 * inset - 1, out.height() - 2 * inset - 1)
    )
    mid_y = out.height() // 2
    stub = 6
    if connect_left:
        painter.drawLine(0, mid_y, stub, mid_y)
    if connect_right:
        painter.drawLine(out.width() - stub, mid_y, out.width(), mid_y)
    painter.end()
    return out


class _DraggableList(QtWidgets.QListWidget):
    """QListWidget that initiates a MIME drag encoding the shape key.

    Overrides mouse events directly so the drag works regardless of the
    Movement mode set on the list (Static prevents Qt's built-in drag).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_origin = None
        self._owner = None  # set by ImageView right after construction

    def set_owner(self, owner) -> None:
        """``owner`` is the ImageView, for the two things below it alone
        knows: which keys are combined, and where to emit the toggle."""
        self._owner = owner

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            item = self.itemAt(event.pos())
            if item is not None and self._is_arrow_hit(item, event.pos()):
                # Consumed here, not delegated to super(): a corner click
                # toggles expand/collapse only, touching neither selection
                # nor drag -- setting no _drag_origin means mouseMoveEvent
                # naturally skips the drag-out gesture for this press.
                self._owner.expand_toggle_requested.emit(
                    item.data(QtCore.Qt.UserRole)
                )
                return
            self._drag_origin = event.pos()
        super().mousePressEvent(event)

    def _is_arrow_hit(self, item, pos) -> bool:
        if self._owner is None or item.data(CURVE_ROLE) is not None:
            return False
        key = item.data(QtCore.Qt.UserRole)
        if key not in self._owner._combined_keys:
            return False
        return _arrow_hit_rect(self.visualItemRect(item), self._owner._size).contains(pos)

    def _drag_keys(self, drag_item) -> list[str]:
        """Shape keys to put in the drag payload for a press starting on
        ``drag_item``.

        Drags every selected item, not just the one under the cursor — the
        viewport drop handler (``ControlMe._create_control_from_drop``)
        already expects a newline-separated list of keys for exactly this
        case. Qt's own selection model keeps a press on an already-selected
        item from collapsing the multi-selection until release, which is
        what lets a drag start from inside it; falling back to drag_item
        alone covers a plain click-drag, where it is the only selected item.

        Split out from ``mouseMoveEvent`` so the selection logic is
        testable without going through ``QDrag.exec_()``, which blocks
        waiting for a drop and cannot run in a headless test.
        """
        selected = self.selectedItems() or [drag_item]
        return [
            item.data(QtCore.Qt.UserRole)
            for item in selected
            if item.data(QtCore.Qt.UserRole)
        ]

    def mouseMoveEvent(self, event):
        if not (event.buttons() & QtCore.Qt.LeftButton) or self._drag_origin is None:
            super().mouseMoveEvent(event)
            return
        dist = (event.pos() - self._drag_origin).manhattanLength()
        if dist < QtWidgets.QApplication.startDragDistance():
            # Swallowed, not delegated to Qt's default handling. This view
            # leaves dragEnabled off and drives its own drag below instead,
            # but every small move before that starts still arrives here
            # with the left button held -- and Qt's own
            # QAbstractItemView.mouseMoveEvent, called via super() for each
            # of those, can narrow an existing multi-selection on its own
            # (its default in-between-clicks handling) well before this
            # method ever decides to start a real drag. Confirmed against
            # a real multi-select-then-drag: the selection visibly cleared
            # mid-gesture, before the drop, when this delegated to super().
            return

        drag_item = self.itemAt(self._drag_origin)
        if not drag_item:
            return
        keys = self._drag_keys(drag_item)
        if not keys:
            return
        # Snapshot the selection that's actually being dragged, so it can be
        # put back after the synthetic release below — which, left alone,
        # collapses a multi-selection down to one item the same way a plain
        # click would (confirmed: 2 selected items -> 1 after that release),
        # making a multi-shape drag look like it wiped the selection it
        # just used.
        dragged_items = list(self.selectedItems()) or [drag_item]

        mime = QtCore.QMimeData()
        mime.setData(_MIME_TYPE, "\n".join(keys).encode("utf-8"))

        pixmap = drag_item.icon().pixmap(64, 64)
        drag = QtGui.QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(pixmap)
        drag.setHotSpot(QtCore.QPoint(pixmap.width() // 2, pixmap.height() // 2))
        drag.exec_(QtCore.Qt.CopyAction)
        self._drag_origin = None

        # After the drag ends Qt still thinks the mouse button is held down
        # (super().mousePressEvent was called but never got a matching release).
        # Send a synthetic release so the list view clears its rubber-band
        # / selection state, preventing a stray group-selection box when the
        # user clicks back on the UI after dropping in the Maya viewport.
        release = QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonRelease,
            event.pos(),
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoButton,
            QtCore.Qt.NoModifier,
        )
        super().mouseReleaseEvent(release)

        # The release above is Qt's own default handler, which treats it as
        # an ordinary click and collapses the selection to a single item.
        # Restore what was actually dragged, so a multi-shape drop leaves
        # the same shapes selected in the library that were just placed in
        # the viewport, instead of silently narrowing to one.
        self.clearSelection()
        for item in dragged_items:
            item.setSelected(True)


class ImageView(BaseShapeList, QtWidgets.QWidget):
    """Icon-mode grid of shape previews with size slider and search."""

    shape_selected = QtCore.Signal(str)    # emits shape key
    shape_renamed = QtCore.Signal(str, str)  # emits (old_key, new_label)
    combine_requested = QtCore.Signal(list)  # emits the selected keys to combine
    join_requested = QtCore.Signal(list)  # emits the selected keys to join
    # emits (shape_name, (r, g, b)) -- the EXACT shape the inline Color...
    # context action was opened for, not "whatever is selected" (see
    # main_view.py's _on_grid_color_picked docstring for why that
    # distinction matters).
    color_picked = QtCore.Signal(str, tuple)
    apply_requested = QtCore.Signal()       # double-click → Replace Control
    context_menu_about_to_show = QtCore.Signal()  # right before the menu opens
    expand_toggle_requested = QtCore.Signal(str)  # arrow corner clicked for this key
    curve_context_menu_requested = QtCore.Signal(list, QtCore.QPoint)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._size = IMAGE_SIZES[1]
        self._shapes: list = []  # list of shape dicts from DB
        # Keys with 2+ curves (set by main_view.py via mark_combined) --
        # only these get the arrow badge drawn on their thumbnail.
        self._combined_keys: set = set()
        # key -> the temporary child QListWidgetItems (and, in lockstep,
        # the matching self._shapes placeholder entries) currently shown
        # right after it. Absence IS "collapsed" -- see groups_view.py's
        # identical structure for why there's no separate boolean.
        self._expanded: dict = {}
        # parent_key -> the set of its curve indices currently SELECTED
        # among its expanded child rows -- read by _render_icon to draw
        # those curves emphasized (and the rest dimmed) in the PARENT's
        # own thumbnail, so selecting "FK" shows where FK is inside the
        # combined preview. A dict (not a single (key, index) pair) so
        # ctrl+click-selecting several sub-shape rows of the same parent
        # highlights all of them here too, matching the outliner's
        # rotatable preview (ShapePreviewWidget._selected_indices) instead
        # of showing only the last one clicked. Selection-driven, not
        # hover -- removed live ("el mouseover que me resalte la shape...
        # no va mas... solo cuando selecciono una shape se ve"). See
        # _on_curve_selection_changed.
        self._highlighted_curves: dict[str, frozenset[int]] = {}

        self.create_widgets()
        self.create_layout()
        self.create_connections()

    def create_widgets(self):
        self.size_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.size_slider.setRange(0, 3)
        self.size_slider.setValue(1)
        self.size_slider.setTickInterval(1)
        self.size_slider.setFixedWidth(110)
        self.size_slider.setToolTip("Thumbnail size")
        # Its own objectName -- the filled sub-page rule this gets in
        # controlme.qss is scoped to this slider alone, not every QSlider
        # (the Scale jog bar deliberately stays fill-less, matching Maya's
        # own native trough; see that slider's own comment in main_view.py).
        self.size_slider.setObjectName("thumbnailSizeSlider")

        # Small/large glyphs bookending the slider -- self-explanatory
        # without a text label.
        self.size_slider_small_icon = QtWidgets.QLabel()
        self.size_slider_small_icon.setPixmap(_grid_glyph(12, 4, 2))
        self.size_slider_small_icon.setToolTip("Thumbnail size")
        self.size_slider_large_icon = QtWidgets.QLabel()
        self.size_slider_large_icon.setPixmap(_grid_glyph(17, 6, 2))
        self.size_slider_large_icon.setToolTip("Thumbnail size")

        self.list_widget = _DraggableList()
        self.list_widget.set_owner(self)
        self.list_widget.setViewMode(QtWidgets.QListView.IconMode)
        self.list_widget.setItemDelegate(InlineRenameDelegate(self.list_widget))
        self.list_widget.setIconSize(QtCore.QSize(self._size, self._size))
        self.list_widget.setGridSize(self._grid_size())
        self.list_widget.setResizeMode(QtWidgets.QListView.Adjust)
        self.list_widget.setMovement(QtWidgets.QListView.Static)
        self.list_widget.setSpacing(6)
        # False, not True: word-wrap lets each label's line count (1 or 2)
        # drive its own size hint inside the fixed grid cell, so the
        # selection highlight -- painted to the item's hint, not the cell --
        # came out a different height per item (a short single-line label
        # left a visible unhighlighted gap below it; a wrapped two-line one
        # filled the cell). Single elided line is the same height for every
        # item, so the highlight is now consistent; the full label is still
        # available via each item's tooltip (see populate()/rename below).
        self.list_widget.setWordWrap(False)
        self.list_widget.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.list_widget.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.list_widget.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        # Disable Qt's built-in double-click-to-edit so we can map double-click
        # to Replace Control; rename is accessible only via the context menu.
        self.list_widget.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.context_menu = QtWidgets.QMenu(self)
        self.replace_action = QAction("Replace Control", self)
        self.rename_action = QAction("Rename", self)
        self.color_action = QAction("Color...", self)
        self.reset_color_action = QAction("Reset Color", self)
        # Only shown for a shape whose thumbnail was set from the preview
        # (main_view.py toggles it right before the menu opens).
        self.reset_thumbnail_action = QAction("Reset Thumbnail", self)
        self.reset_thumbnail_action.setVisible(False)
        self.duplicate_action = QAction("Duplicate", self)
        # Only meaningful with 2+ shapes selected -- _show_context_menu
        # (base_shape_list.py) enables it right before the menu opens.
        self.combine_action = QAction("Combine", self)
        self.combine_action.setEnabled(False)
        # Only meaningful with 2+ shapes selected, same as Combine --
        # _show_context_menu enables it right before the menu opens too.
        # Unlike Combine (bundles curves side by side), this welds CVs
        # end-to-end into one continuous curve -- see ShapeService.
        # join_shapes for why each source must be a single curve.
        self.join_action = QAction("Join Shapes", self)
        self.join_action.setVisible(False)
        self.remove_action = QAction("Remove", self)
        # Enabled/populated by main_view.py, right before the menu opens
        # (see context_menu_about_to_show) -- only meaningful when the
        # single selected shape has 2+ curves (a combined shape).
        self.sub_shapes_menu = QtWidgets.QMenu("Sub-shapes", self)
        self.sub_shapes_menu.menuAction().setEnabled(False)
        self.context_menu.addAction(self.replace_action)
        self.context_menu.addAction(self.rename_action)
        self.context_menu.addSeparator()
        self.context_menu.addAction(self.color_action)
        self.context_menu.addAction(self.reset_color_action)
        self.context_menu.addAction(self.reset_thumbnail_action)
        self.context_menu.addAction(self.duplicate_action)
        self.context_menu.addAction(self.combine_action)
        self.context_menu.addAction(self.join_action)
        self.context_menu.addMenu(self.sub_shapes_menu)
        self.context_menu.addSeparator()
        self.context_menu.addAction(self.remove_action)

    def create_layout(self):
        # The thumbnail-size cluster (small glyph, slider, large glyph) is
        # laid out by main_view.py at the right end of the top toolbar row,
        # so it stays visible however narrow the panel gets. The widgets are
        # still created here and still belong to this view (size_slider,
        # set_thumbnail_size...).
        main = QtWidgets.QVBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(2)
        main.addWidget(self.list_widget)

    def create_connections(self):
        self.size_slider.valueChanged.connect(self._on_size_changed)
        self.list_widget.currentItemChanged.connect(self._on_item_changed)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.list_widget.itemChanged.connect(self._on_item_renamed)
        self.list_widget.itemSelectionChanged.connect(self._on_curve_selection_changed)
        self.list_widget.customContextMenuRequested.connect(self._show_context_menu)
        self._guard_multi_selection()
        self.color_action.triggered.connect(self._on_compact_color_pick)
        self.rename_action.triggered.connect(self._on_rename_action)
        self.combine_action.triggered.connect(self._on_combine_action)
        self.join_action.triggered.connect(self._on_join_action)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _grid_size(self) -> QtCore.QSize:
        """Fixed cell size: icon width + small padding for the label row."""
        w = self._size + 12
        h = self._size + 28
        return QtCore.QSize(w, h)

    @staticmethod
    def _thumbnail_rotation(shape: dict) -> tuple | None:
        """The (pitch, yaw) the shape's thumbnail was set to from the
        preview, or None for the default perspective."""
        pitch, yaw = shape.get("thumb_pitch"), shape.get("thumb_yaw")
        if pitch is None or yaw is None:
            return None
        return (float(pitch), float(yaw))

    def has_custom_thumbnail(self, key: str) -> bool:
        """Whether ``key``'s thumbnail was set from the preview."""
        return any(
            s.get("name") == key and self._thumbnail_rotation(s) is not None
            for s in self._shapes
        )

    def _render_icon(self, shape: dict) -> "QtGui.QIcon":
        """Render one shape's thumbnail, with the ▸/▾ badge, the shared
        group border and/or a child's own "SHAPE" tag overlaid as
        needed -- the single place every call site below goes through,
        so none of the three ever has to be re-applied by hand at each
        one.

        A child (has "_group", see set_expanded_curves) and its parent
        render at the same size -- they're told apart by border weight
        instead (_overlay_group_border's ``is_parent``): a size
        difference read as barely different at a glance once tried live.

        The PARENT of whichever curve(s) are currently selected (see
        _set_highlighted_curves) renders through _cached_highlighted_render
        instead of the plain _cached_render, so its preview shows those
        curves emphasized among the others -- everyone else renders
        exactly as before.
        """
        name = shape.get("name")
        highlight_indices = self._highlighted_curves.get(name) if name else None
        if highlight_indices:
            pixmap = _cached_highlighted_render(
                shape.get("cv_data"), shape.get("degree", 1),
                self._size, _DEFAULT_PROJECTION, shape.get("color"),
                highlight_indices, self._thumbnail_rotation(shape),
            )
        else:
            pixmap = _cached_render(
                shape.get("cv_data"), shape.get("degree", 1),
                self._size, _DEFAULT_PROJECTION, shape.get("color"),
                self._thumbnail_rotation(shape),
            )
        is_child = shape.get("_group") is not None
        is_combined_parent = name in self._combined_keys
        is_expanded_parent = is_combined_parent and name in self._expanded
        if is_combined_parent:
            pixmap = _overlay_arrow(pixmap, is_expanded_parent)
        # A child placeholder carries "_group" (see set_expanded_curves)
        # instead of a real name -- both it and its now-expanded parent
        # get a border, so the two read as one group even when the
        # grid's wrap puts a child on a different visual row.
        if is_expanded_parent or is_child:
            pixmap = _overlay_group_border(
                pixmap,
                connect_left=bool(shape.get("_connect_left")),
                connect_right=bool(shape.get("_connect_right")),
                is_parent=is_expanded_parent,
            )
        if is_child:
            pixmap = _overlay_shape_tag(pixmap)
        return QtGui.QIcon(pixmap)

    # ------------------------------------------------------------------
    # Public API — full load
    # ------------------------------------------------------------------

    def populate(self, shapes: list) -> None:
        """Load shape dicts from the database and render thumbnails.

        Args:
            shapes: List of shape dicts as returned by ``db.get_all_shapes()``.
        """
        # A full rebuild tears down every QListWidgetItem, so the child
        # items _expanded holds are about to be destroyed -- snapshot
        # which keys were expanded, rebuild, then re-request expansion
        # (via the same signal an arrow click uses) for whichever of
        # those keys are still present. main_view.py owns the curve data
        # needed to answer that, so it has to be the one asked again.
        expanded_before = set(self._expanded.keys())
        self._expanded = {}
        self._highlighted_curves = {}
        self._shapes = shapes
        self.list_widget.clear()
        for shape in shapes:
            item = QtWidgets.QListWidgetItem(self._render_icon(shape), shape["label"])
            item.setData(QtCore.Qt.UserRole, shape["name"])
            item.setFlags(item.flags() | QtCore.Qt.ItemIsEditable)
            item.setToolTip(shape["label"])
            self.list_widget.addItem(item)
        present = {s["name"] for s in shapes}
        for key in expanded_before:
            if key in present:
                self.expand_toggle_requested.emit(key)

    def reorder_to(self, ordered_keys: list[str]) -> None:
        """Rebuild the grid in ``ordered_keys`` order, keeping every shape's
        rendered icon (the render cache is keyed on content, and only the
        order has changed, so every icon is a cache hit).

        Used to mirror a reorder made by dragging in the outliner: keys
        that aren't already shown are silently skipped rather than
        erroring, in case the two panels' contents briefly disagree.
        """
        # Triggered by a drag-reorder in the outliner -- simplest correct
        # behaviour is to not try to carry expanded children through a
        # reorder (see OutlinerWidget._on_reordered, which does the same).
        self.collapse_all()
        by_key = {shape["name"]: shape for shape in self._shapes if shape["name"] is not None}
        self._shapes = [by_key[key] for key in ordered_keys if key in by_key]
        self.list_widget.clear()
        for shape in self._shapes:
            item = QtWidgets.QListWidgetItem(self._render_icon(shape), shape["label"])
            item.setData(QtCore.Qt.UserRole, shape["name"])
            item.setFlags(item.flags() | QtCore.Qt.ItemIsEditable)
            item.setToolTip(shape["label"])
            self.list_widget.addItem(item)

    # selected_key / selected_keys — inherited from BaseShapeList.

    def apply_filter(self, text: str) -> None:
        """Show only items whose label matches *text*. Empty string shows all."""
        from control_me.model.search import search_shapes
        labels = [s["label"] for s in self._shapes]
        matched = set(search_shapes(labels, text))
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item:
                item.setHidden(bool(text) and item.text() not in matched)

    def update_shape_color(self, shape_name: str, rgb: tuple | None) -> None:
        """Update the stored color for a shape and refresh its thumbnail.

        Pass None to reset to the default color.
        """
        for i, shape in enumerate(self._shapes):
            if shape["name"] == shape_name:
                shape["color"] = encode_color(rgb) if rgb else None
                item = self.list_widget.item(i)
                if item is None:
                    continue
                item.setIcon(self._render_icon(shape))
                break

    def refresh_shape_data(self, shape_name: str, shape: dict) -> None:
        """Replace the cached dict for one shape and re-render its
        thumbnail from it.

        Unlike ``update_shape_color``, which only ever touches the
        shape-level ``color`` column, a Sub-shapes edit (main_view.py)
        changes ``cv_data`` itself (one curve's own color, inside the v2
        payload) -- so the whole cached dict needs replacing, not just one
        field, or the thumbnail would keep rendering the pre-edit curves.
        """
        for i, existing in enumerate(self._shapes):
            if existing["name"] == shape_name:
                self._shapes[i] = shape
                item = self.list_widget.item(i)
                if item is None:
                    break
                item.setIcon(self._render_icon(shape))
                break

    # ------------------------------------------------------------------
    # Public API — granular updates
    # ------------------------------------------------------------------

    def add_shape_item(
        self, shape: dict, after_key: str | None = None, select: bool = False
    ) -> None:
        """Insert one shape item without rebuilding the full list.

        Appended at the end by default. Pass ``after_key`` (e.g. from
        duplicating a shape) to place it right after that shape instead —
        the database already orders a duplicate that way, but the granular
        add here previously ignored it and always appended, which put
        every duplicate at the end of a long library instead of next to
        the shape it came from.

        ``select`` scrolls the grid to the new item and selects it -- the
        only visible confirmation a viewer got that Create Control actually
        worked was a new row appearing off-screen at the bottom of a long
        library, easy to miss entirely.
        """
        item = QtWidgets.QListWidgetItem(self._render_icon(shape), shape["label"])
        item.setData(QtCore.Qt.UserRole, shape["name"])
        item.setFlags(item.flags() | QtCore.Qt.ItemIsEditable)
        item.setToolTip(shape["label"])

        insert_at = len(self._shapes)
        if after_key is not None:
            for i, existing in enumerate(self._shapes):
                if existing["name"] == after_key:
                    insert_at = i + 1
                    break

        self._shapes.insert(insert_at, shape)
        self.list_widget.insertItem(insert_at, item)

        if select:
            # setCurrentItem alone ADDS to an extended selection, so the rows
            # a Combine/Join started from stayed highlighted beside the new one.
            self.list_widget.clearSelection()
            self.list_widget.setCurrentItem(item)
            self.list_widget.scrollToItem(item, QtWidgets.QAbstractItemView.PositionAtCenter)

    def remove_shape_items(self, keys: list) -> None:
        """Remove shapes by key without rebuilding the full list."""
        key_set = set(keys)
        # Defensive: main_view.py collapses the specific key it's about to
        # remove before calling this, but collapsing here too means a
        # removal from any other caller can never leave orphaned child
        # rows/placeholders pointing at a key that no longer exists.
        for key in key_set:
            self.collapse(key)
        self._combined_keys -= key_set
        self._shapes = [s for s in self._shapes if s["name"] not in key_set]
        for i in range(self.list_widget.count() - 1, -1, -1):
            item = self.list_widget.item(i)
            if item and item.data(QtCore.Qt.UserRole) in key_set:
                self.list_widget.takeItem(i)

    def rename_shape_item(self, old_key: str, new_key: str, new_label: str) -> None:
        """Update key and label of one item in-place."""
        for shape in self._shapes:
            if shape["name"] == old_key:
                shape["name"] = new_key
                shape["label"] = new_label
                break
        if old_key in self._combined_keys:
            self._combined_keys.discard(old_key)
            self._combined_keys.add(new_key)
        if old_key in self._expanded:
            self._expanded[new_key] = self._expanded.pop(old_key)
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item and item.data(QtCore.Qt.UserRole) == old_key:
                self.list_widget.blockSignals(True)
                item.setData(QtCore.Qt.UserRole, new_key)
                item.setText(new_label)
                item.setToolTip(new_label)
                self.list_widget.blockSignals(False)
                break

    # ------------------------------------------------------------------
    # Public API — inline sub-shapes (expand/collapse)
    # ------------------------------------------------------------------

    def mark_combined(self, keys) -> None:
        """Tell the grid which keys have 2+ curves -- only those get the
        ▸/▾ badge drawn on their thumbnail. Called by main_view.py after
        every full load, since curve counts come from the presenter,
        which this widget has no access to."""
        self._combined_keys = set(keys)
        for i, shape in enumerate(self._shapes):
            if shape.get("name") is None:
                continue  # a child placeholder, not a real shape row
            item = self.list_widget.item(i)
            if item is not None:
                item.setIcon(self._render_icon(shape))

    def is_expanded(self, key: str) -> bool:
        return key in self._expanded

    def expanded_keys(self) -> set:
        return set(self._expanded.keys())

    def combined_keys(self) -> set:
        return set(self._combined_keys)

    def set_expanded_curves(self, key: str, curves: list | None) -> None:
        """Insert one child cell per curve right after ``key``'s cell (the
        grid's own wrap-and-reflow does the rest), or (``curves`` empty/
        None) remove them. Always collapses any existing children for
        ``key`` first, so calling this twice in a row never duplicates
        cells.

        Each child gets a placeholder entry in ``self._shapes`` at the
        same index as its QListWidgetItem -- every existing index-based
        method above (``update_shape_color``, ``refresh_shape_data``,
        ``set_thumbnail_size``) assumes
        ``self._shapes[i]`` IS row ``i``, and this is what keeps that
        true without having to teach any of them about curve rows.
        """
        self.collapse(key)
        if not curves or len(curves) < 2:
            return
        row = self._row_of_key(key)
        if row is None:
            return
        # The group's left-to-right chain is [parent, curve0, ..., curveN]
        # -- every cell connects left except the parent, and every cell
        # connects right except the last curve. Set on the parent's own
        # shape dict too, read back by _render_icon the same way as any
        # child's "_group" (see _overlay_group_border's connect_left/
        # connect_right).
        self._shapes[row]["_connect_right"] = True
        children = []
        for i, curve in enumerate(curves):
            label = curve.get("name") or f"Shape {i + 1}"
            cv_json = encode_cv_data([curve])
            color = curve.get("color")
            placeholder = {
                "name": None,
                "label": "",
                "cv_data": cv_json,
                "degree": curve.get("degree", 1),
                "color": encode_color(color) if color else None,
                # Read only by _render_icon, to give this cell the same
                # group border as its (now-expanded) parent.
                "_group": key,
                "_connect_left": True,
                "_connect_right": i < len(curves) - 1,
            }
            item = QtWidgets.QListWidgetItem(self._render_icon(placeholder), label)
            item.setData(CURVE_ROLE, (key, i))
            # No ItemIsEditable/drag/drop -- see OutlinerWidget.
            # set_expanded_curves for the same reasoning.
            item.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
            item.setToolTip(label)
            insert_at = row + 1 + i
            self.list_widget.insertItem(insert_at, item)
            self._shapes.insert(insert_at, placeholder)
            children.append(item)
        self._expanded[key] = children
        self._set_arrow_expanded(key, True)

    def collapse(self, key: str) -> None:
        children = self._expanded.pop(key, None)
        if not children:
            return
        if key in self._highlighted_curves:
            # Cleared directly rather than relying on itemSelectionChanged
            # from the takeItem() below, so _set_arrow_expanded's re-render
            # never draws a highlight for a curve whose row no longer
            # exists.
            del self._highlighted_curves[key]
        for child in children:
            row = self.list_widget.row(child)
            if row >= 0:
                self.list_widget.takeItem(row)
                del self._shapes[row]
        parent_row = self._row_of_key(key)
        if parent_row is not None:
            self._shapes[parent_row].pop("_connect_right", None)
        self._set_arrow_expanded(key, False)

    def collapse_all(self) -> None:
        """Collapse every currently-expanded shape in one batch.

        Reported live: View > Collapse All Sub-shapes read as Maya
        hanging on a library with several shapes expanded at once.
        Each child row's takeItem() below fires its own
        itemSelectionChanged, which main_view.py's outliner<->grid
        mirror (and the preview/color-swatch/Combine-button syncs)
        all listen for -- collapsing N shapes with M curves each meant
        up to N*M full re-syncs in a row, each itself an O(row count)
        scan. Signals are blocked for the whole batch instead, with one
        itemSelectionChanged emitted manually afterward so every
        listener still resyncs to the final, real selection exactly
        once.
        """
        if not self._expanded:
            return
        self.list_widget.blockSignals(True)
        try:
            for key in list(self._expanded.keys()):
                self.collapse(key)
        finally:
            self.list_widget.blockSignals(False)
        self.list_widget.itemSelectionChanged.emit()

    def _row_of_key(self, key: str) -> int | None:
        for row, shape in enumerate(self._shapes):
            if shape.get("name") == key:
                return row
        return None

    def _set_arrow_expanded(self, key: str, expanded: bool) -> None:
        row = self._row_of_key(key)
        if row is None:
            return
        item = self.list_widget.item(row)
        if item is not None:
            item.setIcon(self._render_icon(self._shapes[row]))

    def _set_highlighted_curves(self, mapping: dict) -> None:
        """Change which curve(s) _render_icon draws emphasized in each
        parent's own thumbnail, re-rendering only the parent row(s)
        actually affected -- every key that either lost or gained a
        highlight, never a full repaint. ``mapping`` is parent_key ->
        frozenset of curve indices."""
        old = self._highlighted_curves
        if old == mapping:
            return
        affected = set(old) | set(mapping)
        self._highlighted_curves = mapping
        for key in affected:
            self._refresh_parent_icon(key)

    def _refresh_parent_icon(self, key: str) -> None:
        row = self._row_of_key(key)
        if row is None:
            return
        item = self.list_widget.item(row)
        if item is not None:
            item.setIcon(self._render_icon(self._shapes[row]))

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def _on_curve_selection_changed(self) -> None:
        """Selecting curve row(s) highlights them in their parent's own
        thumbnail (see _set_highlighted_curves); selecting anything else
        -- another shape, or nothing at all -- clears it. Every selected
        curve row is grouped under its own parent key, so ctrl+click-
        selecting several sub-shape rows of the same combined control
        highlights all of them here too, matching the outliner's
        rotatable preview instead of showing only the last one clicked."""
        mapping: dict[str, set] = {}
        for item in self.list_widget.selectedItems():
            curve = item.data(CURVE_ROLE)
            if curve is not None:
                mapping.setdefault(curve[0], set()).add(curve[1])
        self._set_highlighted_curves({k: frozenset(v) for k, v in mapping.items()})

    def _on_item_double_clicked(self, item) -> None:
        """Double-click fires Replace Control, not rename."""
        self.apply_requested.emit()

    # _on_rename_action — inherited from BaseShapeList.

    def _on_item_renamed(self, item) -> None:
        """Emit rename signal when the user finishes editing a label."""
        old_key = item.data(QtCore.Qt.UserRole)
        new_label = item.text().strip()
        if not new_label:
            # Revert to old label
            row = self.list_widget.row(item)
            if 0 <= row < len(self._shapes):
                item.setText(self._shapes[row]["label"])
            return
        # Check if it actually changed
        row = self.list_widget.row(item)
        if 0 <= row < len(self._shapes) and self._shapes[row]["label"] == new_label:
            return
        self.shape_renamed.emit(old_key, new_label)

    def _on_size_changed(self, value: int) -> None:
        self.set_thumbnail_size(value)

    def set_thumbnail_size(self, value: int) -> None:
        """Re-render every thumbnail at the size step selected by *value*
        (an index into ``IMAGE_SIZES``). Public counterpart of the
        ``size_slider`` signal handler, for callers that need to re-apply
        the current size explicitly (e.g. restoring saved settings)."""
        self._size = IMAGE_SIZES[value]
        self.list_widget.setIconSize(QtCore.QSize(self._size, self._size))
        self.list_widget.setGridSize(self._grid_size())
        for i, shape in enumerate(self._shapes):
            item = self.list_widget.item(i)
            if item is None:
                continue
            item.setIcon(self._render_icon(shape))

    def _on_item_changed(self, current, _previous) -> None:
        if current:
            self.shape_selected.emit(current.data(QtCore.Qt.UserRole))

    # _show_context_menu — inherited from BaseShapeList.

    def _current_color_pick_shape(self):
        """Return (shape_name, initial_rgb) for the context-menu item."""
        item = getattr(self, "_context_item", None)
        if item is None:
            return None, None
        shape_name = item.data(QtCore.Qt.UserRole)
        initial = (1.0, 1.0, 0.0)
        for shape in self._shapes:
            if shape["name"] == shape_name and shape.get("color"):
                decoded = decode_color(shape["color"])
                if decoded:
                    initial = decoded
                break
        return shape_name, initial

    def _on_compact_color_pick(self) -> None:
        """Open the compact HSV color picker."""
        from control_me.views.widgets import _CompactColorDialog
        shape_name, initial = self._current_color_pick_shape()
        if shape_name is None:
            return
        dlg = _CompactColorDialog(initial_rgb=initial, parent=self)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        rgb = dlg.result_rgb()
        self.update_shape_color(shape_name, rgb)
        self.color_picked.emit(shape_name, rgb)


# ------------------------------------------------------------------
# Thumbnail renderer (pure Qt, no Maya)
# ------------------------------------------------------------------

def _generate_circle_points(segments: int = 32) -> list:
    """Generate 3D points for a unit circle in the XZ plane (Y=0).

    This matches Maya's ``cmds.circle(normal=(0,1,0))`` so the
    projection system can render it from any view angle.
    """
    pts = []
    for i in range(segments + 1):
        angle = 2 * math.pi * i / segments
        pts.append([math.cos(angle), 0.0, math.sin(angle)])
    return pts


def _project_points(points: list, size: int, projection: str = "Perspective",
                    rotation: tuple | None = None) -> list:
    """Project 3D CV points onto 2D canvas using the given projection.

    ``rotation`` -- a ``(pitch, yaw)`` pair in degrees, the angle chosen in
    the preview -- takes over from ``projection`` when given.

    Returns list of (px, py) pixel coords fitted to [padding, size-padding].
    """
    if not points:
        return []

    padding = size * 0.15

    proj_fn = PROJECTIONS.get(projection)
    if rotation is not None:
        pts2d = _rotate_project(points, rotation[0], rotation[1])
    elif proj_fn is None:
        # Isometric projection
        pts2d = _isometric_project(points)
    else:
        pts2d = [proj_fn(p) for p in points]
    xs = [p[0] for p in pts2d]
    ys = [p[1] for p in pts2d]

    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    x_span = max_x - min_x
    y_span = max_y - min_y
    span = max(x_span, y_span) or 1.0
    draw_area = size - 2 * padding

    # Center the shape when one axis is shorter than the other
    x_offset = (span - x_span) / 2
    y_offset = (span - y_span) / 2

    result = []
    for x, y in pts2d:
        px = padding + ((x - min_x + x_offset) / span) * draw_area
        py = padding + ((max_y + y_offset - y) / span) * draw_area  # flip Y
        result.append((px, py))
    return result


def _render_shape_preview(
    cv_data: list | dict | None, degree: int, size: int,
    projection: str = "Perspective",
    color: tuple | None = None,
    highlight_indices: frozenset | None = None,
    rotation: tuple | None = None,
) -> QtGui.QPixmap:
    """Draw a 2D thumbnail of a shape using QPainter.

    Args:
        cv_data: Either a flat list of [x,y,z] CV positions (old format),
                 a v2 multi-shape dict, or None (draws a circle fallback).
        degree:  Curve degree for single-shape fallback.
        size:    Pixel size of the output pixmap.
        projection: Name of the 2D projection to use.
        highlight_indices: For a v2 (multi-curve) shape, the indices of
            the curves to draw at full strength and slightly thicker
            while every other curve is dimmed to a third of its normal
            alpha -- used by the grid to show, when selected, where a
            curve sits inside its combined parent's own preview (see
            ImageView._set_highlighted_curves). None or empty (the
            default, and the only option for anything but a v2 shape)
            draws every curve at its normal strength, unchanged from
            before this existed.
    """
    pixmap = QtGui.QPixmap(size, size)
    # Transparent rather than a flat colour: the thumbnail then sits on
    # whatever is behind it — the panel, the hover tint, the selection
    # highlight — instead of punching a grey tile through all three.
    pixmap.fill(QtCore.Qt.transparent)

    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)

    def _qcolor(rgb: tuple | None) -> QtGui.QColor:
        if rgb:
            r, g, b = [int(c * 255) for c in rgb]
            return QtGui.QColor(r, g, b)
        return QtGui.QColor(200, 200, 200)

    pen = QtGui.QPen(_qcolor(color))
    pen.setWidth(max(1, size // 48))
    painter.setPen(pen)

    # Detect format and build a list of (cv_list, form, curve_color)
    # tuples. form: 0 = open, 1 = closed, 2 = periodic (also closed
    # visually). curve_color is only ever set on a v2 curve with its own
    # per-curve override (see combine_shapes in shape_service.py) --
    # None everywhere else, meaning "use this shape's own overall color".
    if cv_data is None:
        # Circle fallback — always visually closed.
        shapes_to_draw = [(_generate_circle_points(), 1, None)]
    else:
        shapes_to_draw = [
            (c["cv_positions"], c["form"], c.get("color"))
            for c in shape_curves(cv_data, degree)
        ]

    # Project all shapes together so they share the same normalisation.
    all_points = [p for cv_list, _form, _color in shapes_to_draw for p in cv_list]
    shape_info = [(len(cv_list), form, curve_color) for cv_list, form, curve_color in shapes_to_draw]
    all_pts_2d = _project_points(all_points, size, projection, rotation)

    idx = 0
    for curve_i, (count, form, curve_color) in enumerate(shape_info):
        pts = all_pts_2d[idx:idx + count]
        idx += count
        if len(pts) < 2:
            continue
        path = QtGui.QPainterPath()
        path.moveTo(*pts[0])
        for pt in pts[1:]:
            path.lineTo(*pt)
        # form 1 (closed) has no duplicate CV at the seam -- closeSubpath
        # is what draws that last edge at all. form 2 (periodic) is the
        # opposite: Maya's own periodic CV list already repeats its
        # first `degree` CVs at the end (see shape_data.py's
        # _DEFAULT_CIRCLE_CURVE comment), so the path is ALREADY closed
        # by the time drawing reaches them. Calling closeSubpath() too
        # then draws one more edge back from that duplicate to CV 0 --
        # a short spurious chord slicing across the real arc there,
        # reported live as a captured circle rendering "casi un
        # circulo... con un corte" in the grid despite looking correct
        # once dropped back into the scene (Maya's own NURBS evaluator
        # never draws this straight-line-only approximation at all).
        if form == 1:
            path.closeSubpath()

        if not highlight_indices:
            if curve_color:
                curve_pen = QtGui.QPen(_qcolor(curve_color))
                curve_pen.setWidth(pen.width())
                painter.setPen(curve_pen)
                painter.drawPath(path)
                painter.setPen(pen)
            else:
                painter.drawPath(path)
            continue

        draw_color = _qcolor(curve_color) if curve_color else pen.color()
        draw_pen = QtGui.QPen(draw_color)
        if curve_i in highlight_indices:
            draw_pen.setWidth(pen.width() + 1)
        else:
            dimmed = QtGui.QColor(draw_color)
            dimmed.setAlpha(round(dimmed.alpha() * 0.35))
            draw_pen.setColor(dimmed)
            draw_pen.setWidth(pen.width())
        painter.setPen(draw_pen)
        painter.drawPath(path)

    painter.end()
    return pixmap
