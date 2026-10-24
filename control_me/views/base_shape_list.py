"""Shared list-widget behavior for OutlinerWidget and ImageView.

Both widgets show one shape per ``QListWidgetItem`` with the shape key
stored in ``Qt.UserRole``, and both open a right-click context menu whose
Rename action starts inline editing. This mixin factors out that common
selection/rename/context-menu plumbing; menu *construction* stays in each
widget since the two menus differ (ImageView adds a Color... action).

Curve (sub-shape) rows -- inserted by ``set_expanded_curves`` when a
combined shape is expanded inline -- are the one thing every widget must
keep out of the shape-key machinery above. A curve row's ``Qt.UserRole``
is left unset (``None``) on purpose: ``selected_key(s)``, the Combine
count check below, the drag-reorder ``dropEvent`` (groups_view.py) and
the grid's drag-out (images_view.py) all already filter on a truthy
``Qt.UserRole`` for unrelated reasons, so a curve row is invisible to all
of them for free, with no changes needed there. Its own identity lives in
``CURVE_ROLE`` instead, read only by ``_show_context_menu`` below.
"""

from __future__ import annotations

from typing import Any

from control_me.compat import QtCore, QtGui, QtWidgets

# A curve (sub-shape) row's own data role, separate from Qt.UserRole --
# see BaseShapeList's module docstring section on curve rows below. Holds
# (parent_key, curve_index) only on rows inserted by set_expanded_curves();
# every other row leaves this role unset.
CURVE_ROLE = QtCore.Qt.UserRole + 1

# Side of the square icon glyph_icon() renders -- shared by the paint
# code and by whoever hit-tests a click against that same area (see
# groups_view.py's _ReorderableList._is_arrow_hit).
GLYPH_ZONE = 16


def glyph_icon(glyph: str) -> "QtGui.QIcon":
    """Render a small ▸/▾ expand arrow (or nothing, for "") as a QIcon.

    An earlier version of the outliner's expand arrow used a real
    embedded QToolButton/QLabel per row (via setItemWidget) instead of
    this. Confirmed live, in Maya, that it produced a real -- not just a
    screenshot artifact -- doubled/ghosted row text on screen, cause
    never fully pinned down (isolating the widget on its own rendered
    clean; blanking the item's own DisplayRole text didn't fix it
    either). A plain icon is what the grid (images_view.py) already
    uses for its own combined-shape badge with no such issue, and it
    leaves item.text() completely untouched -- inline rename can't
    accidentally end up editing a glyph character this way, either.

    Drawn as a polygon, not the "▸"/"▾" text characters themselves --
    confirmed live that those render blocky/jagged at this pixel size
    (font hinting breaks down well before a normal text size), while a
    plain triangle stays crisp at any size. Matches images_view.py's own
    _overlay_arrow, which had the identical problem.
    """
    pixmap = QtGui.QPixmap(GLYPH_ZONE, GLYPH_ZONE)
    pixmap.fill(QtCore.Qt.transparent)
    if glyph in ("▸", "▾"):
        painter = QtGui.QPainter(pixmap)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(QtCore.Qt.NoPen)
        painter.setBrush(QtGui.QColor(190, 190, 190))
        cx, cy, r = GLYPH_ZONE / 2, GLYPH_ZONE / 2, 3.5
        if glyph == "▾":
            points = [QtCore.QPointF(cx - r, cy - r * 0.6),
                      QtCore.QPointF(cx + r, cy - r * 0.6),
                      QtCore.QPointF(cx, cy + r * 0.8)]
        else:
            points = [QtCore.QPointF(cx - r * 0.6, cy - r),
                      QtCore.QPointF(cx - r * 0.6, cy + r),
                      QtCore.QPointF(cx + r * 0.8, cy)]
        painter.drawPolygon(QtGui.QPolygonF(points))
        painter.end()
    return QtGui.QIcon(pixmap)


class InlineRenameDelegate(QtWidgets.QStyledItemDelegate):
    """Size the inline rename editor to the name, not to Qt's label strip.

    Qt's default editor takes the height of one line of text with no room
    for its own frame, so the frame cuts the text (measured in Maya: a
    15 px editor for a 15 px font). In the grid it also grows to the right
    only, off-centre and out of the panel near its edge; in the outliner it
    starts after the expand arrow and leaves a long name no room.

    Here the editor is one line of text plus padding tall, centred on the
    row's label line. In the grid it is centred under the thumbnail and at
    least as wide as the cell, widening to fit the name; in the outliner it
    spans the row, moving left over the arrow when the name needs it.
    Either way it stays inside the visible area.
    """

    _PAD_X = 8
    _PAD_Y = 6

    def updateEditorGeometry(self, editor, option, index):  # noqa: N802 -- Qt override
        super().updateEditorGeometry(editor, option, index)
        view = self.parent()
        if not isinstance(view, QtWidgets.QListView):
            return
        metrics = editor.fontMetrics()
        text = str(index.data(QtCore.Qt.EditRole) or "")
        needed = metrics.horizontalAdvance(text) + self._PAD_X * 2
        height = max(editor.height(), metrics.height() + self._PAD_Y)
        available = view.viewport().width()
        cell = option.rect
        default = editor.geometry()

        if view.viewMode() == QtWidgets.QListView.IconMode:
            width = min(max(cell.width(), needed), available)
            left = cell.center().x() - width // 2
            # Keep the label line's own centre: the bottom strip of the cell.
            top = default.center().y() - height // 2
        else:
            right = available
            left = default.left()
            if right - left < needed:
                left = max(0, right - needed)
            width = right - left
            top = cell.center().y() - height // 2
        left = max(0, min(left, available - width))
        editor.setGeometry(QtCore.QRect(left, top, width, height))


class BaseShapeList:
    """Mixin requiring ``self.list_widget`` and ``self.context_menu``.

    Include alongside a ``QtWidgets.QWidget`` subclass; does not call
    ``super().__init__()`` itself so it stays a plain mixin.
    """

    # Declared (not assigned) so mypy knows every including class provides
    # these — ``Any`` because ``control_me.compat`` swaps in a headless test stub
    # for the real PySide2/6 widget types.
    list_widget: Any
    context_menu: Any
    combine_action: Any
    join_action: Any
    combined_keys: Any  # () -> set of keys currently shown as combined
    sub_shapes_menu: Any
    shape_renamed: Any  # Signal(str, str) -- emits (old_key, new_label)
    combine_requested: Any  # Signal(list) -- emits the selected keys to combine
    join_requested: Any  # Signal(list) -- emits the selected keys to join
    context_menu_about_to_show: Any  # Signal() -- fired right before exec_
    expand_toggle_requested: Any  # Signal(str) -- arrow clicked for this key
    curve_context_menu_requested: Any  # Signal(list, QtCore.QPoint) -- list of (parent_key, curve_index)

    def selected_key(self) -> str | None:
        """Return the shape key for the currently selected item."""
        item = self.list_widget.currentItem()
        return item.data(QtCore.Qt.UserRole) if item else None

    def selected_keys(self) -> list:
        """Return all selected shape keys."""
        return [item.data(QtCore.Qt.UserRole)
                for item in self.list_widget.selectedItems()
                if item.data(QtCore.Qt.UserRole)]

    def _on_rename_action(self) -> None:
        """Rename the current selection.

        A single selected shape gets Qt's normal inline text editing. With
        several selected, inline editing has nothing sensible to do (Qt
        can only open one editor at a time), and setting every one of them
        to the exact literal text typed would silently collide them all
        into the same name — reported by hand as "I type one name and
        every selected control changes to that same name." Prompt once for
        a base name instead and number each shape from it (Name 1, Name 2,
        ...), matching the naming Duplicate already uses.
        """
        keys = self.selected_keys()
        if len(keys) <= 1:
            item = getattr(self, "_context_item", None)
            if item:
                self.list_widget.editItem(item)
            return

        base, ok = QtWidgets.QInputDialog.getText(
            self.list_widget, "Rename Shapes", "New base name:"
        )
        base = base.strip()
        if not ok or not base:
            return
        for i, key in enumerate(keys, start=1):
            self.shape_renamed.emit(key, f"{base} {i}")

    def _on_combine_action(self) -> None:
        """Combine every currently selected shape into one new shape."""
        keys = self.selected_keys()
        if len(keys) >= 2:
            self.combine_requested.emit(keys)

    def _on_join_action(self) -> None:
        """Weld every currently selected shape's geometry into one curve."""
        keys = self.selected_keys()
        if keys:
            self.join_requested.emit(keys)

    def _guard_multi_selection(self) -> None:
        """Stop a right-click from collapsing an existing multi-selection.

        Qt's default is to treat a right-press like a left one: clicking an
        item that is not already selected selects just it. So picking two
        shapes and then right-clicking anywhere else in the list threw the
        pair away *before* the menu opened, and Combine came up greyed out
        with no sign of why -- reported as "with 2 selected it acts like
        only one is".

        Only intercepted while 2+ are selected, which is the only case
        that loses anything. With one or none, the normal
        click-to-select-then-menu behaviour is what people expect and is
        left alone. Call once, from the including widget's
        ``create_connections``.
        """
        self.list_widget.viewport().installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:
        if (
            obj is self.list_widget.viewport()
            and event.type() == QtCore.QEvent.MouseButtonPress
            and event.button() == QtCore.Qt.RightButton
            and len(self.list_widget.selectedItems()) > 1
        ):
            # Swallow only the press. The context-menu event is separate
            # (Qt synthesises it from the release on Windows), so the menu
            # still opens -- over the selection the user actually made.
            return True
        return super().eventFilter(obj, event)  # type: ignore[misc]  # mixin: the QWidget comes later in the MRO

    def _show_context_menu(self, pos) -> None:
        item = self.list_widget.itemAt(pos)
        curve = item.data(CURVE_ROLE) if item else None
        if curve is not None:
            # A curve row's own menu is a different, ad-hoc one (built by
            # main_view.py, which owns the presenter calls it needs) --
            # never the shape-level context_menu, and _context_item stays
            # untouched so a curve right-click can't hijack the next
            # Rename action meant for a real shape.
            #
            # Collect every OTHER curve row currently selected too (not
            # just the one clicked) -- Qt's ExtendedSelection already lets
            # several be picked with ctrl/shift-click, and _guard_multi_
            # selection above already keeps that selection intact through
            # the right-click. Without this, Rename/Color/Reset Color/
            # Remove silently only ever touched the single row the click
            # landed on, reported as "I select several and only one
            # changes". Falls back to just the clicked row when it isn't
            # part of the current selection (a right-click on an
            # unselected row replaces the selection with just that row,
            # same as the shape-level menu below).
            curves = [
                it.data(CURVE_ROLE)
                for it in self.list_widget.selectedItems()
                if it.data(CURVE_ROLE) is not None
            ]
            if curve not in curves:
                curves = [curve]
            self.curve_context_menu_requested.emit(
                curves, self.list_widget.mapToGlobal(pos)
            )
            return
        self._context_item = item
        # Combine/Join only make sense with 2+ shapes selected -- set right
        # before opening rather than kept in sync continuously, since
        # selection can change between menu opens with no signal this
        # mixin needs to listen for otherwise.
        keys = self.selected_keys()
        self.combine_action.setEnabled(len(keys) >= 2)
        # Join also works on ONE combined shape: it welds that shape's own
        # curves into a new shape (e.g. a control captured per mesh edge).
        # HIDDEN, not greyed out, when there is nothing to join (a single
        # plain control): a permanently disabled "Join Shapes" under a lone
        # base control read as clutter, and implied it could work there
        # (requested live).
        self.join_action.setVisible(
            len(keys) >= 2 or (len(keys) == 1 and keys[0] in self.combined_keys())
        )
        # Sub-shapes' content depends on the selected shape's own curve
        # data, which this mixin has no access to (no presenter/service
        # reference) -- main_view.py owns rebuilding it, listening for this
        # signal the same way it already owns the outliner's Color... menu.
        self.context_menu_about_to_show.emit()
        self.context_menu.exec_(self.list_widget.mapToGlobal(pos))
