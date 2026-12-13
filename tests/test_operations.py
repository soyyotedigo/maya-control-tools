"""Tests for operations.py — no Maya required.

Uses ``patch("control_me.maya.operations.cmds")`` to mock the module-level
``cmds`` reference inside operations.py, so the tests run without a
live Maya session.
"""
from __future__ import annotations

from unittest.mock import ANY, MagicMock, patch

import pytest

# Inject the Maya mock before importing anything that references maya.cmds.
import control_me.compat

control_me.compat.ensure_maya_mock()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _cmds(**overrides) -> MagicMock:
    """Build a MagicMock for maya.cmds with sensible per-test defaults."""
    m = MagicMock()
    m.polyInfo.return_value = ["EDGE 0: 0 1"]
    m.createNode.return_value = "ctrl_tmp"
    m.polyToCurve.return_value = ["curve1"]
    m.pointPosition.return_value = [0.0, 0.0, 0.0]
    m.listRelatives.return_value = ["shapeA"]
    m.ls.return_value = ["shapeA.cv[0]", "shapeA.cv[1]"]
    m.xform.return_value = [0.0, 0.0, 0.0]
    m.exactWorldBoundingBox.return_value = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
    m.undoInfo.return_value = None
    for k, v in overrides.items():
        setattr(m, k, v)
    return m


def _cv_store(mock: MagicMock, cvs: dict, pivot=(0.0, 0.0, 0.0),
              scale_pivot=None) -> dict:
    """Fake CV storage on ``mock``: ``cvs`` maps shape -> list of (x, y, z).

    Answers ``xform`` queries for one CV (``shape.cv[i]``), every CV in one
    flat list (``shape.cv[*]``), ``rotatePivot`` (``pivot``) and
    ``scalePivot`` (``scale_pivot``, else ``pivot``); records per-CV ``xform``
    writes and bulk ``setAttr("shape.cv[a:b]", *flat)`` writes. Returns the
    writes, keyed ``"shape.cv[i]"``.
    """
    writes: dict[str, list] = {}

    def xform(target, **kw):
        if kw.get("rotatePivot"):
            return list(pivot)
        if kw.get("scalePivot"):
            return list(pivot if scale_pivot is None else scale_pivot)
        shape, index = str(target).split(".cv[")
        index = index.rstrip("]")
        if kw.get("query"):
            if index == "*":
                return [v for p in cvs[shape] for v in p]
            return list(cvs[shape][int(index)])
        writes[str(target)] = list(kw["translation"])

    def set_attr(target, *values, **kw):
        shape, span = str(target).split(".cv[")
        start, end = (int(v) for v in span.rstrip("]").split(":"))
        for n, i in enumerate(range(start, end + 1)):
            writes[f"{shape}.cv[{i}]"] = list(values[3 * n:3 * n + 3])

    mock.xform.side_effect = xform
    mock.setAttr.side_effect = set_attr
    return writes


# ---------------------------------------------------------------------------
# 1. undo_chunk
# ---------------------------------------------------------------------------

class TestUndoChunk:
    def test_opens_and_closes_when_in_maya(self):
        from control_me.maya.operations import undo_chunk
        mock = _cmds()
        with patch("control_me.maya.operations.undo.cmds", mock), \
             patch("control_me.compat.is_maya", return_value=True), \
             patch("control_me.compat.MAYA_AVAILABLE", True):
            with undo_chunk("TestChunk"):
                pass
        mock.undoInfo.assert_any_call(openChunk=True, chunkName="TestChunk")
        mock.undoInfo.assert_any_call(closeChunk=True)

    def test_noop_outside_maya(self):
        from control_me.maya.operations import undo_chunk
        mock = _cmds()
        with patch("control_me.maya.operations.undo.cmds", mock), \
             patch("control_me.compat.MAYA_AVAILABLE", False):
            with undo_chunk("TestChunk"):
                pass
        mock.undoInfo.assert_not_called()

    def test_closes_even_on_exception(self):
        from control_me.maya.operations import undo_chunk
        mock = _cmds()
        with patch("control_me.maya.operations.undo.cmds", mock), \
             patch("control_me.compat.MAYA_AVAILABLE", True):
            with pytest.raises(RuntimeError):
                with undo_chunk("TestChunk"):
                    raise RuntimeError("boom")
        mock.undoInfo.assert_any_call(closeChunk=True)


# ---------------------------------------------------------------------------
# 2. group_connected_edges
# ---------------------------------------------------------------------------

class TestGroupConnectedEdges:
    def test_single_chain_returns_one_group(self):
        from control_me.maya.operations import group_connected_edges
        edges = ["mesh.e[0]", "mesh.e[1]", "mesh.e[2]"]
        mock = _cmds()
        # v0-v1-v2-v3: one connected chain
        mock.polyInfo.return_value = [
            "EDGE 0: 0 1",
            "EDGE 1: 1 2",
            "EDGE 2: 2 3",
        ]
        with patch("control_me.maya.operations.edge_helpers.cmds", mock):
            groups = group_connected_edges(edges)
        assert len(groups) == 1
        assert set(groups[0]) == set(edges)

    def test_two_disconnected_chains(self):
        from control_me.maya.operations import group_connected_edges
        edges = ["mesh.e[0]", "mesh.e[1]", "mesh.e[5]", "mesh.e[6]"]
        mock = _cmds()
        mock.polyInfo.return_value = [
            "EDGE 0: 0 1",   # chain A
            "EDGE 1: 1 2",   # chain A
            "EDGE 5: 10 11", # chain B
            "EDGE 6: 11 12", # chain B
        ]
        with patch("control_me.maya.operations.edge_helpers.cmds", mock):
            groups = group_connected_edges(edges)
        assert len(groups) == 2

    def test_empty_edge_list(self):
        from control_me.maya.operations import group_connected_edges
        mock = _cmds()
        mock.polyInfo.return_value = []
        with patch("control_me.maya.operations.edge_helpers.cmds", mock):
            groups = group_connected_edges([])
        assert groups == []


# ---------------------------------------------------------------------------
# 3. group_has_branching
# ---------------------------------------------------------------------------

class TestGroupHasBranching:
    def _side_effect(self, info_map):
        """Return a polyInfo side effect that maps edge str → info list."""
        def _fn(edge, **kwargs):
            return info_map[edge]
        return _fn

    def test_false_for_simple_path(self):
        from control_me.maya.operations import group_has_branching
        edges = ["mesh.e[0]", "mesh.e[1]", "mesh.e[2]"]
        mock = _cmds()
        mock.polyInfo.side_effect = self._side_effect({
            "mesh.e[0]": ["EDGE 0: 0 1"],
            "mesh.e[1]": ["EDGE 1: 1 2"],
            "mesh.e[2]": ["EDGE 2: 2 3"],
        })
        with patch("control_me.maya.operations.edge_helpers.cmds", mock):
            assert group_has_branching(edges) is False

    def test_true_when_vertex_shared_by_three_edges(self):
        from control_me.maya.operations import group_has_branching
        # v1 appears 3 times → branching
        edges = ["mesh.e[0]", "mesh.e[1]", "mesh.e[2]"]
        mock = _cmds()
        mock.polyInfo.side_effect = self._side_effect({
            "mesh.e[0]": ["EDGE 0: 0 1"],
            "mesh.e[1]": ["EDGE 1: 1 2"],
            "mesh.e[2]": ["EDGE 2: 1 3"],  # v1 appears a third time
        })
        with patch("control_me.maya.operations.edge_helpers.cmds", mock):
            assert group_has_branching(edges) is True


# ---------------------------------------------------------------------------
# 4. create_control_from_curves
# ---------------------------------------------------------------------------

class TestCreateControlFromCurves:
    def test_captures_shapes_from_each_transform(self):
        from control_me.maya.operations import create_control_from_curves

        mock_ctrl = MagicMock()
        # Two segments that don't touch, so the linear merge keeps both.
        mock_ctrl.get_all_shapes_data.side_effect = [
            [{"cv_positions": [[0, 0, 0], [1, 0, 0]], "degree": 1}],
            [{"cv_positions": [[5, 0, 0], [6, 0, 0]], "degree": 1}],
        ]

        with patch("control_me.maya.operations.create.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            ctrl, shapes = create_control_from_curves(["transform1", "transform2"])

        assert len(shapes) == 2  # one shape per transform
        assert ctrl is mock_ctrl  # first transform's Control instance

    def test_merges_per_edge_linear_shapes(self):
        """A control made of one 2-CV curve per edge is saved as one shape."""
        from control_me.maya.operations import create_control_from_curves

        square = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 0)]
        mock_ctrl = MagicMock()
        mock_ctrl.get_all_shapes_data.return_value = [
            {"cv_positions": [a, b], "degree": 1, "knots": [0, 1], "form": 0, "color": None}
            for a, b in zip(square, square[1:])
        ]

        with patch("control_me.maya.operations.create.Control", return_value=mock_ctrl):
            _, shapes = create_control_from_curves(["ctl"])

        assert len(shapes) == 1
        assert len(shapes[0]["cv_positions"]) == 5

    def test_empty_list_returns_none_ctrl(self):
        from control_me.maya.operations import create_control_from_curves

        with patch("control_me.maya.operations.create.Control"):
            ctrl, shapes = create_control_from_curves([])

        assert ctrl is None
        assert shapes == []


# ---------------------------------------------------------------------------
# 5. create_control_from_edges
# ---------------------------------------------------------------------------

class TestCreateControlFromEdges:
    def test_raises_when_all_groups_fail(self):
        from control_me.maya.operations import create_control_from_edges
        edges = ["mesh.e[0]"]
        mock = _cmds()
        # polyInfo for group_connected_edges
        mock.polyInfo.return_value = ["EDGE 0: 0 1"]
        # group_has_branching: returns False so polyToCurve path is taken
        mock.polyToCurve.side_effect = Exception("fail")
        mock.listRelatives.return_value = []

        # edge_helpers too: under a real host (aztekpy) its own cmds is live
        # and answered "no object named mesh".
        with patch("control_me.maya.operations.create.cmds", mock), \
             patch("control_me.maya.operations.edge_helpers.cmds", mock), \
             patch("control_me.maya.operations.create.Control"):
            with pytest.raises(RuntimeError, match="Could not convert"):
                create_control_from_edges(edges)

    def test_succeeds_with_non_branching_group(self):
        from control_me.maya.operations import create_control_from_edges
        edges = ["mesh.e[0]", "mesh.e[1]"]
        mock = _cmds()
        # group_connected_edges: two edges in one chain
        mock.polyInfo.return_value = [
            "EDGE 0: 0 1",
            "EDGE 1: 1 2",
        ]
        mock.polyToCurve.return_value = ["curve_node"]
        mock.listRelatives.return_value = ["shapeA"]

        mock_ctrl = MagicMock()
        mock_ctrl.get_all_shapes_data.return_value = [
            {"cv_positions": [[0, 0, 0], [1, 0, 0]], "degree": 1}
        ]

        with patch("control_me.maya.operations.create.cmds", mock), \
             patch("control_me.maya.operations.edge_helpers.cmds", mock), \
             patch("control_me.maya.operations.create.Control", return_value=mock_ctrl):
            ctrl, shapes = create_control_from_edges(edges)

        assert ctrl is mock_ctrl
        assert len(shapes) == 1


# ---------------------------------------------------------------------------
# 6. replace_control
# ---------------------------------------------------------------------------

@pytest.fixture
def curve_io():
    """Stand in for the parts of replace_control only real Maya can do:
    reading and rewriting a curve's geometry, and the deformer check. The
    real behaviour is covered by tests/maya/test_replace_keeps_rig.py.
    Yields the list of shapes rewritten in place."""
    written = []
    with patch("control_me.maya.operations.replace.driven_reason", return_value=None), \
         patch("control_me.maya.curve_swap.curve_data", side_effect=lambda shape: shape), \
         patch("control_me.maya.curve_swap.write_curve",
               side_effect=lambda shape, data: written.append(shape)):
        yield written


@pytest.fixture
def no_real_host():
    """Keep replace_control's calls outside ``replace.cmds`` off the host.

    Its OpenMaya read of the new CVs and ``color``'s own ``cmds``: outside
    Maya both are module-wide mocks, so these tests never noticed them;
    under a host whose API works without an initialized session (aztekpy)
    they looked the fake node names up and raised "Object does not exist" /
    "no node named 'oldShape'". No CVs read means replace falls back to the
    mocked Control's ``get_max_dimension`` -- what the tests already set up.
    """
    with patch("control_me.maya.operations.replace.om2_utils.get_nurbs_cv_positions",
               return_value=[]), \
         patch("control_me.maya.color.cmds", MagicMock()):
        yield


@pytest.mark.usefixtures("curve_io", "no_real_host")
class TestReplaceControl:
    def test_swaps_shapes(self):
        from control_me.maya.operations import replace_control

        mock = _cmds()
        mock.listRelatives.return_value = ["oldShape"]
        mock.ls.return_value = ["oldShape.cv[0]"]
        mock.xform.return_value = [0.0, 0.0, 0.0]
        mock.exactWorldBoundingBox.return_value = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]

        shape = {
            "label": "my_shape",
            "cv_data": "[[0,0,0],[1,0,0]]",
            "degree": 1,
            "knots": None,
            "color": None,
        }

        mock_ctrl_inst = MagicMock()
        mock_ctrl_inst.get_max_dimension.return_value = 1.0

        with patch("control_me.maya.operations.replace.cmds", mock), \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl_inst
            MockControl.create_from_db.return_value = "temp_node"
            replace_control("my_ctrl", shape)

        # Old shapes should have been deleted
        mock.delete.assert_called()

    def test_only_rewrites_curve_shapes_not_a_mesh_on_the_same_transform(self, curve_io):
        """The analysis looked at curves only, but the swap deleted every
        shape under the transform -- a mixed transform lost its mesh."""
        from control_me.maya.operations import replace_control

        mock = _cmds()

        def list_relatives(node, **kw):
            if node == "temp_node":
                return ["tempShape"]
            if kw.get("type") == "nurbsCurve":
                return ["|my_ctrl|curveShape"]
            return ["|my_ctrl|curveShape", "|my_ctrl|meshShape"]

        mock.listRelatives.side_effect = list_relatives
        mock.ls.return_value = ["curveShape.cv[0]"]
        mock.getAttr.return_value = 0  # not an intermediate "Orig" shape

        shape = {"label": "s", "cv_data": "[[0,0,0],[1,0,0]]", "degree": 1,
                 "knots": None, "color": None}
        mock_ctrl = MagicMock()
        mock_ctrl.get_max_dimension.return_value = 1.0

        with patch("control_me.maya.operations.replace.cmds", mock), \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            MockControl.create_from_db.return_value = "temp_node"
            replace_control("|my_ctrl", shape)

        deleted = [
            item
            for call in mock.delete.call_args_list
            if not call.kwargs.get("constructionHistory")
            for arg in call.args
            for item in (arg if isinstance(arg, list) else [arg])
        ]
        assert curve_io == ["|my_ctrl|curveShape"]
        assert "|my_ctrl|meshShape" not in deleted
        assert "|my_ctrl|meshShape" not in curve_io

    def test_applies_color_when_stored(self):
        from control_me.maya.operations import replace_control

        mock = _cmds()
        mock.listRelatives.return_value = ["oldShape"]
        mock.getAttr.return_value = False  # not an intermediate curve
        mock.ls.return_value = ["oldShape.cv[0]"]
        mock.xform.return_value = [0.0, 0.0, 0.0]
        mock.exactWorldBoundingBox.return_value = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]

        shape = {
            "label": "colored",
            "cv_data": "[[0,0,0],[1,0,0]]",
            "degree": 1,
            "knots": None,
            "color": "[1.0, 0.5, 0.0]",
        }

        mock_ctrl = MagicMock()
        mock_ctrl.get_max_dimension.return_value = 1.0

        with patch("control_me.maya.operations.replace.cmds", mock), \
             patch("control_me.maya.operations.replace.color") as color_mod, \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            MockControl.create_from_db.return_value = "temp_node"
            replace_control("my_ctrl", shape)

        # The decoded rgb goes onto the control's curve shapes only.
        color_mod.set_override_rgb.assert_called_once_with(["oldShape"], (1.0, 0.5, 0.0))

    def test_replace_color_false_preserves_rgb_override(self):
        """When replace_color=False, the full set of color override attrs is
        re-applied via setAttr — covers both RGB and index-based colors."""
        from control_me.maya.operations import replace_control

        mock = _cmds()
        mock.listRelatives.return_value = ["oldShape"]
        mock.ls.return_value = ["oldShape.cv[0]"]
        mock.xform.return_value = [0.0, 0.0, 0.0]
        mock.exactWorldBoundingBox.return_value = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
        # Original control: green RGB override.
        mock.getAttr.side_effect = lambda attr: {
            "oldShape.overrideEnabled":   True,
            "oldShape.overrideRGBColors": True,
            "oldShape.overrideColor":     0,
            "oldShape.overrideColorR":    0.0,
            "oldShape.overrideColorG":    1.0,
            "oldShape.overrideColorB":    0.0,
        }.get(attr, 0)

        shape = {
            "label": "circle",
            "cv_data": "[[0,0,0],[1,0,0]]",
            "degree": 1,
            "knots": None,
            "color": "[1.0, 0.0, 0.0]",  # library red — must NOT be applied
        }

        mock_ctrl = MagicMock()
        mock_ctrl.get_max_dimension.return_value = 1.0

        with patch("control_me.maya.operations.replace.cmds", mock), \
             patch("control_me.maya.color.cmds", mock), \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            MockControl.create_from_db.return_value = "temp_node"
            replace_control("my_ctrl", shape, replace_color=False)

        # Library color must NOT have been applied via ctrl.set_color.
        mock_ctrl.set_color.assert_not_called()
        # Green channel must have been written back via setAttr.
        mock.setAttr.assert_any_call("oldShape.overrideColorG", 1.0)

    def test_replace_color_false_preserves_index_override(self):
        """Index-based colors (overrideRGBColors=False) are also preserved."""
        from control_me.maya.operations import replace_control

        mock = _cmds()
        mock.listRelatives.return_value = ["oldShape"]
        mock.ls.return_value = ["oldShape.cv[0]"]
        mock.xform.return_value = [0.0, 0.0, 0.0]
        mock.exactWorldBoundingBox.return_value = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
        # Index-based yellow (index 17 in Maya's palette).
        mock.getAttr.side_effect = lambda attr: {
            "oldShape.overrideEnabled":   True,
            "oldShape.overrideRGBColors": False,
            "oldShape.overrideColor":     17,
            "oldShape.overrideColorR":    0.0,
            "oldShape.overrideColorG":    0.0,
            "oldShape.overrideColorB":    0.0,
        }.get(attr, 0)

        shape = {
            "label": "box",
            "cv_data": "[[0,0,0],[1,0,0]]",
            "degree": 1,
            "knots": None,
            "color": None,
        }

        mock_ctrl = MagicMock()
        mock_ctrl.get_max_dimension.return_value = 1.0

        with patch("control_me.maya.operations.replace.cmds", mock), \
             patch("control_me.maya.color.cmds", mock), \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            MockControl.create_from_db.return_value = "temp_node"
            replace_control("my_ctrl", shape, replace_color=False)

        mock_ctrl.set_color.assert_not_called()
        mock.setAttr.assert_any_call("oldShape.overrideColor", 17)

    def test_replace_name_renames_node(self):
        """When replace_name=True, the transform is renamed to the shape
        label, and the final path is resolved through the node's own
        UUID -- not parsed out of cmds.rename()'s return value (see the
        rename block's own comment for why that used to break)."""
        from control_me.maya.operations import replace_control

        mock = _cmds()
        mock.listRelatives.return_value = ["oldShape"]
        mock.xform.return_value = [0.0, 0.0, 0.0]
        mock.exactWorldBoundingBox.return_value = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
        mock.rename.return_value = "arrow_CTRL"
        mock.listAttr.return_value = None         # not a rig control:
        mock.listConnections.return_value = None  # nothing to protect

        def ls_side_effect(*args, **kwargs):
            if kwargs.get("uuid"):
                return ["UUID-1234-5678"]
            if args and args[0] == "UUID-1234-5678" and kwargs.get("long"):
                return ["arrow_CTRL"]
            return ["oldShape.cv[0]"]

        mock.ls.side_effect = ls_side_effect

        shape = {
            "label": "arrow CTRL",
            "cv_data": "[[0,0,0],[1,0,0]]",
            "degree": 1,
            "knots": None,
            "color": None,
        }

        mock_ctrl = MagicMock()
        mock_ctrl.get_max_dimension.return_value = 1.0

        with patch("control_me.maya.operations.replace.cmds", mock), \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            MockControl.create_from_db.return_value = "temp_node"
            final = replace_control("old_node", shape, replace_name=True)

        assert _transform_renames(mock, "old_node") == [("old_node", "arrow_CTRL")]
        assert final == "arrow_CTRL"

    def test_replace_name_resolves_via_uuid_even_when_rename_returns_a_partial_path(self):
        """Reported live: renaming to a name that collides with another
        node elsewhere in the scene (a mirrored/duplicated rig hierarchy
        easily has one) made cmds.rename() return an ambiguous, partial
        "parent|leaf" string instead of a bare short name. Concatenating
        the OLD parent path onto that (the previous approach) produced a
        doubled, nonexistent path -- the node itself renamed fine, but
        the caller's own reselect of the fabricated path then raised
        ValueError: No object matches name, killing the whole batch.
        Resolving through the node's own UUID sidesteps rename()'s
        return value entirely, so it can't matter what shape it comes
        back in."""
        from control_me.maya.operations import replace_control

        mock = _cmds()
        mock.listRelatives.return_value = ["oldShape"]
        mock.xform.return_value = [0.0, 0.0, 0.0]
        mock.exactWorldBoundingBox.return_value = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
        mock.rename.return_value = "some_group|my_control_7"  # ambiguous/partial
        mock.listAttr.return_value = None
        mock.listConnections.return_value = None

        def ls_side_effect(*args, **kwargs):
            if kwargs.get("uuid"):
                return ["UUID-ABC"]
            if args and args[0] == "UUID-ABC" and kwargs.get("long"):
                return ["|root|some_group|my_control_7"]
            return ["oldShape.cv[0]"]

        mock.ls.side_effect = ls_side_effect

        shape = {
            "label": "my_control 7",
            "cv_data": "[[0,0,0],[1,0,0]]",
            "degree": 1,
            "knots": None,
            "color": None,
        }
        mock_ctrl = MagicMock()
        mock_ctrl.get_max_dimension.return_value = 1.0

        with patch("control_me.maya.operations.replace.cmds", mock), \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            MockControl.create_from_db.return_value = "temp_node"
            final = replace_control("|root|other_group|old_node", shape, replace_name=True)

        assert final == "|root|some_group|my_control_7"

    @staticmethod
    def _replace_named(node, user_attrs=None, outgoing=None):
        from control_me.maya.operations import replace_control

        mock = _cmds()
        mock.listRelatives.return_value = ["oldShape"]
        mock.ls.return_value = ["oldShape.cv[0]"]
        mock.xform.return_value = [0.0, 0.0, 0.0]
        mock.exactWorldBoundingBox.return_value = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]
        mock.listAttr.return_value = user_attrs
        mock.listConnections.return_value = outgoing
        shape = {"label": "curve2", "cv_data": "[[0,0,0],[1,0,0]]", "degree": 1,
                 "knots": None, "color": None}
        mock_ctrl = MagicMock()
        mock_ctrl.get_max_dimension.return_value = 1.0
        with patch("control_me.maya.operations.replace.cmds", mock), \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            MockControl.create_from_db.return_value = "temp_node"
            final = replace_control(node, shape, replace_name=True)
        return mock, final

    def test_replace_name_keeps_a_side_named_rig_control_s_name(self, caplog):
        """Reported live: Replace with "Replace name" renamed the face rig's
        L_eyebrow_mid_ctl to the library label "curve2". It lost its L_
        token, so Mirror could no longer find R_eyebrow_mid_ctl."""
        import logging

        with caplog.at_level(logging.WARNING, logger="controlme"):
            mock, final = self._replace_named("|face|L_eyebrow_mid_ctl")

        assert _transform_renames(mock, "|face|L_eyebrow_mid_ctl") == []
        assert final == "|face|L_eyebrow_mid_ctl"
        assert "L_eyebrow_mid_ctl" in caplog.text
        assert "side token" in caplog.text

    @pytest.mark.parametrize("attrs,outgoing,reason", [
        (["followEyeBrowInner"], None, "custom attributes"),
        (None, ["EyeBrowMid1JointMM"], "connections"),
    ])
    def test_replace_name_keeps_the_name_of_a_wired_control(self, caplog, attrs,
                                                            outgoing, reason):
        """A centre control has no side token, but custom attributes or
        outgoing connections still mark it as part of a rig."""
        import logging

        with caplog.at_level(logging.WARNING, logger="controlme"):
            mock, _ = self._replace_named("|face|C_jaw_ctl", attrs, outgoing)

        assert _transform_renames(mock, "|face|C_jaw_ctl") == []
        assert reason in caplog.text

    def test_replace_name_false_skips_rename(self):
        from control_me.maya.operations import replace_control

        mock = _cmds()
        mock.listRelatives.return_value = ["oldShape"]
        mock.ls.return_value = ["oldShape.cv[0]"]
        mock.xform.return_value = [0.0, 0.0, 0.0]
        mock.exactWorldBoundingBox.return_value = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]

        shape = {"label": "circle", "cv_data": "[[0,0,0]]", "degree": 1, "knots": None, "color": None}
        mock_ctrl = MagicMock()
        mock_ctrl.get_max_dimension.return_value = 1.0

        with patch("control_me.maya.operations.replace.cmds", mock), \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            MockControl.create_from_db.return_value = "temp_node"
            final = replace_control("my_ctrl", shape, replace_name=False)

        assert _transform_renames(mock, "my_ctrl") == []
        assert final == "my_ctrl"


# ---------------------------------------------------------------------------
# 6b. replace_controls_in_selection
# ---------------------------------------------------------------------------

def _transform_renames(mock, node):
    """The ``cmds.rename`` calls that renamed the transform *node* itself --
    Replace also renames the new shapes after it."""
    return [tuple(c.args) for c in mock.rename.call_args_list if c.args[0] == node]


# Maya's defaults: these drawing overrides are on until something turns them off.
_OVERRIDES_ON_BY_DEFAULT = {"overrideVisibility", "overrideShading",
                            "overrideTexturing", "overridePlayback"}


class _FakeScene:
    """Just enough of a Maya scene for replace_control to swap shapes in:
    which shapes hang under which transform, their override attrs, renames
    and deletes. ``cmds`` is a MagicMock whose relevant calls read and write
    this state."""

    def __init__(self, node, old_shapes, new_shapes, transform_override=None,
                 new_shape_colors=()):
        self.parents = {node: list(old_shapes), "temp_node": list(new_shapes)}
        self.attrs = {}
        for sh in new_shape_colors:  # library per-curve colours
            self.attrs[f"{sh}.overrideEnabled"] = True
            self.attrs[f"{sh}.overrideRGBColors"] = True
        if transform_override:
            for attr, value in transform_override.items():
                self.attrs[f"{node}.{attr}"] = value
        self.node = node
        self.cmds = _cmds()
        m = self.cmds
        m.listRelatives.side_effect = self._list_relatives
        m.parent.side_effect = self._parent
        m.delete.side_effect = self._delete
        m.rename.side_effect = self._rename
        m.getAttr.side_effect = lambda plug, **k: self.attrs.get(
            plug, plug.rpartition(".")[2] in _OVERRIDES_ON_BY_DEFAULT)
        m.setAttr.side_effect = self._set_attr
        m.listAttr.return_value = None
        m.listConnections.return_value = None
        m.ls.side_effect = self._ls

    def _leaf(self, path):
        return path.rpartition("|")[2]

    def _list_relatives(self, node, **kw):
        if kw.get("parent"):
            return [p for p, kids in self.parents.items() if node in kids]
        return list(self.parents.get(node, []))

    def _parent(self, sh, dst, **kw):
        for kids in self.parents.values():
            if sh in kids:
                kids.remove(sh)
        new = f"{dst}|{self._leaf(sh)}"
        self.parents.setdefault(dst, []).append(new)
        for key in [k for k in self.attrs if k.startswith(sh + ".")]:
            self.attrs[new + key[len(sh):]] = self.attrs.pop(key)
        return [new]

    def _delete(self, target, **kw):
        if kw.get("constructionHistory"):
            return  # a curve's history: nothing to bake in this fake
        for t in (target if isinstance(target, list) else [target]):
            self.parents.pop(t, None)
            for kids in self.parents.values():
                if t in kids:
                    kids.remove(t)

    def _rename(self, old, new):
        if old in self.parents:  # a transform
            parent_path = old.rpartition("|")[0]
            new_path = f"{parent_path}|{new}" if parent_path else new
            kids = self.parents.pop(old)
            self.parents[new_path] = [f"{new_path}|{self._leaf(k)}" for k in kids]
            self.node = new_path
            return new
        for owner, kids in self.parents.items():
            if old in kids:
                kids[kids.index(old)] = f"{owner}|{new}"
                for key in [k for k in self.attrs if k.startswith(old + ".")]:
                    self.attrs[f"{owner}|{new}" + key[len(old):]] = self.attrs.pop(key)
        return new

    def _set_attr(self, plug, *values, **kw):
        self.attrs[plug] = values[0] if len(values) == 1 else values

    def _ls(self, *a, **kw):
        if kw.get("uuid"):
            return ["UUID"]
        if a and a[0] == "UUID":
            return [self.node]
        if kw.get("long") and a:  # the path parent() returned
            return list(a[0]) if isinstance(a[0], list) else [a[0]]
        return []

    def shape_names(self):
        return [self._leaf(s) for s in self.parents[self.node]]

    def run(self, shape, **kw):
        from control_me.maya.operations import replace_control

        mock_ctrl = MagicMock()
        mock_ctrl.get_max_dimension.return_value = 1.0
        # OpenMaya too: under aztekpy it is real, and looked "temp_node" up.
        with patch("control_me.maya.operations.replace.cmds", self.cmds), \
             patch("control_me.maya.color.cmds", self.cmds), \
             patch("control_me.maya.operations.replace.om2_utils.get_nurbs_cv_positions",
                   return_value=[]), \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            MockControl.create_from_db.return_value = "temp_node"
            return replace_control(self.node, shape, **kw)


_THREE_CURVES = ["|temp_node|curveShape1", "|temp_node|curveShape2",
                 "|temp_node|curveShape3"]
_PLAIN = {"label": "arrow", "cv_data": "[[0,0,0],[1,0,0]]", "degree": 1,
          "knots": None, "color": None}


@pytest.mark.usefixtures("curve_io")
class TestReplaceNamesAndColors:
    def test_several_new_curves_are_numbered_after_the_control(self):
        """Reported live: the new shapes kept the library's own names
        (curveShape1...) instead of following the control."""
        scene = _FakeScene("|g|L_arm_ctl", ["|g|L_arm_ctl|L_arm_ctlShape"], _THREE_CURVES)

        scene.run(_PLAIN, replace_name=False, replace_color=False)

        assert scene.shape_names() == [
            "L_arm_ctlShape1", "L_arm_ctlShape2", "L_arm_ctlShape3"]

    def test_a_single_new_curve_is_named_like_maya_names_it(self):
        scene = _FakeScene("|g|L_arm_ctl", ["|g|L_arm_ctl|oldShape"],
                           ["|temp_node|Circle_CTRLShape"])

        scene.run(_PLAIN, replace_name=False)

        assert scene.shape_names() == ["L_arm_ctlShape"]

    def test_shapes_follow_the_new_name_when_the_control_is_renamed(self):
        scene = _FakeScene("|g|curve7", ["|g|curve7|curveShape7"],
                           ["|temp_node|curveShape1"])

        final = scene.run(_PLAIN, replace_name=True)

        assert final == "|g|arrow"
        assert scene.shape_names() == ["arrowShape"]

    def test_replace_color_clears_a_transform_colour_the_library_lacks(self):
        """Reported live: with Replace color on and a library shape without
        colour, a control coloured on its transform stayed coloured."""
        scene = _FakeScene("|g|L_arm_ctl", ["|g|L_arm_ctl|oldShape"],
                           ["|temp_node|curveShape1"],
                           transform_override={"overrideEnabled": True,
                                               "overrideRGBColors": True})

        scene.run(_PLAIN, replace_color=True)

        assert scene.attrs["|g|L_arm_ctl.overrideRGBColors"] in (0, False)
        assert scene.attrs["|g|L_arm_ctl.overrideColor"] == 0
        assert not scene.attrs.get("|g|L_arm_ctl|L_arm_ctlShape.overrideEnabled")

    def test_replace_color_off_drops_library_curve_colours(self):
        """Reported live: with Replace color off, a combined library shape
        still painted its own per-curve colours on an uncoloured control."""
        scene = _FakeScene("|g|L_arm_ctl", ["|g|L_arm_ctl|oldShape"], _THREE_CURVES,
                           new_shape_colors=_THREE_CURVES)

        scene.run(_PLAIN, replace_color=False)

        for name in scene.shape_names():
            assert not scene.attrs.get(f"|g|L_arm_ctl|{name}.overrideEnabled"), name


class TestSelectedComponents:
    """In Aztek every move/rotate/scale of CVs leaves those CVs selected, and
    its listRelatives refuses a component outright: the second Rotate 90
    click failed with "no object named ctl.cv[0:7]"."""

    def test_selected_cvs_count_as_their_control(self):
        from control_me.maya.operations._selection import selected_transforms

        mock = _cmds()

        def ls(*args, **kwargs):
            if kwargs.get("transforms"):
                return []
            if kwargs.get("objectsOnly"):
                return ["|ctl|ctlShape"]
            return ["|ctl|ctlShape.cv[0:7]"]

        def list_relatives(node, **kwargs):
            if "." in node:
                raise RuntimeError("listRelatives: no object named %s" % node)
            return ["|ctl"]

        mock.ls.side_effect = ls
        mock.listRelatives.side_effect = list_relatives

        assert selected_transforms(mock) == ["ctl"]

    def test_aztek_cvs_resolve_to_their_control_not_its_parent(self):
        """Aztek's objectsOnly turns "ctl.cv[0:7]" into the TRANSFORM, where
        Maya gives the shape. Taken for a shape, it climbed to the parent:
        Replace on the elbow's CVs changed the upper arm."""
        from control_me.maya.operations._selection import selected_transforms

        mock = _cmds()

        def ls(*args, **kwargs):
            # The host filters by type AFTER the objectsOnly conversion.
            converted = ["|arm|elbow"] if kwargs.get("objectsOnly") else []
            if kwargs.get("transforms"):
                return converted
            return converted or ["|arm|elbow.cv[0:7]"]

        mock.ls.side_effect = ls
        mock.listRelatives.return_value = ["|arm"]

        assert selected_transforms(mock) == ["elbow"]


class TestSelectedTransforms:
    """Reported live: a user's real Maya selection can land on a
    control's SHAPE node instead of its transform -- confirmed against
    an actual rig, where an Outliner click left a nurbsCurve shape
    selected under its transform. Every operation that used to filter
    with plain ``cmds.ls(selection=True, transforms=True)`` silently
    dropped that shape, reading as "I selected my controls and nothing
    happened" rather than an error. selected_transforms() promotes a
    selected shape to its parent transform instead.
    """

    def test_a_plain_transform_selection_is_unchanged(self):
        from control_me.maya.operations._selection import selected_transforms

        mock = _cmds()
        mock.ls.return_value = ["ctrl_a", "ctrl_b"]

        result = selected_transforms(mock)

        assert result == ["ctrl_a", "ctrl_b"]
        mock.listRelatives.assert_not_called()

    def test_a_selected_shape_is_promoted_to_its_parent_transform(self):
        from control_me.maya.operations._selection import selected_transforms

        mock = _cmds()

        def ls_side_effect(*args, **kwargs):
            if kwargs.get("transforms"):
                return []  # nothing is DIRECTLY a transform
            return ["my_control_7|curveShape35"]

        mock.ls.side_effect = ls_side_effect
        mock.nodeType.return_value = "nurbsCurve"
        mock.listRelatives.return_value = ["my_control_7"]

        result = selected_transforms(mock)

        assert result == ["my_control_7"]
        mock.listRelatives.assert_called_with(
            "my_control_7|curveShape35", parent=True, fullPath=True, type="transform"
        )

    def test_two_shapes_under_the_same_transform_deduplicate(self):
        from control_me.maya.operations._selection import selected_transforms

        mock = _cmds()

        def ls_side_effect(*args, **kwargs):
            if kwargs.get("transforms"):
                return []
            return ["ctrl|shapeA", "ctrl|shapeB"]

        mock.ls.side_effect = ls_side_effect
        mock.listRelatives.return_value = ["ctrl"]

        result = selected_transforms(mock)

        assert result == ["ctrl"]

    def test_a_shape_with_no_transform_parent_is_dropped_not_crashed(self):
        from control_me.maya.operations._selection import selected_transforms

        mock = _cmds()

        def ls_side_effect(*args, **kwargs):
            if kwargs.get("transforms"):
                return []
            return ["orphanShape"]

        mock.ls.side_effect = ls_side_effect
        mock.listRelatives.return_value = []

        assert selected_transforms(mock) == []

    def test_long_true_returns_full_paths_short_names_otherwise(self):
        from control_me.maya.operations._selection import selected_transforms

        mock = _cmds()
        mock.ls.return_value = ["grp|ctrl_a"]

        assert selected_transforms(mock, long=True) == ["grp|ctrl_a"]
        assert selected_transforms(mock, long=False) == ["ctrl_a"]


class TestSelectionHasCurveShapes:
    """selection_has_curve_shapes -- the cheap up-front check the UI uses
    to grey out Rotate/Scale/Move/Center-on-pivot instead of having them
    quietly do nothing (every CV op already skips a curveless transform
    one at a time, logged at warning -- silent to the user)."""

    def test_true_when_any_selected_transform_has_a_curve_shape(self):
        from control_me.maya.operations._selection import selection_has_curve_shapes

        mock = _cmds()
        mock.ls.return_value = ["ctrl_a"]
        mock.listRelatives.return_value = ["curveShape1"]

        assert selection_has_curve_shapes(mock) is True

    def test_false_with_nothing_selected(self):
        from control_me.maya.operations._selection import selection_has_curve_shapes

        mock = _cmds()
        mock.ls.return_value = []

        assert selection_has_curve_shapes(mock) is False

    def test_false_when_selection_has_no_curve_shapes(self):
        """A selected transform that exists but carries no nurbsCurve
        (e.g. a plain group, a mesh, a joint) must read as "nothing to
        act on", not crash or false-positive."""
        from control_me.maya.operations._selection import selection_has_curve_shapes

        mock = _cmds()
        mock.ls.return_value = ["empty_grp"]
        mock.listRelatives.return_value = []

        assert selection_has_curve_shapes(mock) is False

    def test_short_circuits_on_the_first_match(self):
        from control_me.maya.operations._selection import selection_has_curve_shapes

        mock = _cmds()
        mock.ls.return_value = ["ctrl_a", "ctrl_b"]
        mock.listRelatives.side_effect = [["curveShape1"], AssertionError("checked too far")]

        assert selection_has_curve_shapes(mock) is True


@pytest.mark.usefixtures("no_real_host")
class TestReplaceControlsInSelection:
    def test_replace_promotes_a_selected_shape_to_its_transform(self):
        """The exact scenario reported live: the user's real selection
        was a curve SHAPE node, not its transform -- Replace Control
        must still find and swap it, not silently do nothing."""
        from control_me.maya.operations import replace_controls_in_selection

        mock = _cmds()

        def ls_side_effect(*args, **kwargs):
            if kwargs.get("transforms"):
                return []
            return ["my_control_7|curveShape35"]

        mock.ls.side_effect = ls_side_effect
        mock.listRelatives.return_value = ["my_control_7"]
        mock.xform.return_value = [0.0, 0.0, 0.0]
        mock.exactWorldBoundingBox.return_value = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]

        shape = {
            "label": "circle",
            "cv_data": "[[0,0,0],[1,0,0]]",
            "degree": 1,
            "knots": None,
            "color": None,
        }
        mock_ctrl = MagicMock()
        mock_ctrl.get_max_dimension.return_value = 1.0

        with patch("control_me.maya.operations.replace.cmds", mock), \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            MockControl.create_from_db.return_value = "temp_node"
            count = replace_controls_in_selection(shape)

        assert count == 1
        mock.select.assert_called_with(["my_control_7"])

    def test_restores_maya_selection_after_replace(self):
        """Control.create_from_db auto-selects the temp node, then deleting it
        clears the selection. replace_controls_in_selection must restore the
        original selection so subsequent scale / rotate ops still work."""
        from control_me.maya.operations import replace_controls_in_selection

        mock = _cmds()
        mock.ls.return_value = ["arm_ctrl"]
        mock.listRelatives.return_value = ["oldShape"]
        mock.xform.return_value = [0.0, 0.0, 0.0]
        mock.exactWorldBoundingBox.return_value = [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]

        shape = {
            "label": "circle",
            "cv_data": "[[0,0,0],[1,0,0]]",
            "degree": 1,
            "knots": None,
            "color": None,
        }

        mock_ctrl = MagicMock()
        mock_ctrl.get_max_dimension.return_value = 1.0

        with patch("control_me.maya.operations.replace.cmds", mock), \
             patch("control_me.maya.operations.replace.Control") as MockControl:
            MockControl.return_value = mock_ctrl
            MockControl.create_from_db.return_value = "temp_node"
            replace_controls_in_selection(shape)

        mock.select.assert_called_with(["arm_ctrl"])

    def test_returns_zero_when_nothing_selected(self):
        from control_me.maya.operations import replace_controls_in_selection
        mock = _cmds()
        mock.ls.return_value = []

        with patch("control_me.maya.operations.replace.cmds", mock):
            assert replace_controls_in_selection({}) == 0

        mock.select.assert_not_called()


# ---------------------------------------------------------------------------
# 7. rotate_control_cvs
# ---------------------------------------------------------------------------

class TestRotateControlCvs:
    """Turned by hand about the rotate pivot -- where Maya's own ``rotate``
    of the CVs turns them -- and written with setAttr: in Aztek that command
    selects the CVs and turns them about another point."""

    def test_turns_every_cv_about_the_rotate_pivot(self):
        from control_me.maya.operations import rotate_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = ["curveShape1"]
        writes = _cv_store(mock, {"curveShape1": [(0.0, 1.0, 0.0), (0.0, 0.0, 1.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            rotate_control_cvs("my_ctrl", "x", 90.0)

        assert writes["curveShape1.cv[0]"] == pytest.approx([0.0, 0.0, 1.0])
        assert writes["curveShape1.cv[1]"] == pytest.approx([0.0, -1.0, 0.0])
        mock.rotate.assert_not_called()

    def test_y_axis_about_an_offset_pivot(self):
        from control_me.maya.operations import rotate_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = ["shape1"]
        writes = _cv_store(mock, {"shape1": [(2.0, 0.0, 0.0)]}, pivot=(1.0, 0.0, 0.0))

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            rotate_control_cvs("ctrl", "y", 90.0)

        assert writes["shape1.cv[0]"] == pytest.approx([1.0, 0.0, -1.0])

    def test_noop_when_no_shapes(self):
        from control_me.maya.operations import rotate_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = []

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            rotate_control_cvs("empty_ctrl", "z", 90.0)

        mock.rotate.assert_not_called()


# ---------------------------------------------------------------------------
# 8. scale_control_cvs
# ---------------------------------------------------------------------------

class TestScaleControlCvs:
    def test_scales_every_cv_about_the_scale_pivot(self):
        """About the scale pivot -- where Maya's own ``scale`` of the CVs
        scales them -- not the rotate pivot, and written with setAttr: in
        Aztek that command selects the CVs and scales about their centroid."""
        from control_me.maya.operations import scale_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = ["curveShape1"]
        writes = _cv_store(mock, {"curveShape1": [(1.0, 0.0, 0.0), (3.0, 2.0, 0.0)]},
                           pivot=(5.0, 5.0, 5.0), scale_pivot=(1.0, 0.0, 0.0))

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            scale_control_cvs("my_ctrl", 1.5)

        assert writes["curveShape1.cv[0]"] == pytest.approx([1.0, 0.0, 0.0])
        assert writes["curveShape1.cv[1]"] == pytest.approx([4.0, 3.0, 0.0])
        mock.scale.assert_not_called()

    def test_scale_down(self):
        from control_me.maya.operations import scale_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = ["shape1"]
        writes = _cv_store(mock, {"shape1": [(2.0, 2.0, 2.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            scale_control_cvs("ctrl", 0.5)

        assert writes["shape1.cv[0]"] == pytest.approx([1.0, 1.0, 1.0])

    def test_noop_when_no_shapes(self):
        from control_me.maya.operations import scale_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = []

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            scale_control_cvs("empty_ctrl", 2.0)

        mock.scale.assert_not_called()

    def test_axes_scales_only_listed_axes(self):
        """A gated scale leaves the omitted axes at 1.0."""
        from control_me.maya.operations import scale_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = ["shape1"]
        writes = _cv_store(mock, {"shape1": [(2.0, 2.0, 2.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            scale_control_cvs("ctrl", 2.0, axes="xz")

        assert writes["shape1.cv[0]"] == pytest.approx([4.0, 2.0, 4.0])

    def test_from_center_scales_about_centroid(self):
        """from_center moves CVs about their mean, leaving that point fixed."""
        from control_me.maya.operations import scale_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = ["shape1"]
        writes = _cv_store(mock, {"shape1": [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            scale_control_cvs("ctrl", 2.0, from_center=True)

        # centroid is (1, 0, 0); factor 2 reflects each CV to twice its offset
        assert writes["shape1.cv[0]"] == [-1.0, 0.0, 0.0]
        assert writes["shape1.cv[1]"] == [3.0, 0.0, 0.0]
        mock.scale.assert_not_called()  # never the pivot path

    def test_from_center_respects_axis_gate(self):
        """A gated from_center scale leaves omitted axes untouched."""
        from control_me.maya.operations import scale_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = ["shape1"]
        writes = _cv_store(mock, {"shape1": [(0.0, 2.0, 0.0), (2.0, 4.0, 0.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            scale_control_cvs("ctrl", 2.0, axes="x", from_center=True)

        # centroid (1, 3, 0); only X scales, Y/Z keep their original values
        assert writes["shape1.cv[0]"] == [-1.0, 2.0, 0.0]
        assert writes["shape1.cv[1]"] == [3.0, 4.0, 0.0]


# ---------------------------------------------------------------------------
# 9. scale_selected_cvs
# ---------------------------------------------------------------------------

class TestScaleSelectedCvs:
    def test_scales_each_selected_node(self):
        from control_me.maya.operations import scale_selected_cvs
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a", "ctrl_b"]
        mock.listRelatives.return_value = ["shape1"]
        _cv_store(mock, {"shape1": [(1.0, 0.0, 0.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            count = scale_selected_cvs(1.25)

        assert count == 2
        # one write per selected control (each had one shape)
        assert mock.setAttr.call_count == 2

    def test_returns_zero_when_nothing_selected(self):
        from control_me.maya.operations import scale_selected_cvs
        mock = _cmds()
        mock.ls.return_value = []

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            count = scale_selected_cvs(1.5)

        assert count == 0
        mock.scale.assert_not_called()

    def test_returns_zero_when_factor_is_identity(self):
        """A factor of 1.0 is a no-op — no scale calls and no chunk."""
        from control_me.maya.operations import scale_selected_cvs
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a"]

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            count = scale_selected_cvs(1.0)

        assert count == 0
        mock.scale.assert_not_called()

    def test_axes_forwarded_to_each_node(self):
        """A gated selection scale only touches the requested axes."""
        from control_me.maya.operations import scale_selected_cvs
        mock = _cmds()
        mock.ls.side_effect = lambda *a, **k: (
            ["ctrl_a"] if k.get("selection") else ["shape1.cv[0]"]
        )
        mock.listRelatives.return_value = ["shape1"]
        writes = _cv_store(mock, {"shape1": [(2.0, 2.0, 2.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            count = scale_selected_cvs(2.0, axes="z")

        assert count == 1
        assert writes["shape1.cv[0]"] == pytest.approx([2.0, 2.0, 4.0])

    def test_from_center_forwarded_to_each_node(self):
        """from_center reaches scale_control_cvs for every selected node."""
        from control_me.maya import operations
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a", "ctrl_b"]
        with patch("control_me.maya.operations.cv_ops.cmds", mock), \
             patch("control_me.maya.operations.cv_ops.scale_control_cvs") as scaler:
            count = operations.scale_selected_cvs(1.5, from_center=True)

        assert count == 2
        for node in ("ctrl_a", "ctrl_b"):
            scaler.assert_any_call(node, 1.5, axes="xyz", from_center=True,
                                   seen=ANY)

    def test_empty_axes_is_noop(self):
        """No ticked axes → nothing is scaled."""
        from control_me.maya.operations import scale_selected_cvs
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a"]

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            count = scale_selected_cvs(2.0, axes="")

        assert count == 0
        mock.scale.assert_not_called()


# ---------------------------------------------------------------------------
# 9b. Mirror
# ---------------------------------------------------------------------------

def _mirror_cmds(selection, targets, shapes, cvs, positions, pivots=None,
                 degrees=None, intermediate=(), inputs=None, node_types=None):
    """Build a cmds mock for mirror tests.

    selection    : list of selected long paths
    targets      : {short counterpart name: [matching long paths]}
    shapes       : {transform path: [shape names]}
    cvs          : {"shape.cv[*]": [cv names]}
    positions    : {cv name: [x, y, z]}  (returned for any xform query)
    pivots       : {transform path: [x, y, z]} world == object rotatePivot
                   (identity world matrices); default origin.
    degrees      : {shape: degree}; default 3. Form is always 0 (open).
    intermediate : shapes that are deformer "Orig" intermediate objects.
    inputs       : {shape: [nodes]} feeding the shape's ``.create`` (a
                   deformer or construction history), which are also its
                   whole history; default none.
    node_types   : {node: [inherited node types]}; a node not listed is a
                   cluster deformer.
    Returns (mock, writes) where writes records xform set translations.
    """
    pivots = pivots or {}
    degrees = degrees or {}
    inputs = inputs or {}
    node_types = node_types or {}
    m = MagicMock()

    def get_attr(plug, **_k):
        node, _, attr = plug.rpartition(".")
        if attr == "intermediateObject":
            return node in intermediate
        if attr == "degree":
            return degrees.get(node, 3)
        if attr == "form":
            return 0
        return False  # no override colour
    m.getAttr.side_effect = get_attr
    m.listConnections.side_effect = (
        lambda plug, **_k: list(inputs.get(plug.rpartition(".")[0], [])) or None)
    m.listHistory.side_effect = lambda node, **_k: [node] + list(inputs.get(node, []))
    m.nodeType.side_effect = lambda node, **_k: node_types.get(
        node, ["geometryFilter", "weightGeometryFilter", "cluster"])

    def ls(*a, **k):
        if k.get("selection"):
            return list(selection)
        if a and isinstance(a[0], str) and a[0].endswith(".cv[*]"):
            return list(cvs.get(a[0], []))
        if a and isinstance(a[0], str):
            return list(targets.get(a[0], []))
        return []  # ls(history, type="geometryFilter"): no deformers
    m.ls.side_effect = ls
    m.listRelatives.side_effect = lambda node, **k: list(shapes.get(node, []))

    writes: dict[str, list] = {}

    def xform(cv, **k):
        if k.get("query") and k.get("rotatePivot"):
            return list(pivots.get(cv, [0.0, 0.0, 0.0]))
        if k.get("query") and k.get("matrix"):
            return [1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0]
        if k.get("query"):
            return list(positions[cv])
        writes[cv] = list(k["translation"])
    m.xform.side_effect = xform
    return m, writes


class TestMoveControlCvs:
    @pytest.mark.parametrize("axis,expected", [
        ("x", (2.5, 0.0, 0.0)),
        ("y", (0.0, 2.5, 0.0)),
        ("z", (0.0, 0.0, 2.5)),
    ])
    def test_offsets_cvs_on_the_named_axis_only(self, axis, expected):
        from control_me.maya.operations import move_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = ["curveShape1"]
        writes = _cv_store(mock, {"curveShape1": [(1.0, 1.0, 1.0), (0.0, 0.0, 0.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            move_control_cvs("my_ctrl", 2.5, axes=axis)

        assert writes["curveShape1.cv[0]"] == pytest.approx([1.0 + e for e in expected])
        assert writes["curveShape1.cv[1]"] == pytest.approx(list(expected))

    def test_moves_in_object_space(self):
        """Object space, like scale and rotate — not world.

        A control sitting on a rotated joint has its own axes rotated with
        it. Moving in world space there would send the shape off in a
        direction unrelated to the control it belongs to.
        """
        from control_me.maya.operations import move_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = ["shape1"]
        writes = _cv_store(mock, {"shape1": [(0.0, 0.0, 0.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            move_control_cvs("ctrl", -1.0, axes="y")

        # Read in object space, written as setAttr (object space) -- never
        # cmds.move, which Aztek runs in another space and selects the CVs.
        reads = [c for c in mock.xform.call_args_list if c.kwargs.get("query")]
        assert reads and all(c.kwargs.get("objectSpace") for c in reads)
        assert writes["shape1.cv[0]"] == pytest.approx([0.0, -1.0, 0.0])
        mock.move.assert_not_called()

    def test_negative_distance_moves_the_other_way(self):
        from control_me.maya.operations import move_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = ["shape1"]
        writes = _cv_store(mock, {"shape1": [(0.0, 0.0, 0.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            move_control_cvs("ctrl", -3.0, axes="z")

        assert writes["shape1.cv[0]"] == pytest.approx([0.0, 0.0, -3.0])

    def test_rejects_an_unknown_axis(self):
        from control_me.maya.operations import move_control_cvs
        mock = _cmds()
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            with pytest.raises(ValueError, match="axes must be"):
                move_control_cvs("ctrl", 1.0, axes="w")
        mock.move.assert_not_called()

    def test_moves_along_several_axes_at_once(self):
        """Each named axis gets the full distance, so "xz" is a 45-degree
        diagonal — not the distance split between them."""
        from control_me.maya.operations import move_control_cvs
        mock = _cmds()
        writes = _cv_store(mock, {"shapeA": [(0.0, 0.0, 0.0)]})
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            move_control_cvs("ctrl", 2.0, axes="xz")

        assert writes["shapeA.cv[0]"] == pytest.approx([2.0, 0.0, 2.0])

    def test_no_axis_picked_moves_nothing(self):
        from control_me.maya.operations import move_control_cvs
        mock = _cmds()
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            move_control_cvs("ctrl", 2.0, axes="")

        mock.move.assert_not_called()

    def test_noop_when_no_shapes(self):
        from control_me.maya.operations import move_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = []

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            move_control_cvs("empty_ctrl", 1.0)

        mock.move.assert_not_called()

    def test_moves_every_shape_on_the_control(self):
        from control_me.maya.operations import move_control_cvs
        mock = _cmds()
        mock.listRelatives.return_value = ["shapeA", "shapeB"]
        writes = _cv_store(mock, {"shapeA": [(0.0, 0.0, 0.0)],
                                  "shapeB": [(0.0, 5.0, 0.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            move_control_cvs("ctrl", 1.0)

        assert writes == {"shapeA.cv[0]": [1.0, 0.0, 0.0],
                          "shapeB.cv[0]": [1.0, 5.0, 0.0]}


class TestMoveSelectedCvs:
    def test_moves_each_selected_node(self):
        from control_me.maya.operations import move_selected_cvs
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a", "ctrl_b"]
        mock.listRelatives.return_value = ["shape1"]
        _cv_store(mock, {"shape1": [(0.0, 0.0, 0.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            count = move_selected_cvs(1.5, axes="y")

        assert count == 2
        assert mock.setAttr.call_count == 2

    def test_returns_zero_when_nothing_selected(self):
        from control_me.maya.operations import move_selected_cvs
        mock = _cmds()
        mock.ls.return_value = []

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            count = move_selected_cvs(1.0)

        assert count == 0
        mock.move.assert_not_called()

    def test_returns_zero_for_a_zero_distance(self):
        """No distance is a no-op — no move calls, and no undo chunk either.

        Without this the slider would litter the undo queue with empty
        chunks every time it passed back through its own centre.
        """
        from control_me.maya.operations import move_selected_cvs
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a"]

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            count = move_selected_cvs(0.0)

        assert count == 0
        mock.move.assert_not_called()
        mock.undoInfo.assert_not_called()


class TestMoveDragSession:
    def test_start_returns_none_when_nothing_selected(self):
        from control_me.maya.operations import MoveDragSession
        mock = _cmds()
        mock.ls.return_value = []

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            assert MoveDragSession.start() is None
        mock.undoInfo.assert_not_called()

    def test_the_whole_gesture_is_one_undo_chunk(self):
        """Many slider ticks, one chunk: open on start, close on end."""
        from control_me.maya.operations import MoveDragSession
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a"]
        mock.listRelatives.return_value = ["shape1"]
        _cv_store(mock, {"shape1": [(0.0, 0.0, 0.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock), \
             patch("control_me.compat.is_maya", return_value=True):
            session = MoveDragSession.start(axes="z")
            session.apply(0.1)
            session.apply(0.1)
            session.apply(0.1)
            session.end()

        assert mock.setAttr.call_count == 3
        opens = [c for c in mock.undoInfo.call_args_list if c.kwargs.get("openChunk")]
        closes = [c for c in mock.undoInfo.call_args_list if c.kwargs.get("closeChunk")]
        assert len(opens) == 1
        assert len(closes) == 1
        assert opens[0].kwargs["chunkName"] == "Move CV Z"

    def test_end_is_idempotent(self):
        """A second end() must not emit a second closeChunk.

        The view ends a drag from more than one place — slider release, and
        the panel being torn down mid-gesture — and an unmatched closeChunk
        corrupts Maya's undo queue just as badly as a chunk left open.
        """
        from control_me.maya.operations import MoveDragSession
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a"]

        with patch("control_me.maya.operations.cv_ops.cmds", mock), \
             patch("control_me.compat.is_maya", return_value=True):
            session = MoveDragSession.start()
            session.end()
            session.end()
            session.end()

        closes = [c for c in mock.undoInfo.call_args_list if c.kwargs.get("closeChunk")]
        assert len(closes) == 1

    def test_apply_skips_a_zero_delta(self):
        from control_me.maya.operations import MoveDragSession
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a"]

        with patch("control_me.maya.operations.cv_ops.cmds", mock), \
             patch("control_me.compat.is_maya", return_value=True):
            session = MoveDragSession.start()
            session.apply(0.0)
            session.end()

        mock.move.assert_not_called()


class TestMirrorName:
    def test_recognises_side_tokens(self):
        from control_me.maya.operations import mirror_name
        assert mirror_name("arm_L_ctl") == "arm_R_ctl"
        assert mirror_name("arm_R_ctl") == "arm_L_ctl"
        assert mirror_name("L_arm") == "R_arm"
        assert mirror_name("arm_L") == "arm_R"
        assert mirror_name("LeftHand") == "RightHand"

    def test_strips_dag_path(self):
        from control_me.maya.operations import mirror_name
        assert mirror_name("|grp|arm_l_ctl") == "arm_r_ctl"

    def test_strips_and_reattaches_namespace(self):
        """A namespaced node's short name is "guides:L_arm_ctl", which does
        not START WITH "L_" -- the prefix pattern silently never matched,
        and every control in a namespaced rig fell back to flip-in-place
        forever (reported live: Mirror looked like it did nothing, since a
        symmetric shape flipped about its own axis looks unchanged and
        flip-in-place never raises a skip warning either)."""
        from control_me.maya.operations import mirror_name
        assert mirror_name("guides:L_arm_ctl") == "guides:R_arm_ctl"
        assert mirror_name("|grp|guides:L_arm_ctl") == "guides:R_arm_ctl"
        # Nested namespaces: split on the LAST ":" only.
        assert mirror_name("a:b:L_arm_ctl") == "a:b:R_arm_ctl"

    def test_returns_none_without_side_token(self):
        from control_me.maya.operations import mirror_name
        assert mirror_name("spine_ctl") is None
        assert mirror_name("center_M_ctl") is None


@pytest.mark.usefixtures("curve_io")
class TestMirrorSelectedControls:
    def test_mirror_to_opposite_side(self):
        from control_me.maya import operations
        m, writes = _mirror_cmds(
            selection=["|grp|arm_L_ctl"],
            targets={"arm_R_ctl": ["|grp|arm_R_ctl"]},
            shapes={"|grp|arm_L_ctl": ["L_shape"],
                    "|grp|arm_R_ctl": ["R_shape"]},
            cvs={"L_shape.cv[*]": ["Ls0", "Ls1"],
                 "R_shape.cv[*]": ["Rs0", "Rs1"]},
            positions={"Ls0": [1.0, 2.0, 3.0], "Ls1": [4.0, 5.0, 6.0]},
        )
        with patch("control_me.maya.operations.mirror.cmds", m):
            result = operations.mirror_selected_controls("x")

        assert result == (1, 0, 0)
        # World X negated, written onto the matching counterpart CVs.
        assert writes["Rs0"] == [-1.0, 2.0, 3.0]
        assert writes["Rs1"] == [-4.0, 5.0, 6.0]

    def test_mirror_also_mirrors_the_pivot_onto_the_opposite_side(self):
        """Requested live: R's pivot lands on the mirror image of L's."""
        from control_me.maya import operations
        m, _ = _mirror_cmds(
            selection=["|grp|arm_L_ctl"],
            targets={"arm_R_ctl": ["|grp|arm_R_ctl"]},
            shapes={"|grp|arm_L_ctl": ["L_shape"], "|grp|arm_R_ctl": ["R_shape"]},
            cvs={"L_shape.cv[*]": ["Ls0"], "R_shape.cv[*]": ["Rs0"]},
            positions={"Ls0": [1.0, 2.0, 3.0]},
            pivots={"|grp|arm_L_ctl": [5.0, 1.0, 0.5], "|grp|arm_R_ctl": [0.0, 0.0, 0.0]},
        )
        with patch("control_me.maya.operations.mirror.cmds", m):
            operations.mirror_selected_controls("x")

        m.move.assert_called_once_with(
            -5.0, 1.0, 0.5, "|grp|arm_R_ctl.scalePivot", "|grp|arm_R_ctl.rotatePivot",
            absolute=True, worldSpace=True,
        )

    def test_flip_in_place_flips_an_off_axis_pivot_too(self):
        from control_me.maya import operations
        m, _ = _mirror_cmds(
            selection=["|grp|spine_ctl"],
            targets={},
            shapes={"|grp|spine_ctl": ["C_shape"]},
            cvs={"C_shape.cv[*]": ["c0"]},
            positions={"c0": [1.0, 2.0, 3.0]},
            pivots={"|grp|spine_ctl": [2.0, 0.0, 0.0]},
        )
        # The pivot query returns the same table for world and object space
        # (identity matrix), so after the flip the target is (-2, 0, 0).
        with patch("control_me.maya.operations.mirror.cmds", m):
            operations.mirror_selected_controls("x")

        assert m.move.call_args.args[:3] == (-2.0, 0.0, 0.0)

    def test_flip_in_place_when_no_counterpart(self):
        from control_me.maya import operations
        m, writes = _mirror_cmds(
            selection=["|grp|spine_ctl"],
            targets={},
            shapes={"|grp|spine_ctl": ["C_shape"]},
            cvs={"C_shape.cv[*]": ["c0", "c1"]},
            positions={"c0": [1.0, 2.0, 3.0], "c1": [-4.0, 5.0, 6.0]},
        )
        with patch("control_me.maya.operations.mirror.cmds", m):
            result = operations.mirror_selected_controls("x")

        assert result == (0, 1, 0)
        assert writes["c0"] == [-1.0, 2.0, 3.0]
        assert writes["c1"] == [4.0, 5.0, 6.0]

    @staticmethod
    def _rebuild_cmds(src_shapes, dst_shapes):
        """cmds mock for a topology-mismatch mirror of |g|arm_L_ctl onto
        |g|arm_R_ctl; the duplicate "dup" carries copies of ``src_shapes``."""
        dup_shapes = [f"dup|{s}" for s in src_shapes]
        shapes = {"|g|arm_L_ctl": src_shapes, "|g|arm_R_ctl": dst_shapes,
                  "dup": dup_shapes}
        cvs = {f"{s}.cv[*]": [f"{s}_cv{i}" for i in range(3)] for s in src_shapes}
        cvs.update({f"{s}.cv[*]": [f"{s}_cv0"] for s in dst_shapes})
        positions = {cv: [1.0, 2.0, 3.0] for lst in cvs.values() for cv in lst}
        m, writes = _mirror_cmds(
            selection=["|g|arm_L_ctl"],
            targets={"arm_R_ctl": ["|g|arm_R_ctl"]},
            shapes=shapes, cvs=cvs, positions=positions,
        )
        m.listRelatives.side_effect = (
            lambda node, **k: [] if k.get("type") == "transform"
            else list(shapes.get(node, [])))
        m.duplicate.return_value = ["dup"]
        m.getAttr.return_value = False  # no override colour / not intermediate
        m.parent.side_effect = lambda sh, dst, **k: [f"{dst}|{sh.rpartition('|')[2]}"]
        m.rename.side_effect = lambda node, name: name
        return m

    def test_rebuilds_on_topology_mismatch(self):
        """Different L/R shapes -> rebuild the opposite, not skip."""
        from control_me.maya import operations
        m = self._rebuild_cmds(["Ls"], ["Rs"])
        with patch("control_me.maya.operations.mirror.cmds", m):
            result = operations.mirror_selected_controls("x")

        assert result == (1, 0, 0)        # counted as mirrored, not skipped
        m.duplicate.assert_called_once()  # source was duplicated

    def test_rebuild_keeps_target_shape_nodes(self, curve_io):
        """The R shape node must survive a rebuild: deleting it and parenting
        the duplicated L shape over lost every custom attr on it (rig
        owner/role...) and left it named ``arm_L_ctlShape`` with the L side's
        values (reported live). Only its geometry may change."""
        from control_me.maya import operations
        m = self._rebuild_cmds(["Ls"], ["Rs"])
        with patch("control_me.maya.operations.mirror.cmds", m):
            operations.mirror_selected_controls("x")

        assert curve_io == ["Rs"]  # rewritten in place
        deleted = [c.args[0] for c in m.delete.call_args_list
                   if not c.kwargs.get("constructionHistory")]
        assert "Rs" not in deleted and ["Rs"] not in deleted
        m.parent.assert_not_called()
        m.rename.assert_not_called()

    def test_rebuild_adds_extra_source_shapes_named_after_target(self, curve_io):
        from control_me.maya import operations
        m = self._rebuild_cmds(["Ls", "Ls2"], ["Rs"])
        with patch("control_me.maya.operations.mirror.cmds", m):
            operations.mirror_selected_controls("x")

        assert curve_io == ["Rs"]
        m.parent.assert_called_once_with("dup|Ls2", "|g|arm_R_ctl",
                                         relative=True, shape=True)
        m.rename.assert_called_once_with("|g|arm_R_ctl|Ls2", "arm_R_ctlShape1")

    def test_rebuild_deletes_surplus_target_shapes(self, curve_io):
        from control_me.maya import operations
        m = self._rebuild_cmds(["Ls"], ["Rs", "Rs2"])
        with patch("control_me.maya.operations.mirror.cmds", m):
            operations.mirror_selected_controls("x")

        assert curve_io == ["Rs"]
        m.delete.assert_any_call("Rs2")

    def test_same_cv_count_but_another_degree_rebuilds_instead_of_moving_cvs(self):
        """Reproduced in Maya 2026: L cubic (8 CVs) mirrored onto R linear
        (8 CVs) only moved R's CVs, so R stayed a degree-1 polyline."""
        from control_me.maya import operations
        m = self._rebuild_cmds(["Ls"], ["Rs"])
        cvs = {"Ls.cv[*]": ["Ls_cv0"], "Rs.cv[*]": ["Rs_cv0"]}
        m.ls.side_effect = lambda *a, **k: (
            ["|g|arm_L_ctl"] if k.get("selection")
            else cvs.get(a[0], ["|g|arm_R_ctl"] if a and a[0] == "arm_R_ctl" else []))
        get_attr = m.getAttr.side_effect
        m.getAttr.side_effect = lambda plug, **k: (
            1 if plug == "Rs.degree" else get_attr(plug, **k))
        with patch("control_me.maya.operations.mirror.cmds", m):
            result = operations.mirror_selected_controls("x")

        assert result == (1, 0, 0)
        m.duplicate.assert_called_once()

    def test_a_deformer_orig_shape_does_not_count_as_another_curve(self):
        """The intermediate "Orig" shape a deformer leaves behind was counted
        as a second curve, so a deformed R never matched L and always went
        down the rebuild path."""
        from control_me.maya import operations
        m, writes = _mirror_cmds(
            selection=["|g|arm_L_ctl"],
            targets={"arm_R_ctl": ["|g|arm_R_ctl"]},
            shapes={"|g|arm_L_ctl": ["Ls"], "|g|arm_R_ctl": ["Rs", "RsOrig"]},
            cvs={"Ls.cv[*]": ["Ls0"], "Rs.cv[*]": ["Rs0"], "RsOrig.cv[*]": ["Ro0"]},
            positions={"Ls0": [1.0, 2.0, 3.0]},
            intermediate={"RsOrig"},
            inputs={"Rs": ["cluster1"]},
        )
        with patch("control_me.maya.operations.mirror.cmds", m):
            result = operations.mirror_selected_controls("x")

        assert result == (1, 0, 0)
        assert writes["Rs0"] == [-1.0, 2.0, 3.0]
        m.duplicate.assert_not_called()
        m.connectAttr.assert_not_called()

    def test_a_deformed_target_with_another_topology_is_skipped_not_rebuilt(self):
        """Reproduced in Maya 2026: rebuilding wired the source into
        ``.create`` with force=True and then cut it, which also cut the
        cluster that fed it -- the control silently stopped deforming."""
        from control_me.maya import operations
        m, writes = _mirror_cmds(
            selection=["|g|arm_L_ctl"],
            targets={"arm_R_ctl": ["|g|arm_R_ctl"]},
            shapes={"|g|arm_L_ctl": ["Ls"], "|g|arm_R_ctl": ["Rs", "RsOrig"]},
            cvs={"Ls.cv[*]": ["Ls0", "Ls1"], "Rs.cv[*]": ["Rs0"],
                 "RsOrig.cv[*]": ["Ro0"]},
            positions={"Ls0": [1.0, 2.0, 3.0], "Ls1": [4.0, 5.0, 6.0]},
            intermediate={"RsOrig"},
            inputs={"Rs": ["cluster1"]},
        )
        with patch("control_me.maya.operations.mirror.cmds", m):
            result = operations.mirror_selected_controls("x")

        assert result == (0, 0, 1)
        m.duplicate.assert_not_called()
        m.connectAttr.assert_not_called()
        m.disconnectAttr.assert_not_called()
        assert writes == {}

    def test_construction_history_does_not_block_a_rebuild(self):
        """A plain Maya circle keeps a makeNurbCircle node on ``.create``.
        Cutting it is harmless -- it is not part of a rig -- and the first
        version of the deformer guard skipped such a control anyway."""
        from control_me.maya import operations
        m = self._rebuild_cmds(["Ls"], ["Rs"])
        m.listConnections.side_effect = lambda plug, **_k: (
            ["makeNurbCircle1"] if plug == "Rs.create" else None)
        # Like Maya, the history names the shape itself by its short name.
        m.listHistory.side_effect = lambda node, **_k: (
            ["Rs", "makeNurbCircle1"] if node.endswith("Rs") else [node])
        long_names = {"Rs": "|g|arm_R_ctl|Rs"}
        ls = m.ls.side_effect
        m.ls.side_effect = lambda *a, **k: (
            [long_names.get(a[0], a[0])] if k.get("long") and a and a[0] in long_names
            else ls(*a, **k))
        m.nodeType.side_effect = lambda node, **_k: (
            ["abstractBaseCreate", "makeNurbCircle"] if node == "makeNurbCircle1"
            else ["shape", "nurbsCurve"])
        with patch("control_me.maya.operations.mirror.cmds", m):
            result = operations.mirror_selected_controls("x")

        assert result == (1, 0, 0)
        m.duplicate.assert_called_once()

    def test_a_curve_built_from_other_geometry_is_not_rebuilt(self):
        """A "sticky" control whose curve comes out of a mesh
        (curveFromMeshEdge) is rig wiring, just like a deformer."""
        from control_me.maya import operations
        m, _ = _mirror_cmds(
            selection=["|g|arm_L_ctl"],
            targets={"arm_R_ctl": ["|g|arm_R_ctl"]},
            shapes={"|g|arm_L_ctl": ["Ls"], "|g|arm_R_ctl": ["Rs"]},
            cvs={"Ls.cv[*]": ["Ls0", "Ls1"], "Rs.cv[*]": ["Rs0"]},
            positions={"Ls0": [1.0, 2.0, 3.0], "Ls1": [4.0, 5.0, 6.0]},
            inputs={"Rs": ["curveFromMeshEdge1", "faceShape"]},
            node_types={"curveFromMeshEdge1": ["curveFromMesh", "curveFromMeshEdge"],
                        "faceShape": ["shape", "deformableShape", "mesh"]},
        )
        with patch("control_me.maya.operations.mirror.cmds", m):
            result = operations.mirror_selected_controls("x")

        assert result == (0, 0, 1)
        m.connectAttr.assert_not_called()

    def test_explains_a_flip_when_the_name_has_no_side_token(self, caplog):
        """Reported live: Mirror on a face control renamed to "curve2" just
        flipped it in place and said nothing about why it did not reach the
        opposite side."""
        import logging

        from control_me.maya import operations
        m, _ = _mirror_cmds(
            selection=["|face|curve2"], targets={},
            shapes={"|face|curve2": ["c"]}, cvs={"c.cv[*]": ["c0"]},
            positions={"c0": [1.0, 0.0, 0.0]},
        )
        with caplog.at_level(logging.INFO, logger="controlme"), \
             patch("control_me.maya.operations.mirror.cmds", m):
            assert operations.mirror_selected_controls("x") == (0, 1, 0)

        assert "curve2" in caplog.text
        assert "no left/right token" in caplog.text
        assert "flipped in place" in caplog.text

    def test_warns_when_the_opposite_control_does_not_exist(self, caplog):
        import logging

        from control_me.maya import operations
        m, _ = _mirror_cmds(
            selection=["|g|arm_L_ctl"], targets={},
            shapes={"|g|arm_L_ctl": ["Ls"]}, cvs={"Ls.cv[*]": ["Ls0"]},
            positions={"Ls0": [1.0, 0.0, 0.0]},
        )
        with caplog.at_level(logging.WARNING, logger="controlme"), \
             patch("control_me.maya.operations.mirror.cmds", m):
            assert operations.mirror_selected_controls("x") == (0, 1, 0)

        assert "arm_R_ctl" in caplog.text
        assert "not in the scene" in caplog.text

    def test_names_every_match_of_an_ambiguous_opposite(self, caplog):
        import logging

        from control_me.maya import operations
        m, _ = _mirror_cmds(
            selection=["|a|arm_L_ctl"],
            targets={"arm_R_ctl": ["|a|arm_R_ctl", "|b|arm_R_ctl"]},
            shapes={}, cvs={}, positions={},
        )
        with caplog.at_level(logging.WARNING, logger="controlme"), \
             patch("control_me.maya.operations.mirror.cmds", m):
            operations.mirror_selected_controls("x")

        assert "|a|arm_R_ctl" in caplog.text and "|b|arm_R_ctl" in caplog.text

    def test_skips_ambiguous_counterpart(self):
        from control_me.maya import operations
        m, writes = _mirror_cmds(
            selection=["|a|arm_L_ctl"],
            targets={"arm_R_ctl": ["|a|arm_R_ctl", "|b|arm_R_ctl"]},
            shapes={}, cvs={}, positions={},
        )
        with patch("control_me.maya.operations.mirror.cmds", m):
            result = operations.mirror_selected_controls("x")

        assert result == (0, 0, 1)

    def test_empty_selection_returns_zeros(self):
        from control_me.maya import operations
        m, _ = _mirror_cmds([], {}, {}, {}, {})
        with patch("control_me.maya.operations.mirror.cmds", m):
            assert operations.mirror_selected_controls("x") == (0, 0, 0)

    def test_invalid_axis_returns_zeros(self):
        from control_me.maya import operations
        m, _ = _mirror_cmds(["|g|arm_L_ctl"], {}, {}, {}, {})
        with patch("control_me.maya.operations.mirror.cmds", m):
            assert operations.mirror_selected_controls("w") == (0, 0, 0)


# ---------------------------------------------------------------------------
# 9c. Viewport control colour
# ---------------------------------------------------------------------------

class TestControlColor:
    def test_set_color_overrides_each_shape(self):
        from control_me.maya.operations import set_selected_controls_color
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a"]
        mock.listRelatives.return_value = ["shape1"]

        with patch("control_me.maya.operations.color_ops.cmds", mock), \
             patch("control_me.maya.color.cmds", mock):
            count = set_selected_controls_color((1.0, 0.5, 0.0))

        assert count == 1
        mock.setAttr.assert_any_call("shape1.overrideEnabled", True)
        mock.setAttr.assert_any_call("shape1.overrideRGBColors", True)
        mock.setAttr.assert_any_call("shape1.overrideColorR", 1.0)
        mock.setAttr.assert_any_call("shape1.overrideColorG", 0.5)
        mock.setAttr.assert_any_call("shape1.overrideColorB", 0.0)

    def test_set_color_returns_zero_when_nothing_selected(self):
        from control_me.maya.operations import set_selected_controls_color
        mock = _cmds()
        mock.ls.return_value = []

        with patch("control_me.maya.operations.color_ops.cmds", mock):
            count = set_selected_controls_color((1.0, 0.0, 0.0))

        assert count == 0
        mock.setAttr.assert_not_called()

    def test_reset_color_disables_override(self):
        from control_me.maya.operations import reset_selected_controls_color
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a"]
        mock.listRelatives.return_value = ["shape1"]

        with patch("control_me.maya.operations.color_ops.cmds", mock), \
             patch("control_me.maya.color.cmds", mock):
            count = reset_selected_controls_color()

        assert count == 1
        mock.setAttr.assert_called_once_with("shape1.overrideEnabled", False)


# ---------------------------------------------------------------------------
# 10. snapshot_cv_positions / restore_cv_positions
# ---------------------------------------------------------------------------

class TestSnapshotCvPositions:
    def test_captures_all_cv_positions_per_shape(self):
        from control_me.maya.operations import snapshot_cv_positions
        mock = _cmds()
        mock.listRelatives.return_value = ["shape1"]
        _cv_store(mock, {"shape1": [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]})

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            snap = snapshot_cv_positions("ctrl")

        assert snap == {"shape1": [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]}

    def test_returns_empty_when_no_curve_shapes(self):
        from control_me.maya.operations import snapshot_cv_positions
        mock = _cmds()
        mock.listRelatives.return_value = None

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            snap = snapshot_cv_positions("empty_ctrl")

        assert snap == {}


class TestRestoreCvPositions:
    def test_sets_each_cv_to_snapshot_position(self):
        from control_me.maya.operations import restore_cv_positions
        mock = _cmds()
        writes = _cv_store(mock, {"shape1": [(9.0, 9.0, 9.0), (9.0, 9.0, 9.0)]})
        snapshot = {"shape1": [(2.0, 0.0, 0.0), (0.0, 2.0, 0.0)]}

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            restore_cv_positions("ctrl", snapshot)

        assert writes == {"shape1.cv[0]": [2.0, 0.0, 0.0],
                          "shape1.cv[1]": [0.0, 2.0, 0.0]}
        assert mock.setAttr.call_count == 1  # one bulk write per shape

    def test_skips_shape_when_cv_count_mismatches(self):
        from control_me.maya.operations import restore_cv_positions
        mock = _cmds()
        # Snapshot has 3 CVs but the curve now has only 2 — skip.
        writes = _cv_store(mock, {"shape1": [(0, 0, 0), (1, 0, 0)]})
        snapshot = {"shape1": [(0, 0, 0), (1, 0, 0), (2, 0, 0)]}

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            restore_cv_positions("ctrl", snapshot)

        assert writes == {}

    def test_axes_restores_only_listed_components(self):
        """A gated restore keeps the current X/Z and only resets Y."""
        from control_me.maya.operations import restore_cv_positions
        mock = _cmds()
        # Current CV sits at (5, 9, 7); snapshot Y was 2.
        writes = _cv_store(mock, {"shape1": [(5.0, 9.0, 7.0)]})
        snapshot = {"shape1": [(1.0, 2.0, 3.0)]}

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            restore_cv_positions("ctrl", snapshot, axes="y")

        assert writes == {"shape1.cv[0]": [5.0, 2.0, 7.0]}


# ---------------------------------------------------------------------------
# 11. ensure_snapshots_for_selection / reset_selected_cvs
# ---------------------------------------------------------------------------

class TestEnsureSnapshotsForSelection:
    def test_adds_entries_for_missing_nodes_only(self):
        from control_me.maya.operations import ensure_snapshots_for_selection
        mock = _cmds()
        mock.ls.side_effect = lambda *a, **kw: (
            ["ctrl_a", "ctrl_b"] if kw.get("selection") else ["shape1.cv[0]"]
        )
        mock.listRelatives.return_value = ["shape1"]
        mock.xform.return_value = [0.0, 0.0, 0.0]

        # Snapshot key must match what listRelatives returns so it is not
        # considered stale (validation added for the Replace Control bug fix).
        existing_snap = {"shape1": [(0.0, 0.0, 0.0)]}
        snapshots = {"ctrl_a": existing_snap}

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            ensure_snapshots_for_selection(snapshots)

        # ctrl_a was untouched; ctrl_b got a fresh snapshot.
        assert snapshots["ctrl_a"] is existing_snap
        assert "ctrl_b" in snapshots

    def test_invalidates_stale_snapshot_after_shape_replacement(self):
        """After Replace Control the old shape full-paths are gone.
        ensure_snapshots_for_selection must detect the mismatch and re-capture."""
        from control_me.maya.operations import ensure_snapshots_for_selection
        mock = _cmds()
        mock.ls.side_effect = lambda *a, **kw: (
            ["ctrl_a"] if kw.get("selection") else ["new_shape.cv[0]"]
        )
        mock.listRelatives.return_value = ["new_shape"]
        mock.xform.return_value = [0.0, 0.0, 0.0]

        # Stale snapshot references the old shape node that no longer exists.
        snapshots = {"ctrl_a": {"old_shape": [(1.0, 0.0, 0.0)]}}

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            ensure_snapshots_for_selection(snapshots)

        # Old shape key must be gone; new shape key must be present.
        assert "old_shape" not in snapshots["ctrl_a"]
        assert "new_shape" in snapshots["ctrl_a"]


class TestResetSelectedCvs:
    def test_restores_only_selected_nodes_with_snapshot(self):
        from control_me.maya.operations import reset_selected_cvs
        mock = _cmds()
        mock.ls.side_effect = lambda *a, **kw: (
            ["ctrl_a", "ctrl_b"] if kw.get("selection") else ["shape1.cv[0]"]
        )
        # ctrl_b has no snapshot → must be skipped.
        snapshots = {"ctrl_a": {"shape1": [(1.0, 0.0, 0.0)]}}

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            count = reset_selected_cvs(snapshots)

        assert count == 1
        translation_calls = [
            c for c in mock.xform.call_args_list if "translation" in c.kwargs
        ]
        assert len(translation_calls) == 1

    def test_returns_zero_when_no_snapshots_match(self):
        from control_me.maya.operations import reset_selected_cvs
        mock = _cmds()
        mock.ls.return_value = ["ctrl_x"]

        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            count = reset_selected_cvs({"other_ctrl": {}})

        assert count == 0


# ---------------------------------------------------------------------------
# center_control_cvs_on_pivot
# ---------------------------------------------------------------------------

class TestCenterOnPivot:
    def _cmds_with(self, cv_positions, pivot=(0.0, 0.0, 0.0)):
        """A cmds mock whose CVs sit at ``cv_positions`` and pivot at
        ``pivot``; the CV writes are on ``.writes``."""
        m = _cmds()
        m.listRelatives.return_value = ["shapeA"]
        m.writes = _cv_store(m, {"shapeA": list(cv_positions)}, pivot=pivot)
        return m

    def test_offsets_cvs_by_centroid_to_pivot_delta(self):
        """The shape moves so its centroid lands on the pivot, not the origin.

        Centroid here is (2, 0, 0) and the pivot is at (5, 0, 0), so the
        correct offset is +3 — centring on the origin instead would move it
        by -2 and put the shape where the animator's rotation is not.
        """
        from control_me.maya.operations import center_control_cvs_on_pivot

        mock = self._cmds_with([(1.0, 0.0, 0.0), (3.0, 0.0, 0.0)],
                               pivot=(5.0, 0.0, 0.0))
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            assert center_control_cvs_on_pivot("ctrl1") is True

        assert mock.writes["shapeA.cv[0]"] == pytest.approx([4.0, 0.0, 0.0])
        assert mock.writes["shapeA.cv[1]"] == pytest.approx([6.0, 0.0, 0.0])
        mock.move.assert_not_called()

    def test_already_centred_is_a_no_op(self):
        """No move, and no undo entry that changes nothing.

        A press that writes an empty undo step makes the following Ctrl+Z
        look broken — it consumes a step and the shape does not budge.
        """
        from control_me.maya.operations import center_control_cvs_on_pivot

        mock = self._cmds_with([(-1.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            assert center_control_cvs_on_pivot("ctrl1") is False

        mock.setAttr.assert_not_called()

    def test_no_curve_shapes_is_a_no_op(self):
        from control_me.maya.operations import center_control_cvs_on_pivot

        mock = _cmds()
        mock.listRelatives.return_value = []
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            assert center_control_cvs_on_pivot("ctrl1") is False

        mock.move.assert_not_called()

    def test_counts_only_the_controls_that_moved(self):
        """Two selected, one already centred — the count reports one."""
        from control_me.maya.operations import center_selected_cvs_on_pivot

        mock = _cmds()
        mock.ls.side_effect = lambda *a, **k: (
            ["ctrl_off", "ctrl_centred"] if k.get("selection") else
            ["shapeA.cv[0]", "shapeA.cv[1]"]
        )
        mock.listRelatives.return_value = ["shapeA"]

        def xform(target, **kwargs):
            if kwargs.get("rotatePivot"):
                return [0.0, 0.0, 0.0]
            # ctrl_off's CVs are both at x=4 (centroid 4, off pivot);
            # there is only one shape name, so drive it off the call count.
            return [4.0, 0.0, 0.0] if xform.calls < 2 else [0.0, 0.0, 0.0]

        xform.calls = 0

        def counting(target, **kwargs):
            result = xform(target, **kwargs)
            if not kwargs.get("rotatePivot"):
                xform.calls += 1
            return result

        mock.xform.side_effect = counting
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            assert center_selected_cvs_on_pivot() == 1



# ---------------------------------------------------------------------------
# rotate_control_cvs_around / RotateDragSession — the Rotate slider
# ---------------------------------------------------------------------------

class _ByIndex:
    """``_cv_store`` writes for ``shapeA``, read back by CV index."""

    def __init__(self, by_cv: dict) -> None:
        self._by_cv = by_cv

    def __getitem__(self, index: int) -> list:
        return self._by_cv[f"shapeA.cv[{index}]"]

    def __eq__(self, other) -> bool:
        return self._by_cv == other


class TestRotateControlCvsAround:
    def _cmds_with(self, cv_positions, pivot=(0.0, 0.0, 0.0)):
        """A cmds mock whose CVs sit at ``cv_positions`` and pivot at
        ``pivot``; returns ``(mock, writes)`` with writes keyed by CV index."""
        m = _cmds()
        m.listRelatives.return_value = ["shapeA"]
        m.ls.return_value = ["ctrl1"]
        by_cv = _cv_store(m, {"shapeA": list(cv_positions)}, pivot=pivot)
        writes = _ByIndex(by_cv)
        return m, writes

    @pytest.mark.parametrize("axis,start,expected", [
        # Right-handed, like Maya: +90 around Z takes +X to +Y, and so on.
        ("z", (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        ("x", (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        ("y", (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
    ])
    def test_turns_right_handed_around_the_axis(self, axis, start, expected):
        from control_me.maya.operations import rotate_control_cvs_around
        mock, writes = self._cmds_with([start])
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            rotate_control_cvs_around("ctrl1", axis, 90.0)

        assert writes[0] == pytest.approx(list(expected), abs=1e-9)

    def test_turns_around_the_pivot_by_default(self):
        """Pivot at (2, 0, 0): +90 around Z takes (3, 0, 0) to (2, 1, 0)."""
        from control_me.maya.operations import rotate_control_cvs_around
        mock, writes = self._cmds_with([(3.0, 0.0, 0.0)], pivot=(2.0, 0.0, 0.0))
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            rotate_control_cvs_around("ctrl1", "z", 90.0)

        assert writes[0] == pytest.approx([2.0, 1.0, 0.0], abs=1e-9)

    def test_from_center_turns_around_the_cv_centroid(self):
        """Centroid (2, 0, 0), pivot far away: the shape spins in place."""
        from control_me.maya.operations import rotate_control_cvs_around
        mock, writes = self._cmds_with(
            [(1.0, 0.0, 0.0), (3.0, 0.0, 0.0)], pivot=(50.0, 0.0, 0.0))
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            rotate_control_cvs_around("ctrl1", "z", 180.0, from_center=True)

        assert writes[0] == pytest.approx([3.0, 0.0, 0.0], abs=1e-9)
        assert writes[1] == pytest.approx([1.0, 0.0, 0.0], abs=1e-9)

    def test_zero_angle_writes_nothing(self):
        from control_me.maya.operations import rotate_control_cvs_around
        mock, writes = self._cmds_with([(1.0, 0.0, 0.0)])
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            rotate_control_cvs_around("ctrl1", "z", 0.0)

        assert writes == {}

    def test_rejects_an_unknown_axis(self):
        from control_me.maya.operations import rotate_control_cvs_around
        with pytest.raises(ValueError):
            rotate_control_cvs_around("ctrl1", "w", 10.0)


class TestRotateAroundSeveralAxes:
    def test_axes_apply_in_xyz_order_whatever_the_string_order(self):
        """+90 around X then +90 around Y: (0, 1, 0) -> (0, 0, 1) -> (1, 0, 0)."""
        from control_me.maya.operations import rotate_control_cvs_around
        mock, writes = TestRotateControlCvsAround()._cmds_with([(0.0, 1.0, 0.0)])
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            rotate_control_cvs_around("ctrl1", "yx", 90.0)

        assert writes[0] == pytest.approx([1.0, 0.0, 0.0], abs=1e-9)

    def test_no_axis_writes_nothing(self):
        from control_me.maya.operations import rotate_control_cvs_around
        mock, writes = TestRotateControlCvsAround()._cmds_with([(1.0, 0.0, 0.0)])
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            rotate_control_cvs_around("ctrl1", "", 45.0)

        assert writes == {}


class TestRotateSelectedCvsAround:
    def test_returns_zero_for_a_zero_angle_without_an_undo_chunk(self):
        from control_me.maya.operations import rotate_selected_cvs_around
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a"]
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            assert rotate_selected_cvs_around(0.0) == 0
        mock.undoInfo.assert_not_called()

    def test_returns_zero_when_nothing_selected(self):
        from control_me.maya.operations import rotate_selected_cvs_around
        mock = _cmds()
        mock.ls.return_value = []
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            assert rotate_selected_cvs_around(45.0) == 0


class TestRotateDragSession:
    def test_start_returns_none_when_nothing_selected(self):
        from control_me.maya.operations import RotateDragSession
        mock = _cmds()
        mock.ls.return_value = []
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            assert RotateDragSession.start() is None
        mock.undoInfo.assert_not_called()

    def test_the_whole_gesture_is_one_undo_chunk_and_end_is_idempotent(self):
        from control_me.maya.operations import RotateDragSession
        mock = _cmds()
        mock.ls.return_value = ["ctrl_a"]
        with patch("control_me.maya.operations.cv_ops.cmds", mock), \
             patch("control_me.compat.is_maya", return_value=True), \
             patch("control_me.maya.operations.cv_ops.rotate_control_cvs_around") as rot:
            session = RotateDragSession.start(axes="x", from_center=True)
            session.apply(5.0)
            session.apply(5.0)
            session.end()
            session.end()

        assert rot.call_count == 2
        rot.assert_called_with("ctrl_a", "x", 5.0, from_center=True, seen=ANY)
        opens = [c for c in mock.undoInfo.call_args_list if c.kwargs.get("openChunk")]
        closes = [c for c in mock.undoInfo.call_args_list if c.kwargs.get("closeChunk")]
        assert len(opens) == 1 and len(closes) == 1
        assert opens[0].kwargs["chunkName"] == "Rotate CV X"


# ---------------------------------------------------------------------------
# center_pivot_on_cvs — Pivot to shape
# ---------------------------------------------------------------------------

class TestCenterPivotOnCvs:
    def _cmds_with(self, cv_positions, pivot=(0.0, 0.0, 0.0)):
        m = _cmds()
        m.listRelatives.return_value = ["shapeA"]
        m.ls.side_effect = lambda *a, **k: (
            [f"shapeA.cv[{i}]" for i in range(len(cv_positions))]
            if a and "cv" in str(a[0])
            else ["ctrl1"]
        )

        def xform(target, **kwargs):
            if kwargs.get("rotatePivot"):
                return list(pivot)
            index = int(str(target).split("[")[1].split("]")[0])
            return list(cv_positions[index])

        m.xform.side_effect = xform
        return m

    def test_moves_both_pivots_to_the_cv_centroid_without_touching_cvs(self):
        from control_me.maya.operations import center_pivot_on_cvs

        mock = self._cmds_with([(1.0, 0.0, 0.0), (3.0, 2.0, 0.0)])
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            assert center_pivot_on_cvs("ctrl1") is True

        mock.move.assert_called_once_with(
            2.0, 1.0, 0.0, "ctrl1.scalePivot", "ctrl1.rotatePivot",
            absolute=True, worldSpace=True,
        )
        # Only queries on the CVs: the shape itself never moves.
        assert all(c.kwargs.get("query") for c in mock.xform.call_args_list)

    def test_already_centred_is_a_noop(self):
        from control_me.maya.operations import center_pivot_on_cvs

        mock = self._cmds_with([(1.0, 0.0, 0.0), (3.0, 0.0, 0.0)], pivot=(2.0, 0.0, 0.0))
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            assert center_pivot_on_cvs("ctrl1") is False
        mock.move.assert_not_called()

    def test_selected_counts_only_controls_that_moved(self):
        from control_me.maya.operations import center_selected_pivots_on_cvs

        mock = _cmds()
        mock.ls.return_value = ["a", "b"]
        with patch("control_me.maya.operations.cv_ops.cmds", mock), patch(
            "control_me.maya.operations.cv_ops.center_pivot_on_cvs",
            side_effect=[True, False],
        ):
            assert center_selected_pivots_on_cvs() == 1


# ---------------------------------------------------------------------------
# Instanced shapes — one curve shape under two selected transforms
# ---------------------------------------------------------------------------

def _instanced_cmds(instanced: bool = True) -> MagicMock:
    """Fake scene with ``A`` and ``B`` selected. When ``instanced`` they share
    one curve shape (listed once per parent, under two DAG paths); otherwise
    each has its own."""
    m = _cmds()

    def ls(*args, **kwargs):
        if kwargs.get("selection"):
            return ["|A", "|B"]
        if kwargs.get("uuid"):
            return ["SHARED-UUID" if instanced else f"UUID{args[0]}"]
        if args and args[0].endswith(".cv[*]"):
            return [args[0].replace("[*]", "[0]")]
        return []

    def list_relatives(node, **kwargs):
        if kwargs.get("allParents"):
            return ["A", "B"] if instanced else [node.split("|")[1]]
        if kwargs.get("shapes"):
            leaf = node.lstrip("|")  # selected_transforms gives full paths
            name = "sharedShape" if instanced else f"{leaf}Shape"
            return [f"|{leaf}|{name}"]
        return []

    m.ls.side_effect = ls
    m.listRelatives.side_effect = list_relatives
    return m


class TestInstancedShapeTransformedOnce:
    """Reproduced live in Maya 2026: with two controls sharing an instanced
    curve shape selected, every op applied itself once per parent -- Scale
    x2 gave x4, Move/Rotate doubled, Scale Together drifted the shape."""

    def _run(self, mock, op):
        with patch("control_me.maya.operations.cv_ops.cmds", mock):
            op()

    def test_scale_selected_scales_the_shared_shape_once(self):
        from control_me.maya import operations
        mock = _instanced_cmds()
        self._run(mock, lambda: operations.scale_selected_cvs(2.0))
        assert mock.setAttr.call_count == 1

    def test_orient_rotates_the_shared_shape_once(self):
        from control_me.maya import operations
        mock = _instanced_cmds()
        self._run(mock, lambda: operations.rotate_selected_cvs("y", 90.0))
        assert mock.setAttr.call_count == 1

    def test_move_drag_moves_the_shared_shape_once_per_tick(self):
        from control_me.maya.operations import MoveDragSession
        mock = _instanced_cmds()

        def drag():
            session = MoveDragSession.start(axes="x")
            session.apply(1.0)
            session.apply(1.0)
            session.end()

        self._run(mock, drag)
        assert mock.setAttr.call_count == 2  # one per tick, not two per tick

    def test_rotate_drag_writes_the_shared_cvs_once_per_tick(self):
        from control_me.maya.operations import RotateDragSession
        mock = _instanced_cmds()

        def drag():
            session = RotateDragSession.start(axes="y")
            session.apply(45.0)
            session.end()

        self._run(mock, drag)
        assert mock.setAttr.call_count == 1

    def test_scale_together_takes_the_first_selected_instance(self):
        from control_me.maya import operations
        mock = _instanced_cmds()
        self._run(mock, lambda: operations.scale_selected_cvs(
            2.0, scale_together=True))
        touched = {c.args[0] for c in mock.xform.call_args_list}
        assert touched and all(t.startswith("|A|sharedShape.") for t in touched)

    def test_separate_shapes_are_still_each_scaled(self):
        from control_me.maya import operations
        mock = _instanced_cmds(instanced=False)
        self._run(mock, lambda: operations.scale_selected_cvs(2.0))
        assert mock.setAttr.call_count == 2
