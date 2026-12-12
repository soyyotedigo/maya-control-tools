"""UI tests for OutlinerWidget and ImageView."""
from __future__ import annotations

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from control_me.compat import QtCore, QtGui, QtWidgets
from control_me.model.shape_data import decode_color
from control_me.views.groups_view import OutlinerWidget
from control_me.views.images_view import (
    IMAGE_SIZES,
    ImageView,
    _arrow_hit_rect,
    _arrow_zone_for,
)


@pytest.fixture
def outliner(qapp):
    widget = OutlinerWidget()
    yield widget
    widget.close()


@pytest.fixture
def image_view(qapp):
    widget = ImageView()
    yield widget
    widget.close()


def _right_press():
    """A right-button press, as the selection guard's filter sees it.

    A real QMouseEvent, like the other event-driven tests in this module
    build. It used to be a hand-rolled object exposing only ``type()`` and
    ``button()`` -- which is all the guard itself reads, but not all the
    code path needs: when the guard declines, it hands the event to
    ``super().eventFilter()``, and QObject.eventFilter rejects anything
    that is not a real QEvent. The stand-in only worked under the headless
    Qt stub, where that base call was a no-op.
    """
    return QtGui.QMouseEvent(
        QtCore.QEvent.MouseButtonPress,
        QtCore.QPointF(5, 5),
        QtCore.Qt.RightButton,
        QtCore.Qt.RightButton,
        QtCore.Qt.NoModifier,
    )


def _sample_shapes() -> list[dict]:
    return [
        {
            "name": "circle",
            "label": "Circle",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0], [0, 1, 0]]),
            "degree": 1,
            "color": None,
        },
        {
            "name": "arrow",
            "label": "Arrow",
            "cv_data": json.dumps({"v": 1, "cv": [[0, 0, 0], [1, 0, 0], [1, 1, 0]], "form": 0}),
            "degree": 1,
            "color": None,
        },
    ]


class TestOutlinerWidget:
    def test_populate_and_selected_keys(self, outliner):
        outliner.populate({"circle": "Circle", "arrow": "Arrow"})

        outliner.list_widget.setCurrentRow(1)
        outliner.list_widget.item(0).setSelected(True)
        outliner.list_widget.item(1).setSelected(True)

        assert outliner.selected_key() == "arrow"
        assert set(outliner.selected_keys()) == {"circle", "arrow"}

    def test_search_filters_visible_items(self, outliner):
        outliner.populate({"circle": "Circle", "arrow": "Arrow", "cross": "Cross"})

        outliner.search_line.setText("ar")

        assert outliner.list_widget.count() == 1
        assert outliner.list_widget.item(0).text() == "Arrow"

    def test_add_shape_item_respects_active_filter(self, outliner):
        outliner.populate({"circle": "Circle"})
        outliner.search_line.setText("arr")

        outliner.add_shape_item("arrow", "Arrow")
        outliner.add_shape_item("cross", "Cross")

        assert [outliner.list_widget.item(i).text() for i in range(outliner.list_widget.count())] == ["Arrow"]
        assert ("arrow", "Arrow") in outliner._all_items
        assert ("cross", "Cross") in outliner._all_items

    def test_item_rename_emits_and_blank_name_reverts(self, outliner):
        outliner.populate({"circle": "Circle"})
        item = outliner.list_widget.item(0)
        captured = []
        outliner.shape_renamed.connect(lambda old_key, new_label: captured.append((old_key, new_label)))

        outliner.list_widget.blockSignals(True)
        item.setText("Circle Renamed")
        outliner.list_widget.blockSignals(False)
        outliner._on_item_renamed(item)
        outliner.list_widget.blockSignals(True)
        item.setText("   ")
        outliner.list_widget.blockSignals(False)
        outliner._on_item_renamed(item)

        assert captured == [("circle", "Circle Renamed")]
        assert item.text() == "Circle"

    def test_reorder_enabled_by_default_and_disabled_during_search(self, outliner):
        """Drag-to-reorder only makes sense against the full, unfiltered
        library -- the visible rows during a search are a subset, and a
        drag within that subset doesn't correspond to a real position in
        the full order."""
        outliner.populate({"circle": "Circle", "arrow": "Arrow"})

        assert outliner.list_widget.dragDropMode() == QtWidgets.QAbstractItemView.InternalMove

        outliner.search_line.setText("arr")
        assert outliner.list_widget.dragDropMode() == QtWidgets.QAbstractItemView.NoDragDrop

        outliner.search_line.setText("")
        assert outliner.list_widget.dragDropMode() == QtWidgets.QAbstractItemView.InternalMove

    def test_reordered_updates_all_items_and_emits_order_changed(self, outliner):
        outliner.populate({"circle": "Circle", "arrow": "Arrow", "cross": "Cross"})

        emitted = []
        outliner.order_changed.connect(lambda value: emitted.append(value))
        outliner._on_reordered(["cross", "circle", "arrow"])

        assert outliner._all_items == [
            ("cross", "Cross"), ("circle", "Circle"), ("arrow", "Arrow"),
        ]
        assert emitted == [["cross", "circle", "arrow"]]

    def test_reordering_a_drop_target_syncs_the_grid(self, image_view):
        """ImageView.reorder_to mirrors an outliner drag reorder without
        re-rendering every icon -- the shapes haven't changed, only their
        order, so clearing the render cache (like populate() does) would
        be wasted work on a library that could be hundreds of shapes deep."""
        image_view.populate(_sample_shapes())

        image_view.reorder_to(["arrow", "circle"])

        keys = [
            image_view.list_widget.item(i).data(QtCore.Qt.UserRole)
            for i in range(image_view.list_widget.count())
        ]
        assert keys == ["arrow", "circle"]


class TestImageView:
    def test_populate_and_selected_keys(self, image_view):
        image_view.populate(_sample_shapes())

        image_view.list_widget.setCurrentRow(0)
        image_view.list_widget.item(0).setSelected(True)
        image_view.list_widget.item(1).setSelected(True)

        assert image_view.selected_key() == "circle"
        assert set(image_view.selected_keys()) == {"circle", "arrow"}

    def test_rename_shape_item_updates_shape_and_item(self, image_view):
        image_view.populate(_sample_shapes())

        image_view.rename_shape_item("circle", "circle_2", "Circle 2")
        item = image_view.list_widget.item(0)

        assert image_view._shapes[0]["name"] == "circle_2"
        assert image_view._shapes[0]["label"] == "Circle 2"
        assert item.data(QtCore.Qt.UserRole) == "circle_2"
        assert item.text() == "Circle 2"
        assert item.toolTip() == "Circle 2"

    def test_update_shape_color_stores_encoded_color(self, image_view):
        image_view.populate(_sample_shapes())

        image_view.update_shape_color("arrow", (0.25, 0.5, 0.75))

        assert decode_color(image_view._shapes[1]["color"]) == (0.25, 0.5, 0.75)

    def test_size_change_updates_icon_and_grid_size(self, image_view):
        image_view.populate(_sample_shapes())

        image_view._on_size_changed(3)

        assert image_view.list_widget.iconSize() == QtCore.QSize(IMAGE_SIZES[3], IMAGE_SIZES[3])
        assert image_view.list_widget.gridSize() == QtCore.QSize(IMAGE_SIZES[3] + 12, IMAGE_SIZES[3] + 28)

    def test_set_thumbnail_size_is_the_public_counterpart(self, image_view):
        """set_thumbnail_size is what callers outside ImageView (e.g. the
        main window restoring saved settings) should use instead of the
        private _on_size_changed slot handler."""
        image_view.populate(_sample_shapes())

        image_view.set_thumbnail_size(3)

        assert image_view.list_widget.iconSize() == QtCore.QSize(IMAGE_SIZES[3], IMAGE_SIZES[3])

    def test_thumbnail_follows_the_angle_set_from_the_preview(self, image_view):
        shapes = _sample_shapes()
        image_view.populate(shapes)
        before = image_view.list_widget.item(0).icon().pixmap(64, 64).toImage()
        assert not image_view.has_custom_thumbnail(shapes[0]["name"])

        shapes[0]["thumb_pitch"], shapes[0]["thumb_yaw"] = 80.0, 10.0
        image_view.refresh_shape_data(shapes[0]["name"], shapes[0])

        after = image_view.list_widget.item(0).icon().pixmap(64, 64).toImage()
        assert image_view.has_custom_thumbnail(shapes[0]["name"])
        assert before != after

        shapes[0]["thumb_pitch"] = shapes[0]["thumb_yaw"] = None
        image_view.refresh_shape_data(shapes[0]["name"], shapes[0])
        assert image_view.list_widget.item(0).icon().pixmap(64, 64).toImage() == before
        assert not image_view.has_custom_thumbnail(shapes[0]["name"])

    def test_the_projection_picker_is_gone(self, image_view):
        assert not hasattr(image_view, "projection_combo")

    def test_current_color_pick_shape_uses_default_and_decoded_color(self, image_view):
        shapes = _sample_shapes()
        shapes[1]["color"] = "[0.1, 0.2, 0.3]"
        image_view.populate(shapes)

        image_view._context_item = image_view.list_widget.item(0)
        default_name, default_color = image_view._current_color_pick_shape()
        image_view._context_item = image_view.list_widget.item(1)
        colored_name, colored_color = image_view._current_color_pick_shape()

        assert default_name == "circle"
        assert default_color == (1.0, 1.0, 0.0)
        assert colored_name == "arrow"
        assert colored_color == (0.1, 0.2, 0.3)

    def test_compact_color_pick_emits_the_clicked_shape_key_with_the_color(
        self, image_view, monkeypatch
    ):
        """color_picked must carry WHICH shape the menu was opened for,
        not rely on a listener inferring it from selection state -- see
        main_view.py's _on_grid_color_picked for the bug this prevents."""
        import control_me.views.widgets as widgets_module

        image_view.populate(_sample_shapes())
        image_view._context_item = image_view.list_widget.item(1)  # "arrow"

        class _FakeDialog:
            def __init__(self, initial_rgb=None, parent=None):
                pass

            def exec_(self):
                return QtWidgets.QDialog.Accepted

            def result_rgb(self):
                return (0.3, 0.4, 0.5)

        monkeypatch.setattr(widgets_module, "_CompactColorDialog", _FakeDialog)
        received = []
        image_view.color_picked.connect(lambda name, rgb: received.append((name, rgb)))

        image_view._on_compact_color_pick()

        assert received == [("arrow", (0.3, 0.4, 0.5))]

    def test_item_rename_emits_only_for_real_change_and_blank_reverts(self, image_view):
        image_view.populate(_sample_shapes())
        item = image_view.list_widget.item(0)
        captured = []
        image_view.shape_renamed.connect(lambda old_key, new_label: captured.append((old_key, new_label)))

        image_view.list_widget.blockSignals(True)
        item.setText("Circle")
        image_view.list_widget.blockSignals(False)
        image_view._on_item_renamed(item)
        image_view.list_widget.blockSignals(True)
        item.setText("Circle Prime")
        image_view.list_widget.blockSignals(False)
        image_view._on_item_renamed(item)
        image_view.list_widget.blockSignals(True)
        item.setText("")
        image_view.list_widget.blockSignals(False)
        image_view._on_item_renamed(item)

        assert captured == [("circle", "Circle Prime")]
        assert item.text() == "Circle"

    def test_arrow_zone_scales_with_thumbnail_size_and_keeps_a_floor(self):
        """Reported live: the ▸/▾ badge stayed a fixed 16px square while
        the size slider scaled thumbnails from 64 to 192px -- barely
        visible at the largest step, oversized at the smallest. It must
        now grow with the thumbnail, but never shrink below a clickable
        floor, and the default (96px) step must land on the old 16px so
        nothing shifts for anyone who never touches the slider."""
        assert _arrow_zone_for(IMAGE_SIZES[1]) == 16  # unchanged default
        assert _arrow_zone_for(IMAGE_SIZES[0]) == 12  # 64 // 6 == 10, floored to 12
        assert _arrow_zone_for(IMAGE_SIZES[2]) == 21  # 128 // 6
        assert _arrow_zone_for(IMAGE_SIZES[3]) == 32  # 192 // 6
        sizes = [IMAGE_SIZES[i] for i in range(4)]
        zones = [_arrow_zone_for(s) for s in sizes]
        assert zones == sorted(zones)  # strictly non-decreasing with size

    @pytest.mark.parametrize("step", [0, 1, 2, 3])
    def test_arrow_hit_target_is_bigger_than_the_drawn_triangle(self, image_view, step):
        """Reported live: at small thumbnail sizes the click target was the
        drawn badge itself (12-16px), too small to hit. The icon is
        unchanged, but the target is a square of at least 28px centred on
        the triangle -- and it still contains the old target."""
        image_view.populate(_sample_shapes())
        image_view.mark_combined({"circle"})
        image_view.set_thumbnail_size(step)
        item = image_view.list_widget.item(0)
        cell = image_view.list_widget.visualItemRect(item)
        size = image_view._size
        zone = _arrow_zone_for(size)
        icon_left = cell.left() + (cell.width() - size) // 2
        rect = _arrow_hit_rect(cell, size)

        assert rect.width() >= 28 and rect.height() >= 28
        # The triangle's own centre, and every corner of the old square
        # (icon corner to icon corner + zone), are hits.
        for dx, dy in ((zone // 2, zone // 2), (1, 1), (zone - 1, 1),
                       (1, zone - 1), (zone - 1, zone - 1)):
            point = QtCore.QPoint(icon_left + dx, cell.top() + 1 + dy)
            assert image_view.list_widget._is_arrow_hit(item, point) is True
        # ...and a point well away from the corner is not.
        far = QtCore.QPoint(cell.center().x() + 10, cell.center().y())
        assert image_view.list_widget._is_arrow_hit(item, far) is False

    def test_arrow_hit_target_grows_with_large_thumbnails(self):
        small = _arrow_hit_rect(QtCore.QRect(0, 0, 76, 100), IMAGE_SIZES[0])
        large = _arrow_hit_rect(QtCore.QRect(0, 0, 198, 220), IMAGE_SIZES[3])
        assert small.width() == 28
        assert large.width() == _arrow_zone_for(IMAGE_SIZES[3]) + 12  # 44


class TestDragMultiSelect:
    """_drag_keys decides the payload a drag into the Maya viewport
    carries. Split out of mouseMoveEvent because QDrag.exec_() blocks
    waiting for a drop and cannot run in this test."""

    def test_drags_every_selected_item_not_just_the_one_under_the_cursor(self, image_view):
        image_view.populate(_sample_shapes())
        list_widget = image_view.list_widget
        list_widget.item(0).setSelected(True)
        list_widget.item(1).setSelected(True)

        keys = list_widget._drag_keys(list_widget.item(0))

        assert set(keys) == {"circle", "arrow"}

    def test_small_moves_below_drag_threshold_do_not_touch_selection(self, image_view):
        """Reported by hand: dragging several selected shapes visibly
        cleared the selection mid-gesture, before ever reaching the drop.

        A real drag delivers many small mouseMoveEvents before crossing
        startDragDistance(), not one big jump. Those used to fall through
        to Qt's default QAbstractItemView.mouseMoveEvent via super(),
        which can narrow an existing multi-selection on its own well
        before this method ever decides to start the actual drag.
        """
        image_view.populate(_sample_shapes())
        list_widget = image_view.list_widget
        list_widget.item(0).setSelected(True)
        list_widget.item(1).setSelected(True)

        origin = QtCore.QPoint(5, 5)
        press = QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonPress, origin,
            QtCore.Qt.LeftButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
        )
        list_widget.mousePressEvent(press)

        threshold = QtWidgets.QApplication.startDragDistance()
        for step in range(1, threshold):
            pos = QtCore.QPoint(origin.x() + step, origin.y())
            move = QtGui.QMouseEvent(
                QtCore.QEvent.MouseMove, pos,
                QtCore.Qt.LeftButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
            )
            list_widget.mouseMoveEvent(move)

        assert set(
            item.data(QtCore.Qt.UserRole) for item in list_widget.selectedItems()
        ) == {"circle", "arrow"}

    def test_plain_click_drag_with_no_selection_drags_only_that_item(self, image_view):
        """A press on an item Qt has not (yet) put in selectedItems() --
        e.g. a fresh click with no modifier -- must still drag something,
        not the whole (unrelated) selection."""
        image_view.populate(_sample_shapes())
        list_widget = image_view.list_widget

        keys = list_widget._drag_keys(list_widget.item(0))

        assert keys == ["circle"]

    def test_selection_survives_a_real_multi_shape_drag(self, image_view, monkeypatch):
        """A real click -> drag -> drop leaves the same shapes selected
        that were actually dragged.

        The synthetic mouseReleaseEvent images_view.py sends after
        QDrag.exec_() (needed to clear Qt's rubber-band state, since the
        drag's own mousePressEvent never got a matching release) goes
        through Qt's DEFAULT release handler, which treats it as an
        ordinary click and collapses a multi-selection down to one item --
        confirmed against real PySide6 in Maya: 2 selected -> 1 after that
        release. QDrag itself is faked out so this doesn't block waiting
        for a real OS drop target.
        """
        from control_me.views import images_view as images_view_module

        class _FakeDrag:
            def __init__(self, _parent):
                pass

            def setMimeData(self, _mime):
                pass

            def setPixmap(self, _pixmap):
                pass

            def setHotSpot(self, _point):
                pass

            def exec_(self, _action):
                return None

        monkeypatch.setattr(images_view_module.QtGui, "QDrag", _FakeDrag)

        image_view.populate(_sample_shapes())
        list_widget = image_view.list_widget
        list_widget.item(0).setSelected(True)
        list_widget.item(1).setSelected(True)

        origin = QtCore.QPoint(5, 5)
        press = QtGui.QMouseEvent(
            QtCore.QEvent.MouseButtonPress, origin,
            QtCore.Qt.LeftButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
        )
        list_widget.mousePressEvent(press)

        far = QtCore.QPoint(origin.x() + 50, origin.y() + 50)
        move = QtGui.QMouseEvent(
            QtCore.QEvent.MouseMove, far,
            QtCore.Qt.LeftButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
        )
        list_widget.mouseMoveEvent(move)

        assert set(item.data(QtCore.Qt.UserRole) for item in list_widget.selectedItems()) == {
            "circle", "arrow",
        }

    def test_items_without_a_key_are_skipped(self, image_view):
        image_view.populate(_sample_shapes())
        list_widget = image_view.list_widget
        blank = QtWidgets.QListWidgetItem("blank")
        blank.setData(QtCore.Qt.UserRole, None)
        list_widget.addItem(blank)
        list_widget.item(0).setSelected(True)
        blank.setSelected(True)

        keys = list_widget._drag_keys(list_widget.item(0))

        assert keys == ["circle"]


class TestBulkRename:
    """_on_rename_action (control_me/views/base_shape_list.py), shared by
    ImageView and OutlinerWidget. Reported by hand: renaming several
    selected shapes at once set them all to the exact same name."""

    def test_single_selection_still_starts_inline_editing(self, image_view, monkeypatch):
        image_view.populate(_sample_shapes())
        list_widget = image_view.list_widget
        item = list_widget.item(0)
        item.setSelected(True)
        image_view._context_item = item

        edited = []
        monkeypatch.setattr(list_widget, "editItem", lambda i: edited.append(i))

        image_view._on_rename_action()

        assert edited == [item]

    def test_multi_selection_numbers_every_shape_from_one_base_name(
        self, image_view, monkeypatch
    ):
        image_view.populate(_sample_shapes())
        list_widget = image_view.list_widget
        list_widget.item(0).setSelected(True)
        list_widget.item(1).setSelected(True)

        monkeypatch.setattr(
            QtWidgets.QInputDialog, "getText",
            staticmethod(lambda *a, **k: ("Finger", True)),
        )
        renamed = []
        image_view.shape_renamed.connect(lambda old, new: renamed.append((old, new)))

        image_view._on_rename_action()

        assert set(renamed) == {("circle", "Finger 1"), ("arrow", "Finger 2")}

    def test_multi_selection_cancelled_dialog_renames_nothing(
        self, image_view, monkeypatch
    ):
        image_view.populate(_sample_shapes())
        list_widget = image_view.list_widget
        list_widget.item(0).setSelected(True)
        list_widget.item(1).setSelected(True)

        monkeypatch.setattr(
            QtWidgets.QInputDialog, "getText",
            staticmethod(lambda *a, **k: ("", False)),
        )
        renamed = []
        image_view.shape_renamed.connect(lambda old, new: renamed.append((old, new)))

        image_view._on_rename_action()

        assert renamed == []


class TestCombineAction:
    """Combine context-menu item: enabled only for 2+ selected shapes,
    and emits the full selection when triggered."""

    def test_disabled_by_default_and_with_zero_or_one_selected(self, image_view, monkeypatch):
        # QMenu.exec_() is modal and blocks under real Qt waiting for a
        # click; only the enabled-state side effect matters to this test.
        monkeypatch.setattr(image_view.context_menu, "exec_", lambda *a, **k: None)
        image_view.populate(_sample_shapes())
        assert image_view.combine_action.isEnabled() is False

        image_view._show_context_menu(QtCore.QPoint(0, 0))
        assert image_view.combine_action.isEnabled() is False

        image_view.list_widget.item(0).setSelected(True)
        image_view._show_context_menu(QtCore.QPoint(0, 0))
        assert image_view.combine_action.isEnabled() is False

    def test_right_click_off_the_selection_keeps_it(self, image_view):
        """Right-clicking elsewhere must not throw a multi-selection away.

        Qt treats a right-press like a left one, so picking two shapes and
        then right-clicking any third item selected just that third one
        before the menu opened — Combine came up greyed out with no sign
        of why. Verified against real Qt in Maya: without the guard the
        pair collapsed to the clicked item.
        """
        image_view.populate(_sample_shapes())
        image_view.list_widget.item(0).setSelected(True)
        image_view.list_widget.item(1).setSelected(True)
        assert len(image_view.selected_keys()) == 2

        swallowed = image_view.eventFilter(
            image_view.list_widget.viewport(),
            _right_press(),
        )

        assert swallowed is True

    def test_right_click_with_one_selected_is_left_alone(self, image_view):
        """With nothing to lose, the normal click-then-menu behaviour is
        what people expect — the guard must not reach that far."""
        image_view.populate(_sample_shapes())
        image_view.list_widget.item(0).setSelected(True)

        swallowed = image_view.eventFilter(
            image_view.list_widget.viewport(),
            _right_press(),
        )

        assert swallowed is not True

    def test_enabled_with_two_or_more_selected(self, image_view, monkeypatch):
        monkeypatch.setattr(image_view.context_menu, "exec_", lambda *a, **k: None)
        image_view.populate(_sample_shapes())
        image_view.list_widget.item(0).setSelected(True)
        image_view.list_widget.item(1).setSelected(True)

        image_view._show_context_menu(QtCore.QPoint(0, 0))

        assert image_view.combine_action.isEnabled() is True

    def test_triggering_emits_every_selected_key(self, image_view):
        image_view.populate(_sample_shapes())
        image_view.list_widget.item(0).setSelected(True)
        image_view.list_widget.item(1).setSelected(True)

        emitted = []
        image_view.combine_requested.connect(lambda value: emitted.append(value))
        image_view._on_combine_action()

        assert set(emitted[0]) == {"circle", "arrow"}

    def test_triggering_with_one_selected_emits_nothing(self, image_view):
        """Belt-and-suspenders: the menu item is disabled, but the handler
        itself must not act on a single-item selection either."""
        image_view.populate(_sample_shapes())
        image_view.list_widget.item(0).setSelected(True)

        emitted = []
        image_view.combine_requested.connect(lambda value: emitted.append(value))
        image_view._on_combine_action()

        assert emitted == []


class TestJoinAction:
    """Join Shapes: shown for 2+ shapes, or for ONE combined shape (its own
    curves get welded into a new shape); hidden for a single plain control."""

    def test_hidden_for_one_plain_shape(self, image_view, monkeypatch):
        monkeypatch.setattr(image_view.context_menu, "exec_", lambda *a, **k: None)
        image_view.populate(_sample_shapes())
        image_view.list_widget.item(0).setSelected(True)

        image_view._show_context_menu(QtCore.QPoint(0, 0))

        assert image_view.join_action.isVisible() is False

    def test_shown_for_one_combined_shape(self, image_view, monkeypatch):
        monkeypatch.setattr(image_view.context_menu, "exec_", lambda *a, **k: None)
        image_view.populate(_sample_shapes())
        image_view.mark_combined({"circle"})
        image_view.list_widget.item(0).setSelected(True)

        image_view._show_context_menu(QtCore.QPoint(0, 0))

        assert image_view.join_action.isVisible() is True

    def test_hidden_again_after_the_selection_goes_back_to_one_plain_shape(
        self, image_view, monkeypatch
    ):
        monkeypatch.setattr(image_view.context_menu, "exec_", lambda *a, **k: None)
        image_view.populate(_sample_shapes())
        image_view.list_widget.item(0).setSelected(True)
        image_view.list_widget.item(1).setSelected(True)
        image_view._show_context_menu(QtCore.QPoint(0, 0))
        assert image_view.join_action.isVisible() is True

        image_view.list_widget.item(1).setSelected(False)
        image_view._show_context_menu(QtCore.QPoint(0, 0))
        assert image_view.join_action.isVisible() is False

    def test_shown_with_two_selected(self, image_view, monkeypatch):
        monkeypatch.setattr(image_view.context_menu, "exec_", lambda *a, **k: None)
        image_view.populate(_sample_shapes())
        image_view.list_widget.item(0).setSelected(True)
        image_view.list_widget.item(1).setSelected(True)

        image_view._show_context_menu(QtCore.QPoint(0, 0))

        assert image_view.join_action.isVisible() is True


class TestMessageBoxStyle:
    """Dialogs under the panel's stylesheet (Remove confirmation, Mirror's
    "could not detect" notice, ...)."""

    LONG = ("Could not detect a Left/Right naming pattern in this scene. "
            "Type the tokens in manually instead.")

    @staticmethod
    def _shown_box(qapp, text):
        from control_me.styles import load_stylesheet

        parent = QtWidgets.QWidget()
        parent.setStyleSheet(load_stylesheet())
        parent.show()
        box = QtWidgets.QMessageBox(
            QtWidgets.QMessageBox.Information, "Mirror", text,
            QtWidgets.QMessageBox.Ok, parent,
        )
        box.show()
        for _ in range(4):
            qapp.processEvents()
        return parent, box

    def test_icon_is_not_stretched_into_an_empty_band(self, qapp):
        """`QMessageBox QLabel { min-width: 260px }` matched Qt's icon label
        too, leaving ~230px of nothing between the icon and the message."""
        parent, box = self._shown_box(qapp, self.LONG)
        try:
            icon = box.findChild(QtWidgets.QLabel, "qt_msgboxex_icon_label")
            assert icon.width() < 100
        finally:
            box.close()
            parent.close()

    def test_a_long_message_wraps_instead_of_being_clipped(self, qapp):
        """A min-width on the text label switched Qt's word-wrap decision
        off, so the sentence was cut off mid-word at the label's edge."""
        parent, box = self._shown_box(qapp, self.LONG * 2)
        try:
            text = box.findChild(QtWidgets.QLabel, "qt_msgbox_label")
            assert text.wordWrap()
            assert text.height() > text.fontMetrics().height()  # more than one line
        finally:
            box.close()
            parent.close()
