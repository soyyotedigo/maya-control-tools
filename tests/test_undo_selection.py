"""The selection an operation's undo chunk gives back (no Maya required)."""
from __future__ import annotations

from unittest.mock import patch

import pytest

import control_me.compat

control_me.compat.ensure_maya_mock()

from control_me.maya.operations import undo  # noqa: E402


class _Scene:
    """Just the selection, and the chunk calls around it."""

    def __init__(self, selection, nodes=()):
        self.selection = list(selection)
        self.nodes = set(nodes) | {n for n in selection if "." not in n}
        self.calls = []
        self.object_mode = True

    def undoInfo(self, **kwargs):
        self.calls.append(("undoInfo", kwargs))

    def ls(self, selection=False, long=False):
        return list(self.selection)

    def objExists(self, name):
        return name in self.nodes

    def selectMode(self, query=False, object=False, component=False):
        if query:
            return self.object_mode if object else not self.object_mode
        self.calls.append(("selectMode", object))
        self.object_mode = bool(object)

    def select(self, nodes=None, replace=False, clear=False):
        self.calls.append(("select", nodes, clear))
        self.selection = [] if clear else list(nodes)


@pytest.fixture(autouse=True)
def _inside_maya():
    with patch("control_me.compat.is_maya", return_value=True):
        yield
    undo._selections_at_open.clear()


def _operate(scene, then_selected):
    undo.open_undo_chunk(scene, "Rotate")
    scene.selection = list(then_selected)  # what the commands left selected
    undo.close_undo_chunk(scene)


def test_cvs_an_operation_left_selected_give_way_to_the_control_again():
    """Aztek selects the CVs it rotates; the user had the control selected."""
    scene = _Scene(["|L_arm_ctl"])

    _operate(scene, ["|L_arm_ctl|L_arm_ctlShape.cv[0:7]"])

    assert scene.selection == ["|L_arm_ctl"]
    assert scene.calls[-1] == ("undoInfo", {"closeChunk": True}), \
        "the selection must come back inside the chunk: one Ctrl+Z"


def test_a_node_the_operation_selected_on_purpose_stays_selected():
    """Create selects the control it made -- that is not undone."""
    scene = _Scene([], nodes={"|new_ctl"})

    _operate(scene, ["|new_ctl"])

    assert scene.selection == ["|new_ctl"]
    assert not [c for c in scene.calls if c[0] == "select"]


def test_in_maya_where_the_selection_does_not_change_nothing_is_selected():
    scene = _Scene(["|L_arm_ctl"])

    _operate(scene, ["|L_arm_ctl"])

    assert not [c for c in scene.calls if c[0] == "select"]


def test_cvs_the_user_had_selected_are_left_alone():
    scene = _Scene(["|ctl|ctlShape.cv[2]"])

    _operate(scene, ["|ctl|ctlShape.cv[2]"])

    assert not [c for c in scene.calls if c[0] == "select"]


def test_a_control_deleted_by_the_operation_leaves_an_empty_selection():
    scene = _Scene(["|tmp_ctl"])
    scene.nodes.clear()

    _operate(scene, ["|other|otherShape.cv[0:3]"])

    assert scene.selection == []


def test_nested_chunks_each_give_back_their_own_selection():
    scene = _Scene(["|a"])
    undo.open_undo_chunk(scene, "outer")
    scene.selection = ["|b"]
    scene.nodes.add("|b")
    _operate(scene, ["|b|bShape.cv[0]"])
    assert scene.selection == ["|b"]
    undo.close_undo_chunk(scene)
    assert scene.selection == ["|b"]


def test_the_operation_leaves_maya_in_object_mode_if_it_found_it_there():
    """Aztek switches to component mode when a command selects a component
    and stays there: after dropping a shape the user was picking CVs."""
    scene = _Scene([])
    undo.open_undo_chunk(scene, "Drop Control")
    scene.object_mode = False  # what Aztek did on its own
    scene.selection = ["|Circle_CTRL"]
    scene.nodes.add("|Circle_CTRL")
    undo.close_undo_chunk(scene)

    assert scene.object_mode is True
    assert scene.selection == ["|Circle_CTRL"]


def test_component_mode_the_user_chose_is_left_alone():
    scene = _Scene(["|ctl|ctlShape.cv[2]"])
    scene.object_mode = False

    _operate(scene, ["|ctl|ctlShape.cv[2]"])

    assert scene.object_mode is False
    assert ("selectMode", True) not in scene.calls
