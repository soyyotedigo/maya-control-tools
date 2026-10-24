"""
Left panel — shape outliner with search and context menu.
"""
from __future__ import annotations

from control_me.compat import QAction, QtCore, QtWidgets
from control_me.model.search import search_shapes
from control_me.views.base_shape_list import (
    CURVE_ROLE,
    GLYPH_ZONE,
    BaseShapeList,
    InlineRenameDelegate,
    glyph_icon,
)
from control_me.views.preview_view import ShapePreviewWidget


class _ReorderableList(QtWidgets.QListWidget):
    """QListWidget that reports the full item order after a drag reorder.

    Only used here, not by ImageView's own list: that one drives a manual
    drag out to the Maya viewport (see images_view.py's _DraggableList)
    and leaves dragEnabled off specifically to keep Qt's built-in drag
    machinery out of the way of that. This list has no competing drag
    behavior of its own, so Qt's InternalMove handling can be used
    directly with nothing to conflict.
    """

    reordered = QtCore.Signal(list)  # emits every shape key in its new order

    def __init__(self, parent=None):
        super().__init__(parent)
        self._owner = None  # set by OutlinerWidget right after construction

    def set_owner(self, owner) -> None:
        """``owner`` is the OutlinerWidget, for the one thing below it
        alone knows: which keys are combined."""
        self._owner = owner

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton and self._owner is not None:
            item = self.itemAt(event.pos())
            if item is not None and self._is_arrow_hit(item, event.pos()):
                # Consumed here, not delegated to super(): a click on the
                # glyph toggles expand/collapse only, touching neither
                # selection nor drag.
                self._owner.expand_toggle_requested.emit(item.data(QtCore.Qt.UserRole))
                return
        super().mousePressEvent(event)

    def _is_arrow_hit(self, item, pos) -> bool:
        if item.data(CURVE_ROLE) is not None:
            return False
        key = item.data(QtCore.Qt.UserRole)
        if key not in self._owner.combined_keys():
            return False
        rect = self.visualItemRect(item)
        return QtCore.QRect(rect.left(), rect.top(), GLYPH_ZONE, rect.height()).contains(pos)

    def dropEvent(self, event):
        super().dropEvent(event)
        keys = [
            self.item(i).data(QtCore.Qt.UserRole)
            for i in range(self.count())
            if self.item(i).data(QtCore.Qt.UserRole)
        ]
        self.reordered.emit(keys)


class OutlinerWidget(BaseShapeList, QtWidgets.QWidget):
    """Browseable list of control shape names with live search."""

    shape_selected = QtCore.Signal(str)      # emits shape label on single click
    shape_renamed = QtCore.Signal(str, str)  # emits (old_key, new_label)
    combine_requested = QtCore.Signal(list)  # emits the selected keys to combine
    join_requested = QtCore.Signal(list)     # emits the selected keys to join
    apply_requested = QtCore.Signal()        # double-click → Replace Control
    search_changed = QtCore.Signal(str)      # text changed → filter image grid
    order_changed = QtCore.Signal(list)      # drag reorder -> full new key order
    context_menu_about_to_show = QtCore.Signal()  # right before the menu opens
    expand_toggle_requested = QtCore.Signal(str)  # arrow clicked for this key
    curve_context_menu_requested = QtCore.Signal(list, QtCore.QPoint)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._all_items = []
        # Keys with 2+ curves (set by main_view.py via mark_combined) --
        # only these rows get the interactive ▸/▾ icon. Kept here, not
        # recomputed per rebuild, so _refresh() can reapply icons without
        # needing the presenter access only main_view.py has.
        self._combined_keys: set = set()
        # key -> the temporary child QListWidgetItems currently shown
        # beneath it. Absence from this dict IS "collapsed" -- there is no
        # separate boolean, so a stale entry would misreport is_expanded.
        self._expanded: dict = {}

        self.create_widgets()
        self.create_actions()
        self.create_layout()
        self.create_connections()

    def create_actions(self):
        self.replace_action = QAction("Replace Control", self)
        self.rename_action = QAction("Rename", self)
        # Color... has no dialog logic of its own here -- unlike ImageView,
        # this list carries no shape dicts to seed a picker's initial color
        # from, so main_view owns the handler (fetching the current color
        # from the presenter) and connects straight to this action.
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
        self.context_menu = QtWidgets.QMenu(self)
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

    def create_widgets(self):
        self.search_line = QtWidgets.QLineEdit()
        self.search_line.setPlaceholderText("Search...")
        self.search_line.setClearButtonEnabled(True)

        # Rotatable wireframe of the selected shape -- main_view feeds it
        # (see its _update_preview) since it needs the full shape dict
        # (cv_data/degree/color) from the presenter, which this widget
        # never holds; this list only ever carries {key: label}.
        self.preview = ShapePreviewWidget()

        self.list_widget = _ReorderableList()
        self.list_widget.set_owner(self)
        self.list_widget.setItemDelegate(InlineRenameDelegate(self.list_widget))
        self.list_widget.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.list_widget.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        # Rename is context-menu only; double-click fires Replace Control.
        self.list_widget.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        # Drag-to-reorder. Turned off again while a search filter is active
        # (_on_search_changed / _reset) -- the visible rows are then a
        # subset of the library, and dragging within that subset doesn't
        # correspond to a meaningful position in the full, unfiltered order.
        self.list_widget.setDragDropMode(QtWidgets.QAbstractItemView.InternalMove)

    def create_layout(self):
        search_row = QtWidgets.QHBoxLayout()
        search_row.setSpacing(4)
        search_row.addWidget(self.search_line)

        # Kept as an attribute (not a local) so the Settings dialog's
        # "Search bar" toggle can hide the search box and the list
        # together -- they're one visual unit, not two independent panels.
        self.search_frame = QtWidgets.QFrame()
        self.search_frame.setFrameShape(QtWidgets.QFrame.StyledPanel)
        inner = QtWidgets.QVBoxLayout(self.search_frame)
        inner.setContentsMargins(2, 2, 2, 2)
        inner.addLayout(search_row)
        inner.addWidget(self.list_widget)

        # Preview sits OUTSIDE the bordered frame, as its own sibling, not
        # nested inside it alongside search+list: the frame's own margin
        # and 1px StyledPanel border added a few px below whatever sits
        # last inside it, so the preview's bottom landed a handful of px
        # above where Control Settings' own top sits in right_pane --
        # that widget is a plain, unwrapped sibling of image_view with no
        # such border to absorb into.
        #
        # A QSplitter, not a plain addWidget pair: lets a viewer drag the
        # boundary up to grow the preview taller (shrinking the list) --
        # requested live. setChildrenCollapsible(False) keeps a drag from
        # hiding either pane entirely; the list's stretch factor means
        # widening THIS column (not just this splitter) grows the list,
        # not the preview. Starts at the preview's own default height
        # (matching Control Settings at first launch) and the list taking
        # whatever's left, but a viewer's drag wins after that -- nothing
        # re-clamps it back on resize or reselect.
        self.preview_splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.preview_splitter.setChildrenCollapsible(False)
        self.preview_splitter.addWidget(self.search_frame)
        self.preview_splitter.addWidget(self.preview)
        self.preview_splitter.setStretchFactor(0, 1)
        self.preview_splitter.setStretchFactor(1, 0)
        self.preview_splitter.setSizes([10_000, ShapePreviewWidget.DEFAULT_HEIGHT])

        main = QtWidgets.QVBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 0)
        main.addWidget(self.preview_splitter)

    def create_connections(self):
        self.search_line.textChanged.connect(self._on_search_changed)
        self.list_widget.currentTextChanged.connect(self.shape_selected)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.list_widget.itemChanged.connect(self._on_item_renamed)
        self.list_widget.customContextMenuRequested.connect(self._show_context_menu)
        self._guard_multi_selection()
        self.list_widget.reordered.connect(self._on_reordered)
        self.rename_action.triggered.connect(self._on_rename_action)
        self.combine_action.triggered.connect(self._on_combine_action)
        self.join_action.triggered.connect(self._on_join_action)

    # ------------------------------------------------------------------
    # Public API — full load
    # ------------------------------------------------------------------

    def populate(self, shape_labels: dict) -> None:
        """Load {key: label} mapping into the list."""
        self._all_items = list(shape_labels.items())
        self._refresh(self._all_items)

    # selected_key / selected_keys — inherited from BaseShapeList.

    # ------------------------------------------------------------------
    # Public API — inline sub-shapes (expand/collapse)
    # ------------------------------------------------------------------

    def mark_combined(self, keys) -> None:
        """Tell the list which keys have 2+ curves -- those rows get an
        interactive ▸/▾ icon; every other row gets an empty icon in the
        same slot (see ``glyph_icon``'s docstring for why an icon, not an
        embedded widget). A blank icon still reserves the same 16px, so
        every name still starts at the same x, but nothing draws for a
        row that can't expand -- no dot standing in for "nothing to see
        here." Called by main_view.py after every full load, since curve
        counts come from the presenter, which this widget has no access
        to.
        """
        self._combined_keys = set(keys)
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item is None or item.data(CURVE_ROLE) is not None:
                continue
            key = item.data(QtCore.Qt.UserRole)
            self._set_row_icon(item, key)

    def is_expanded(self, key: str) -> bool:
        return key in self._expanded

    def expanded_keys(self) -> set:
        return set(self._expanded.keys())

    def combined_keys(self) -> set:
        return set(self._combined_keys)

    def set_expanded_curves(self, key: str, curves: list | None) -> None:
        """Insert one child row per curve right after ``key``'s row, or
        (``curves`` empty/None) remove them. Always collapses any existing
        children for ``key`` first, so calling this twice in a row (e.g.
        re-expanding after a rebuild) never duplicates rows."""
        self.collapse(key)
        if not curves or len(curves) < 2:
            return
        row = self._row_of_key(key)
        if row is None:
            return
        children = []
        for i, curve in enumerate(curves):
            label = curve.get("name") or f"Shape {i + 1}"
            child = QtWidgets.QListWidgetItem("    " + label)
            child.setData(CURVE_ROLE, (key, i))
            # No ItemIsEditable/ItemIsDragEnabled/ItemIsDropEnabled -- a
            # curve row has no inline rename of its own (see the ad-hoc
            # menu main_view.py opens instead) and must never become a
            # drag source/target, or it could end up reordered away from
            # its parent.
            child.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
            self.list_widget.insertItem(row + 1 + i, child)
            children.append(child)
        self._expanded[key] = children
        self._set_row_icon(self.list_widget.item(row), key)

    def collapse(self, key: str) -> None:
        children = self._expanded.pop(key, None)
        if not children:
            return
        for child in children:
            row = self.list_widget.row(child)
            if row >= 0:
                self.list_widget.takeItem(row)
        row = self._row_of_key(key)
        if row is not None:
            self._set_row_icon(self.list_widget.item(row), key)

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
        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            if item.data(CURVE_ROLE) is None and item.data(QtCore.Qt.UserRole) == key:
                return row
        return None

    def _set_row_icon(self, item, key: str) -> None:
        # Option B from the design mockup: a plain (single-curve) row
        # gets an empty icon -- same reserved 16px slot, so names still
        # line up, but nothing draws there. Only a combined shape gets
        # an actual glyph; there's nothing to click or notice otherwise.
        if key in self._combined_keys:
            glyph = "▾" if key in self._expanded else "▸"
        else:
            glyph = ""
        item.setIcon(glyph_icon(glyph))

    # ------------------------------------------------------------------
    # Public API — granular updates
    # ------------------------------------------------------------------

    def add_shape_item(
        self, key: str, label: str, after_key: str | None = None, select: bool = False
    ) -> None:
        """Insert one shape without rebuilding the full list.

        Appended at the end by default. Pass ``after_key`` to place it
        right after that shape instead — see ``ImageView.add_shape_item``
        for why (duplicating a shape puts the copy at the end otherwise,
        instead of next to the shape it came from).

        ``select`` scrolls to and selects the new row -- see
        ``ImageView.add_shape_item`` for why. A no-op if the current search
        filters the new shape out; there is no row to scroll to yet.
        """
        insert_at = len(self._all_items)
        if after_key is not None:
            for i, (existing_key, _label) in enumerate(self._all_items):
                if existing_key == after_key:
                    insert_at = i + 1
                    break
        self._all_items.insert(insert_at, (key, label))

        query = self.search_line.text()
        if not query or query.lower() in label.lower():
            item = QtWidgets.QListWidgetItem(label)
            item.setData(QtCore.Qt.UserRole, key)
            item.setFlags(item.flags() | QtCore.Qt.ItemIsEditable)
            # The row in the (possibly filtered) list_widget is not the
            # same index as insert_at in the unfiltered _all_items, so the
            # matching row has to be found by key rather than reused.
            row = self._row_of_key_before(after_key) if after_key is not None else None
            if row is None:
                self.list_widget.addItem(item)
            else:
                self.list_widget.insertItem(row + 1, item)
            # A new shape is never combined yet -- blank icon, same as
            # every other single-curve row (see _set_row_icon).
            self._set_row_icon(item, key)

            if select:
                self.list_widget.clearSelection()
                self.list_widget.setCurrentItem(item)
                self.list_widget.scrollToItem(item, QtWidgets.QAbstractItemView.PositionAtCenter)

    def _row_of_key_before(self, after_key: str) -> int | None:
        """Row index of ``after_key`` in the current (filtered) list_widget."""
        for row in range(self.list_widget.count()):
            if self.list_widget.item(row).data(QtCore.Qt.UserRole) == after_key:
                return row
        return None

    def remove_shape_items(self, keys: list) -> None:
        """Remove shapes by key without rebuilding the full list."""
        key_set = set(keys)
        # Defensive: main_view.py collapses the specific key it's about to
        # remove before calling this, but collapsing here too means a
        # removal from any other caller can never leave orphaned child
        # rows pointing at a key that no longer exists.
        for key in key_set:
            self.collapse(key)
        self._combined_keys -= key_set
        self._all_items = [(k, lbl) for k, lbl in self._all_items if k not in key_set]
        for i in range(self.list_widget.count() - 1, -1, -1):
            item = self.list_widget.item(i)
            if item and item.data(QtCore.Qt.UserRole) in key_set:
                self.list_widget.takeItem(i)

    def rename_shape_item(self, old_key: str, new_key: str, new_label: str) -> None:
        """Update key and label of one item in-place."""
        self._all_items = [
            (new_key, new_label) if k == old_key else (k, lbl)
            for k, lbl in self._all_items
        ]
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
                self.list_widget.blockSignals(False)
                self._set_row_icon(item, new_key)
                break

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _on_search_changed(self, text: str) -> None:
        labels = [lbl for _, lbl in self._all_items]
        filtered = set(search_shapes(labels, text))
        matched = [(k, lbl) for k, lbl in self._all_items if lbl in filtered]
        self._refresh(matched)
        self._set_reorder_enabled(not text)
        self.search_changed.emit(text)

    def _reset(self) -> None:
        self.search_line.clear()
        self._refresh(self._all_items)
        self._set_reorder_enabled(True)

    def _set_reorder_enabled(self, enabled: bool) -> None:
        self.list_widget.setDragDropMode(
            QtWidgets.QAbstractItemView.InternalMove if enabled
            else QtWidgets.QAbstractItemView.NoDragDrop
        )

    def _on_reordered(self, ordered_keys: list) -> None:
        """A drag reorder in the list itself just happened.

        Only reachable when no search filter is active (drag-to-reorder is
        turned off otherwise), so ordered_keys is the complete library.
        """
        # A dragged-away parent row would otherwise leave its children
        # sitting wherever the drop landed, no longer right below it --
        # simplest correct behaviour is to not try to carry them along.
        self.collapse_all()
        by_key = dict(self._all_items)
        self._all_items = [(key, by_key[key]) for key in ordered_keys if key in by_key]
        self.order_changed.emit(ordered_keys)

    def _refresh(self, items: list) -> None:
        # A full rebuild (populate/search) tears down every QListWidgetItem,
        # so the child items _expanded holds are about to be destroyed --
        # snapshot which keys were expanded, rebuild, then re-request
        # expansion (via the same signal a real arrow click uses) for
        # whichever of those keys are still present. main_view.py owns the
        # actual curve data, so it has to be the one to answer that
        # request; this widget just remembers to ask again.
        expanded_before = set(self._expanded.keys())
        self._expanded = {}
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for key, label in items:
            item = QtWidgets.QListWidgetItem(label)
            item.setData(QtCore.Qt.UserRole, key)
            item.setFlags(item.flags() | QtCore.Qt.ItemIsEditable)
            self.list_widget.addItem(item)
            self._set_row_icon(item, key)
        self.list_widget.blockSignals(False)
        present = {key for key, _ in items}
        for key in expanded_before:
            if key in present:
                self.expand_toggle_requested.emit(key)

    def _on_item_double_clicked(self, item) -> None:
        self.apply_requested.emit()

    # _on_rename_action — inherited from BaseShapeList.

    def _on_item_renamed(self, item) -> None:
        old_key = item.data(QtCore.Qt.UserRole)
        new_label = item.text().strip()
        if not old_key:
            return
        if not new_label:
            # Revert
            for key, lbl in self._all_items:
                if key == old_key:
                    item.setText(lbl)
                    break
            return
        # Check if actually changed
        for key, lbl in self._all_items:
            if key == old_key:
                if lbl == new_label:
                    return
                break
        self.shape_renamed.emit(old_key, new_label)
        # The "actually changed" path's widget is reinstalled by
        # rename_shape_item, called next via main_view.py's
        # shape_renamed -> presenter.rename_shape -> rename_shape_item.

    # _show_context_menu — inherited from BaseShapeList.
