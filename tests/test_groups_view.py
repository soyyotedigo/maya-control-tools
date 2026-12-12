"""Tests for OutlinerWidget's inline sub-shapes (expand/collapse) --
no Maya required.

Combined-shape rows get an interactive ▸/▾ icon and can be expanded
into one child row per curve; every other row gets a blank icon in the
same slot. Curve (child) rows must stay invisible to the shape-key
machinery (selection, Combine, drag-reorder) -- see base_shape_list.py's
module docstring for why that's true "for free" once a row carries no
``Qt.UserRole``.
"""
from __future__ import annotations

import pytest

from control_me.compat import QtCore
from control_me.views.base_shape_list import CURVE_ROLE
from control_me.views.groups_view import OutlinerWidget

_CURVES = [
    {"cv_positions": [[0, 0, 0]], "degree": 1, "name": "Left", "color": None},
    {"cv_positions": [[1, 1, 1]], "degree": 1, "name": None, "color": (1.0, 0.0, 0.0)},
]


@pytest.fixture
def outliner(qapp):
    widget = OutlinerWidget()
    widget.populate({"circle": "Circle", "combo": "Combo Shape"})
    widget.mark_combined({"combo"})
    yield widget
    widget.close()


def _row_texts(outliner) -> list[str]:
    lw = outliner.list_widget
    return [lw.item(i).text() for i in range(lw.count())]


def test_combined_row_gets_an_arrow_icon_plain_row_does_not(outliner):
    combo_row = outliner._row_of_key("combo")
    assert not outliner.list_widget.item(combo_row).icon().isNull()
    # Both rows have SOME icon object (blank counts as non-null pixmap
    # container), but only the combined one is interactive/expandable.
    assert not outliner.is_expanded("combo")
    assert "combo" in outliner.combined_keys()
    assert "circle" not in outliner.combined_keys()


def test_expand_inserts_one_row_per_curve_right_after_the_parent(outliner):
    outliner.set_expanded_curves("combo", _CURVES)

    assert outliner.is_expanded("combo")
    combo_row = outliner._row_of_key("combo")
    texts = _row_texts(outliner)
    assert "Left" in texts[combo_row + 1]
    assert "Shape 2" in texts[combo_row + 2]  # curve with no name of its own


def test_collapse_removes_exactly_the_child_rows(outliner):
    before = outliner.list_widget.count()
    outliner.set_expanded_curves("combo", _CURVES)
    assert outliner.list_widget.count() == before + 2

    outliner.collapse("combo")
    assert outliner.list_widget.count() == before
    assert not outliner.is_expanded("combo")


def test_set_expanded_curves_is_idempotent(outliner):
    """Calling it twice in a row (e.g. re-expanding after a rebuild)
    must not duplicate rows."""
    outliner.set_expanded_curves("combo", _CURVES)
    outliner.set_expanded_curves("combo", _CURVES)
    assert len(outliner.expanded_keys()) == 1
    assert outliner.list_widget.count() == 2 + 2  # 2 shapes + 2 curves, once


def test_curve_row_has_no_user_role_but_has_curve_role(outliner):
    outliner.set_expanded_curves("combo", _CURVES)
    combo_row = outliner._row_of_key("combo")
    child_item = outliner.list_widget.item(combo_row + 1)

    assert child_item.data(QtCore.Qt.UserRole) is None
    assert child_item.data(CURVE_ROLE) == ("combo", 0)


def test_curve_row_is_invisible_to_selected_keys(outliner):
    """The whole point of leaving Qt.UserRole unset on a curve row --
    selecting it must never make it look like a selected shape."""
    outliner.set_expanded_curves("combo", _CURVES)
    combo_row = outliner._row_of_key("combo")
    child_item = outliner.list_widget.item(combo_row + 1)

    outliner.list_widget.setCurrentItem(child_item)
    child_item.setSelected(True)

    assert outliner.selected_keys() == []
    assert outliner.selected_key() is None


def test_curve_row_cannot_be_dragged_or_edited(outliner):
    outliner.set_expanded_curves("combo", _CURVES)
    combo_row = outliner._row_of_key("combo")
    child_item = outliner.list_widget.item(combo_row + 1)

    assert not (child_item.flags() & QtCore.Qt.ItemIsDragEnabled)
    assert not (child_item.flags() & QtCore.Qt.ItemIsDropEnabled)
    assert not (child_item.flags() & QtCore.Qt.ItemIsEditable)


def test_remove_shape_items_collapses_first_leaving_no_orphans(outliner):
    outliner.set_expanded_curves("combo", _CURVES)
    outliner.remove_shape_items(["combo"])

    assert not outliner.is_expanded("combo")
    assert outliner._row_of_key("combo") is None
    # Only "circle" should remain.
    assert outliner.list_widget.count() == 1


def test_rename_shape_item_migrates_combined_and_expanded_bookkeeping(outliner):
    outliner.set_expanded_curves("combo", _CURVES)
    outliner.rename_shape_item("combo", "combo2", "Combo Renamed")

    assert "combo2" in outliner.combined_keys()
    assert "combo" not in outliner.combined_keys()
    assert outliner.is_expanded("combo2")
    assert not outliner.is_expanded("combo")


def test_search_filter_requests_a_restore_for_a_surviving_expanded_key(outliner):
    """A search rebuild (_refresh) tears down every QListWidgetItem, so
    OutlinerWidget can't restore an expanded key by itself -- it has no
    presenter access to refetch curve data (main_view.py owns that, see
    _toggle_sub_shapes). What it CAN do, and must, is ask again: emit
    expand_toggle_requested once for a key that's still present after
    filtering.
    """
    outliner.set_expanded_curves("combo", _CURVES)
    requested: list[str] = []
    outliner.expand_toggle_requested.connect(lambda value: requested.append(value))

    outliner._on_search_changed("combo")  # "circle" filtered out, "combo" stays

    assert requested == ["combo"]


def test_search_filter_does_not_request_a_restore_for_a_filtered_out_key(outliner):
    outliner.set_expanded_curves("combo", _CURVES)
    requested: list[str] = []
    outliner.expand_toggle_requested.connect(lambda value: requested.append(value))

    outliner._on_search_changed("circle")  # "combo" itself now filtered out

    assert requested == []


def test_drag_reorder_collapses_everything(outliner):
    """Simplest correct behaviour for a reorder -- see _on_reordered's
    own comment. Not trying to carry children through a drag."""
    outliner.set_expanded_curves("combo", _CURVES)
    outliner._on_reordered(["combo", "circle"])

    assert outliner.expanded_keys() == set()


def test_collapse_all_fires_itemSelectionChanged_once_per_batch(qapp):
    """Reported live: View > Collapse All Sub-shapes read as Maya
    hanging on a library with several shapes expanded at once. Each
    child row's removal used to fire its own itemSelectionChanged --
    main_view.py's outliner<->grid mirror (and the preview/color-
    swatch/Combine-button syncs) all listen for it, so collapsing N
    shapes with M curves each meant up to N*M full re-syncs in a row.
    collapse_all() now blocks signals for the whole batch and emits
    exactly one itemSelectionChanged afterward, regardless of how many
    shapes or curves were actually collapsed."""
    outliner = OutlinerWidget()
    outliner.populate({"a": "A", "b": "B", "c": "C"})
    outliner.mark_combined({"a", "b", "c"})
    for key in ("a", "b", "c"):
        outliner.set_expanded_curves(key, _CURVES)
    assert outliner.expanded_keys() == {"a", "b", "c"}

    fired = []
    outliner.list_widget.itemSelectionChanged.connect(lambda: fired.append(1))

    outliner.collapse_all()

    assert outliner.expanded_keys() == set()
    assert len(fired) == 1
    outliner.close()


def test_collapse_all_with_nothing_expanded_fires_no_signal(qapp):
    outliner = OutlinerWidget()
    outliner.populate({"circle": "Circle"})

    fired = []
    outliner.list_widget.itemSelectionChanged.connect(lambda: fired.append(1))

    outliner.collapse_all()

    assert fired == []
    outliner.close()
