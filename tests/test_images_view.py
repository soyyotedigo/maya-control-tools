"""Tests for ImageView's inline sub-shapes (expand/collapse) -- no Maya
required.

The grid keeps ``self._shapes[i]`` aligned 1:1 with ``list_widget``'s
row ``i`` (several existing methods -- update_shape_color,
refresh_shape_data, set_thumbnail_size -- assume this).
A curve (child) row's placeholder entry in ``self._shapes`` is what
keeps that true once a combined shape is expanded inline; the point of
several tests below is proving that invariant actually holds, since
breaking it silently repaints the wrong row rather than raising.
"""
from __future__ import annotations

import json

import pytest

from control_me.compat import QtCore, QtGui
from control_me.views.base_shape_list import CURVE_ROLE
from control_me.views.images_view import ImageView, _overlay_shape_tag

_CURVES = [
    {"cv_positions": [[0, 0, 0]], "degree": 1, "name": "Left", "color": None},
    {"cv_positions": [[1, 1, 1]], "degree": 1, "name": None, "color": (1.0, 0.0, 0.0)},
]

# A real v2 (multi-curve) payload, unlike _shape()'s flat single-curve
# cv_data -- the selection-highlight tests below need an actual parent
# thumbnail with more than one curve drawn in it to highlight/dim.
_COMBO2_CV_DATA = json.dumps({
    "v": 2,
    "shapes": [
        {"cv": [[0, 0, 0], [1, 0, 0]], "degree": 1, "color": [1.0, 0.0, 0.0], "name": "FK"},
        {"cv": [[0, 1, 0], [1, 1, 0]], "degree": 1, "color": [0.0, 1.0, 0.0], "name": "IK"},
    ],
})


def _shape(name: str, label: str, color=None) -> dict:
    return {
        "name": name,
        "label": label,
        "cv_data": json.dumps([[0, 0, 0], [1, 0, 0], [0, 1, 0]]),
        "degree": 1,
        "color": json.dumps(list(color)) if color else None,
    }


@pytest.fixture
def grid(qapp):
    widget = ImageView()
    widget.populate([_shape("circle", "Circle"), _shape("combo", "Combo Shape")])
    widget.mark_combined({"combo"})
    yield widget
    widget.close()


@pytest.fixture
def combo_grid(qapp):
    """A grid with a genuinely 2-curve combined shape, already expanded
    -- what the selection-highlight tests need that ``grid`` above can't
    give them (its "combo" is single-curve cv_data)."""
    from control_me.model.shape_data import decode_cv_data, shape_curves

    widget = ImageView()
    widget.populate([
        _shape("circle", "Circle"),
        {"name": "combo2", "label": "Combo2", "cv_data": _COMBO2_CV_DATA, "degree": 1, "color": None},
    ])
    widget.mark_combined({"combo2"})
    curves = shape_curves(decode_cv_data(_COMBO2_CV_DATA), 1)
    widget.set_expanded_curves("combo2", curves)
    yield widget
    widget.close()


def test_mark_combined_only_affects_named_keys(grid):
    assert grid.combined_keys() == {"combo"}
    assert not grid.is_expanded("combo")


def test_expand_inserts_one_placeholder_per_curve_right_after_the_parent(grid):
    grid.set_expanded_curves("combo", _CURVES)

    assert grid.is_expanded("combo")
    row = grid._row_of_key("combo")
    assert len(grid._shapes) == 2 + 2  # 2 real shapes + 2 curve placeholders
    assert grid._shapes[row + 1]["name"] is None
    assert grid._shapes[row + 1]["_group"] == "combo"
    assert grid._shapes[row + 2]["name"] is None
    assert grid.list_widget.count() == len(grid._shapes)


def test_collapse_removes_exactly_the_placeholders_it_added(grid):
    before = list(grid._shapes)
    grid.set_expanded_curves("combo", _CURVES)
    grid.collapse("combo")

    assert not grid.is_expanded("combo")
    assert grid._shapes == before
    assert grid.list_widget.count() == len(before)


def test_set_expanded_curves_is_idempotent(grid):
    grid.set_expanded_curves("combo", _CURVES)
    grid.set_expanded_curves("combo", _CURVES)

    assert len(grid.expanded_keys()) == 1
    assert len(grid._shapes) == 4  # not 6 -- no duplicate insertion


def test_connect_flags_form_a_left_to_right_chain(grid):
    """parent -> curve0 -> curve1: parent connects right only, curve0
    connects both ways, curve1 (the last) connects left only."""
    grid.set_expanded_curves("combo", _CURVES)
    row = grid._row_of_key("combo")

    parent = grid._shapes[row]
    curve0 = grid._shapes[row + 1]
    curve1 = grid._shapes[row + 2]

    assert parent.get("_connect_right") is True
    assert "_connect_left" not in parent

    assert curve0["_connect_left"] is True
    assert curve0["_connect_right"] is True

    assert curve1["_connect_left"] is True
    assert curve1["_connect_right"] is False


def test_collapse_clears_the_parents_connect_flag(grid):
    grid.set_expanded_curves("combo", _CURVES)
    grid.collapse("combo")

    row = grid._row_of_key("combo")
    assert "_connect_right" not in grid._shapes[row]


def test_curve_placeholder_has_no_user_role_but_has_curve_role(grid):
    grid.set_expanded_curves("combo", _CURVES)
    row = grid._row_of_key("combo")
    child_item = grid.list_widget.item(row + 1)

    assert child_item.data(QtCore.Qt.UserRole) is None
    assert child_item.data(CURVE_ROLE) == ("combo", 0)


def test_curve_row_is_invisible_to_selected_keys(grid):
    grid.set_expanded_curves("combo", _CURVES)
    row = grid._row_of_key("combo")
    child_item = grid.list_widget.item(row + 1)

    grid.list_widget.setCurrentItem(child_item)
    child_item.setSelected(True)

    assert grid.selected_keys() == []
    assert grid.selected_key() is None


def test_curve_row_cannot_be_dragged_dropped_or_edited(grid):
    grid.set_expanded_curves("combo", _CURVES)
    row = grid._row_of_key("combo")
    child_item = grid.list_widget.item(row + 1)

    assert not (child_item.flags() & QtCore.Qt.ItemIsDragEnabled)
    assert not (child_item.flags() & QtCore.Qt.ItemIsDropEnabled)
    assert not (child_item.flags() & QtCore.Qt.ItemIsEditable)


def test_update_shape_color_on_an_unrelated_shape_does_not_touch_the_group(grid):
    """The whole reason a curve gets a placeholder in self._shapes at
    all: update_shape_color finds its target by scanning self._shapes
    for a matching "name" and repaints list_widget.item(i) at that same
    index i. If the two lists ever drifted out of alignment, this would
    silently repaint the wrong row instead of raising -- so recoloring
    "circle" while "combo" is expanded must leave every one of combo's
    curve placeholders completely untouched.
    """
    grid.set_expanded_curves("combo", _CURVES)
    before = [dict(s) for s in grid._shapes]

    grid.update_shape_color("circle", (0.1, 0.2, 0.3))

    row = grid._row_of_key("combo")
    assert grid._shapes[row + 1] == before[row + 1]
    assert grid._shapes[row + 2] == before[row + 2]
    # And it DID actually recolor circle, at circle's own row.
    circle_row = next(i for i, s in enumerate(grid._shapes) if s["name"] == "circle")
    assert grid._shapes[circle_row]["color"] == json.dumps([0.1, 0.2, 0.3])


def test_set_thumbnail_size_re_renders_every_row_without_raising(grid):
    """A regression guard for the same index-alignment class of bug --
    set_thumbnail_size iterates self._shapes by index and expects
    list_widget.item(i) to exist for every one of them."""
    grid.set_expanded_curves("combo", _CURVES)
    grid.set_thumbnail_size(2)  # should not raise, should not desync
    assert len(grid._shapes) == grid.list_widget.count()


def test_remove_shape_items_collapses_first_leaving_no_orphan_placeholders(grid):
    grid.set_expanded_curves("combo", _CURVES)
    grid.remove_shape_items(["combo"])

    assert not grid.is_expanded("combo")
    assert all(s["name"] != "combo" for s in grid._shapes)
    assert all(s.get("_group") != "combo" for s in grid._shapes)
    assert len(grid._shapes) == 1  # only "circle" left
    assert grid.list_widget.count() == 1


def test_overlay_shape_tag_paints_something_near_the_top_only(qapp):
    pixmap = QtGui.QPixmap(96, 96)
    pixmap.fill(QtCore.Qt.transparent)

    tagged = _overlay_shape_tag(pixmap)

    before = pixmap.toImage()
    after = tagged.toImage()
    assert before != after
    # Pinned to the top edge -- the lower half of the thumbnail, where a
    # curve's own geometry usually sits, must come out untouched.
    assert before.pixel(48, 80) == after.pixel(48, 80)


def test_expanded_curve_gets_the_shape_tag(grid):
    """Reported/requested live: a curve's own thumbnail should carry a
    generic "SHAPE" marker (see _overlay_shape_tag) once its combined
    parent is expanded. Isolates the tag from the border/arrow overlays
    _render_icon also applies, by building the same child content's icon
    both ways and diffing against the border-only render directly."""
    from control_me.views.images_view import _cached_render, _overlay_group_border

    grid.set_expanded_curves("combo", _CURVES)
    row = grid._row_of_key("combo")
    child_shape = grid._shapes[row + 1]

    tagged = grid.list_widget.item(row + 1).icon().pixmap(grid._size, grid._size).toImage()
    base = _cached_render(
        child_shape["cv_data"], child_shape.get("degree", 1),
        grid._size, "Perspective", child_shape.get("color"),
    )
    border_only = _overlay_group_border(
        base,
        connect_left=bool(child_shape.get("_connect_left")),
        connect_right=bool(child_shape.get("_connect_right")),
        is_parent=False,
    ).toImage()

    assert tagged != border_only


def test_expanded_parent_does_not_get_the_shape_tag(grid):
    """The parent is the combined control, not one of the shapes making
    it up -- it must keep exactly its existing arrow + border overlay,
    with no "SHAPE" tag added."""
    from control_me.views.images_view import _cached_render, _overlay_arrow, _overlay_group_border

    grid.set_expanded_curves("combo", _CURVES)
    row = grid._row_of_key("combo")
    parent_shape = grid._shapes[row]

    rendered = grid.list_widget.item(row).icon().pixmap(grid._size, grid._size).toImage()
    base = _cached_render(
        parent_shape["cv_data"], parent_shape.get("degree", 1),
        grid._size, "Perspective", parent_shape.get("color"),
    )
    expected = _overlay_group_border(
        _overlay_arrow(base, True),
        connect_left=False, connect_right=True, is_parent=True,
    ).toImage()

    assert rendered == expected


def test_render_shape_preview_dims_every_curve_but_the_highlighted_one():
    from control_me.model.shape_data import decode_cv_data
    from control_me.views.images_view import _render_shape_preview

    cv_data = decode_cv_data(_COMBO2_CV_DATA)
    plain = _render_shape_preview(cv_data, 1, 96, "Front", None).toImage()
    highlight_fk = _render_shape_preview(cv_data, 1, 96, "Front", None, highlight_indices={0}).toImage()
    highlight_ik = _render_shape_preview(cv_data, 1, 96, "Front", None, highlight_indices={1}).toImage()

    assert highlight_fk != plain
    assert highlight_ik != plain
    assert highlight_fk != highlight_ik


def test_periodic_curve_does_not_draw_a_spurious_closing_chord():
    """Reported live: a circle captured from the scene (periodic, form 2)
    rendered in the grid with "un corte" -- a visible cut/chord slicing
    across the arc, even though the same shape looked correct once
    dropped back into Maya. A periodic curve's own CV list already
    repeats its first `degree` CVs at the end (see shape_data.py's
    _DEFAULT_CIRCLE_CURVE comment) -- the path is already closed by the
    time drawing reaches them, so calling closeSubpath() too (as if it
    were a plain form-1 closed curve) drew one extra edge from CV 10
    (== CV 2) straight back to CV 0, the spurious chord.

    Checks one specific interior pixel the chord would pass through,
    not the whole image: the retraced segments a periodic wrap always
    draws (7->8, 8->9, 9->10 duplicate 7->0, 0->1, 1->2 exactly) paint
    those pixels TWICE, which very slightly changes their anti-aliased
    alpha -- real, harmless, and enough to fail a strict whole-image
    equality against a same-perimeter shape built without any
    duplicate CVs at all. Confirmed live (both with a standalone
    render and by toggling the fix off) that pixel (65, 31) is exactly
    on the buggy chord and nowhere near any real edge of this octagon.
    """
    from control_me.model.shape_data import decode_cv_data
    from control_me.views.images_view import _render_shape_preview

    # 8 unique points + the first 3 repeated at the end (degree 3) --
    # matches a REAL captured circle's own CV layout exactly (see
    # shape_data.py's _DEFAULT_CIRCLE_CURVE). Degree matters here: a
    # degree-1 periodic wrap repeats only ONE CV, landing exactly back
    # on CV 0 -- closeSubpath() on top of that is a zero-length, silently
    # harmless no-op. Only degree 2+ wraps MULTIPLE CVs, ending short of
    # CV 0 (at the last wrapped duplicate) -- that's where the extra
    # closeSubpath() edge is a real, visible chord, not a no-op.
    unique = [
        [1.0, 0.0, 0.0], [0.71, 0.0, 0.71], [0.0, 0.0, 1.0], [-0.71, 0.0, 0.71],
        [-1.0, 0.0, 0.0], [-0.71, 0.0, -0.71], [0.0, 0.0, -1.0], [0.71, 0.0, -0.71],
    ]
    periodic_cv_data = {
        "v": 2,
        "shapes": [{"cv": unique + unique[:3], "degree": 3, "form": 2}],
    }

    # "Top" (XZ), matching the plane these points actually vary on --
    # "Front" (XY) would flatten every point's y=0 to one line, hiding
    # the very geometry this test needs.
    img = _render_shape_preview(
        decode_cv_data(periodic_cv_data), 1, 96, "Top", None
    ).toImage()

    assert img.pixelColor(65, 31).alpha() == 0


def _select(list_widget, item) -> None:
    """Select ``item`` the same way a click would, then fire the handler
    directly -- matches this file's convention elsewhere of not relying
    on Qt's real event loop to deliver the signal."""
    list_widget.clearSelection()
    list_widget.setCurrentItem(item)
    item.setSelected(True)


def test_selecting_a_curve_row_highlights_it_in_the_parents_own_thumbnail(combo_grid):
    """This is the actual feature: selecting "IK" should visibly change
    combo2's OWN thumbnail (not IK's), so a viewer can see where inside
    the combined preview that curve sits. Selection-driven, not hover --
    removed live ("el mouseover que me resalte la shape... no va mas...
    solo cuando selecciono una shape se ve")."""
    row = combo_grid._row_of_key("combo2")
    ik_item = combo_grid.list_widget.item(row + 2)  # FK, IK -> index 1 is IK
    assert ik_item.text() == "IK"

    _select(combo_grid.list_widget, ik_item)
    combo_grid._on_curve_selection_changed()

    assert combo_grid._highlighted_curves == {"combo2": frozenset({1})}
    highlighted_img = (
        combo_grid.list_widget.item(row).icon().pixmap(combo_grid._size, combo_grid._size).toImage()
    )

    combo_grid._set_highlighted_curves({})
    plain_img = (
        combo_grid.list_widget.item(row).icon().pixmap(combo_grid._size, combo_grid._size).toImage()
    )

    assert highlighted_img != plain_img


def test_selecting_two_curve_rows_highlights_both_in_the_parents_own_thumbnail(
    combo_grid,
):
    """Reported live: the outliner's rotatable preview already showed
    both curves emphasized when two sub-shape rows were ctrl+click-
    selected, but the grid's own parent thumbnail only ever showed one
    ("cuando tengo seleccion una o mas shapes en preview me muestra o
    resalta las shapes seleccionadas pero no pasa lo mismo en el
    control de grid")."""
    row = combo_grid._row_of_key("combo2")
    fk_item = combo_grid.list_widget.item(row + 1)
    ik_item = combo_grid.list_widget.item(row + 2)
    combo_grid.list_widget.clearSelection()
    combo_grid.list_widget.setCurrentItem(ik_item)
    fk_item.setSelected(True)
    ik_item.setSelected(True)

    combo_grid._on_curve_selection_changed()

    assert combo_grid._highlighted_curves == {"combo2": frozenset({0, 1})}


def test_selecting_a_different_item_clears_the_highlight(combo_grid):
    row = combo_grid._row_of_key("combo2")
    fk_item = combo_grid.list_widget.item(row + 1)
    _select(combo_grid.list_widget, fk_item)
    combo_grid._on_curve_selection_changed()
    assert combo_grid._highlighted_curves

    circle_item = combo_grid.list_widget.item(combo_grid._row_of_key("circle"))
    _select(combo_grid.list_widget, circle_item)
    combo_grid._on_curve_selection_changed()

    assert combo_grid._highlighted_curves == {}


def test_clearing_the_selection_clears_the_highlight(combo_grid):
    row = combo_grid._row_of_key("combo2")
    fk_item = combo_grid.list_widget.item(row + 1)
    _select(combo_grid.list_widget, fk_item)
    combo_grid._on_curve_selection_changed()
    assert combo_grid._highlighted_curves

    combo_grid.list_widget.clearSelection()
    combo_grid._on_curve_selection_changed()

    assert combo_grid._highlighted_curves == {}


def test_collapsing_the_selected_parent_clears_the_highlight(combo_grid):
    """No itemSelectionChanged fires for rows removed out from under an
    active selection by collapse()'s own takeItem() calls -- collapse()
    has to clear a stale highlight itself."""
    row = combo_grid._row_of_key("combo2")
    fk_item = combo_grid.list_widget.item(row + 1)
    _select(combo_grid.list_widget, fk_item)
    combo_grid._on_curve_selection_changed()
    assert combo_grid._highlighted_curves

    combo_grid.collapse("combo2")

    assert combo_grid._highlighted_curves == {}


def test_collapse_all_fires_itemSelectionChanged_once_per_batch(qapp):
    """Reported live: View > Collapse All Sub-shapes read as Maya
    hanging on a library with several shapes expanded at once -- see
    groups_view.py's identical fix/test for the outliner side of the
    same bug. Each child row's removal used to fire its own
    itemSelectionChanged, cascading into main_view.py's outliner<->grid
    mirror and other selection-driven syncs once per row removed
    instead of once per batch."""
    grid = ImageView()
    grid.populate([_shape("a", "A"), _shape("b", "B"), _shape("c", "C")])
    grid.mark_combined({"a", "b", "c"})
    for key in ("a", "b", "c"):
        grid.set_expanded_curves(key, _CURVES)
    assert grid.expanded_keys() == {"a", "b", "c"}

    fired = []
    grid.list_widget.itemSelectionChanged.connect(lambda: fired.append(1))

    grid.collapse_all()

    assert grid.expanded_keys() == set()
    assert len(fired) == 1
    grid.close()


def test_collapse_all_with_nothing_expanded_fires_no_signal(qapp):
    grid = ImageView()
    grid.populate([_shape("circle", "Circle")])

    fired = []
    grid.list_widget.itemSelectionChanged.connect(lambda: fired.append(1))

    grid.collapse_all()

    assert fired == []
    grid.close()
