"""The inline rename editor fits the name being edited -- no Maya required.

Reported live: renaming in the grid opened Qt's default editor at the size
of the label strip under the thumbnail (66 x 15 px), cutting the bottom of
the text and any name longer than the cell. In the outliner it stopped well
short of the row's right edge.
"""
from __future__ import annotations

import json

import pytest

from control_me.compat import QtWidgets
from control_me.views.groups_view import OutlinerWidget
from control_me.views.images_view import ImageView

_LONG = "L_eyebrow_mid_secondary_ctl"


def _shape(name: str, label: str) -> dict:
    return {"name": name, "label": label, "degree": 1,
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0], [0, 1, 0]]), "color": None}


def _open_editor(view, row: int):
    lw = view.list_widget
    item = lw.item(row)
    lw.setCurrentItem(item)
    lw.editItem(item)
    QtWidgets.QApplication.processEvents()
    editors = [e for e in lw.findChildren(QtWidgets.QLineEdit) if e.isVisible()]
    assert len(editors) == 1, "expected exactly one open inline editor"
    return lw, item, editors[0]


@pytest.fixture
def grid(qapp):
    widget = ImageView()
    widget.populate([_shape("circle", "Circle"), _shape("long", _LONG)])
    widget.resize(500, 400)
    widget.show()
    QtWidgets.QApplication.processEvents()
    yield widget
    widget.close()


@pytest.fixture
def outliner(qapp):
    widget = OutlinerWidget()
    widget.populate({"circle": "Circle", "long": _LONG})
    widget.resize(110, 300)  # as narrow as the panel's own outliner column
    widget.show()
    QtWidgets.QApplication.processEvents()
    yield widget
    widget.close()


def test_grid_editor_is_tall_enough_for_a_line_of_text(grid):
    _, _, editor = _open_editor(grid, 0)

    assert editor.height() >= editor.fontMetrics().height() + 4


def test_grid_editor_widens_to_show_a_long_name(grid):
    lw, item, editor = _open_editor(grid, 1)

    text_width = editor.fontMetrics().horizontalAdvance(_LONG)
    assert editor.width() > lw.visualItemRect(item).width()
    assert editor.width() >= min(text_width, lw.viewport().width() - 4)


def test_grid_editor_stays_inside_the_view(grid):
    lw, _, editor = _open_editor(grid, 1)

    geo = editor.geometry()
    assert geo.left() >= 0
    assert geo.right() <= lw.viewport().width()


def test_grid_editor_is_centred_under_its_thumbnail(grid):
    """Qt's default editor grows to the right only, off-centre and out of
    the panel for a cell near its right edge."""
    lw, item, editor = _open_editor(grid, 1)

    cell = lw.visualItemRect(item)
    assert abs(editor.geometry().center().x() - cell.center().x()) <= 1


def test_outliner_editor_uses_the_whole_row_width(outliner):
    """Measured in Maya: a 98 px outliner gave the editor 80 px, starting
    after the expand arrow, for a 95 px name."""
    lw, _, editor = _open_editor(outliner, 1)

    text_width = editor.fontMetrics().horizontalAdvance(_LONG)
    assert editor.geometry().right() >= lw.viewport().width() - 1
    assert editor.width() >= min(text_width + 6, lw.viewport().width())


def test_outliner_editor_is_tall_enough_for_a_line_of_text(outliner):
    _, _, editor = _open_editor(outliner, 0)

    assert editor.height() >= editor.fontMetrics().height() + 4
