"""Tests for control_creation.py (no Maya required)."""
from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

# Inject Maya stubs directly so this test file can run without PySide.
sys.modules.setdefault("maya", MagicMock())
sys.modules.setdefault("maya.cmds", MagicMock())
sys.modules.setdefault("maya.api", MagicMock())
sys.modules.setdefault("maya.api.OpenMaya", MagicMock())


def _cmds(**overrides) -> MagicMock:
    m = MagicMock()
    m.ls.return_value = []
    m.listRelatives.return_value = []
    m.filterExpand.return_value = []
    m.polyListComponentConversion.return_value = []
    m.polyInfo.return_value = ["EDGE 0: 0 1"]
    m.select.return_value = None
    for k, v in overrides.items():
        setattr(m, k, v)
    return m


class TestUniqueShapeIdentity:
    def test_keeps_name_when_unique(self):
        from control_me.maya.control_creation import unique_shape_identity

        key, label = unique_shape_identity("My Control", {"other"})

        assert key == "my_control"
        assert label == "My Control"

    def test_appends_suffix_when_exists(self):
        from control_me.maya.control_creation import unique_shape_identity

        key, label = unique_shape_identity("My Control", {"my_control", "my_control1"})

        assert key == "my_control2"
        assert label == "My Control 2"


class TestResolveControlSelection:
    def test_prefers_curve_transforms(self):
        from control_me.maya.control_creation import resolve_control_selection

        mock = _cmds()
        mock.ls.return_value = ["curve_ctrl"]
        mock.listRelatives.return_value = ["curveShape"]

        with patch("control_me.maya.control_creation._get_cmds", return_value=mock):
            selection = resolve_control_selection()

        assert selection.kind == "curves"
        assert selection.curve_transforms == ["curve_ctrl"]
        assert selection.edges == []

    def test_a_selected_curve_shape_resolves_to_its_transform(self):
        """Outliner shape row / precise viewport click selects the SHAPE;
        it used to be dropped and Create Control reported no selection."""
        from control_me.maya.control_creation import resolve_control_selection

        mock = _cmds()

        def ls(*args, **kwargs):
            if kwargs.get("selection") and not kwargs.get("transforms"):
                return ["|ctrl|ctrlShape"]
            return []

        def list_relatives(node, **kwargs):
            if kwargs.get("parent"):
                return ["|ctrl"]
            if kwargs.get("type") == "nurbsCurve" and node == "ctrl":
                return ["ctrlShape"]
            return []

        mock.ls.side_effect = ls
        mock.listRelatives.side_effect = list_relatives

        with patch("control_me.maya.control_creation._get_cmds", return_value=mock):
            selection = resolve_control_selection()

        assert selection.kind == "curves"
        assert selection.curve_transforms == ["ctrl"]

    def test_resolves_edges_from_direct_edge_selection(self):
        from control_me.maya.control_creation import resolve_control_selection

        mock = _cmds()

        def filter_expand_side_effect(*args, **kwargs):
            if kwargs.get("selectionMask") == 32:
                return ["mesh.e[0]"]
            return []

        mock.filterExpand.side_effect = filter_expand_side_effect

        with patch("control_me.maya.control_creation._get_cmds", return_value=mock):
            selection = resolve_control_selection()

        assert selection.kind == "edges"
        assert selection.edges == ["mesh.e[0]"]

    def test_returns_invalid_when_nothing_supported_selected(self):
        from control_me.maya.control_creation import resolve_control_selection

        mock = _cmds()

        with patch("control_me.maya.control_creation._get_cmds", return_value=mock):
            selection = resolve_control_selection()

        assert selection.kind == "invalid"
        assert selection.error is not None


class TestCreateShapesFromSelection:
    def test_creates_from_curves(self):
        from control_me.maya.control_creation import ControlSelection, create_shapes_from_selection

        selection = ControlSelection(
            kind="curves",
            curve_transforms=["curve_ctrl"],
            edges=[],
        )
        shapes = [{"cv_positions": [[0, 0, 0], [1, 0, 0]], "degree": 1, "knots": None}]

        with patch("control_me.maya.operations.create_control_from_curves", return_value=(None, shapes)):
            result = create_shapes_from_selection(selection)

        assert result.ok is True
        assert result.shapes_data == shapes

    def test_create_from_edges_selects_new_control(self):
        from control_me.maya.control_creation import ControlSelection, create_shapes_from_selection

        selection = ControlSelection(
            kind="edges",
            curve_transforms=[],
            edges=["mesh.e[0]"],
        )
        ctrl = MagicMock()
        ctrl.name = "ctrl_tmp"
        shapes = [{"cv_positions": [[0, 0, 0], [1, 0, 0]], "degree": 1, "knots": None}]
        mock = _cmds()

        with patch("control_me.maya.control_creation._get_cmds", return_value=mock), \
             patch("control_me.maya.operations.undo_chunk"), \
             patch("control_me.maya.operations.create_control_from_edges", return_value=(ctrl, shapes)):
            result = create_shapes_from_selection(selection)

        assert result.ok is True
        assert result.created_control == "ctrl_tmp"
        mock.select.assert_called_once_with("ctrl_tmp")

    def test_create_from_edges_conversion_error(self):
        from control_me.maya.control_creation import ControlSelection, create_shapes_from_selection

        selection = ControlSelection(
            kind="edges",
            curve_transforms=[],
            edges=["mesh.e[0]"],
        )

        with patch("control_me.maya.operations.undo_chunk"), \
             patch("control_me.maya.operations.create_control_from_edges", side_effect=RuntimeError("boom")):
            result = create_shapes_from_selection(selection)

        assert result.ok is False
        assert result.error == "boom"


class TestNurbsSurfaceSelection:
    """Create from a NURBS surface: its isoparms become the control's curves."""

    @staticmethod
    def _cmds_for(transforms, shapes_by_type, picked_isoparms=()):
        mock = _cmds()
        mock.ls.return_value = list(transforms)
        mock.listRelatives.side_effect = (
            lambda node, **k: list(shapes_by_type.get((node, k.get("type")), []))
        )
        mock.filterExpand.side_effect = (
            lambda *a, **k: list(picked_isoparms) if k.get("selectionMask") == 45 else []
        )
        return mock

    def test_whole_surface_resolves_to_its_span_isoparms(self):
        from control_me.maya.control_creation import resolve_control_selection

        mock = self._cmds_for(
            ["nurbsSphere1"],
            {("nurbsSphere1", "nurbsSurface"): ["|nurbsSphere1|nurbsSphereShape1"]},
        )
        with patch("control_me.maya.control_creation._get_cmds", return_value=mock), \
             patch("control_me.maya.om2_utils.get_nurbs_surface_isoparm_params",
                   return_value=([0.0, 2.0], [1.0])):
            selection = resolve_control_selection()

        assert selection.kind == "isoparms"
        assert selection.isoparms == [
            "|nurbsSphere1|nurbsSphereShape1.u[0.0]",
            "|nurbsSphere1|nurbsSphereShape1.u[2.0]",
            "|nurbsSphere1|nurbsSphereShape1.v[1.0]",
        ]

    def test_selected_isoparms_win_over_the_whole_surface(self):
        from control_me.maya.control_creation import resolve_control_selection

        mock = self._cmds_for([], {}, picked_isoparms=["nurbsSphere1.u[0.5]"])
        with patch("control_me.maya.control_creation._get_cmds", return_value=mock):
            selection = resolve_control_selection()

        assert selection.kind == "isoparms"
        assert selection.isoparms == ["nurbsSphere1.u[0.5]"]

    def test_selected_isoparms_are_found_where_filter_expand_has_no_isoparm_mask(self):
        """Aztek's filterExpand raises on an isoparm ("no object named
        plane.u[0"), so Create from isoparms failed there."""
        from control_me.maya.control_creation import resolve_control_selection

        mock = _cmds()

        def ls(*args, **kwargs):
            if kwargs.get("selection"):
                return ["plane.u[0.5]", "plane.v[1]", "plane.cv[0][0]"]
            if args and args[0] == "plane" and kwargs.get("type") == "nurbsSurface":
                return ["|plane|planeShape"]
            return []

        def filter_expand(*args, **kwargs):
            if kwargs.get("selectionMask") == 45:
                raise RuntimeError("no object named plane.u[0")
            return []

        mock.ls.side_effect = ls
        mock.filterExpand.side_effect = filter_expand
        mock.listRelatives.return_value = []
        with patch("control_me.maya.control_creation._get_cmds", return_value=mock):
            selection = resolve_control_selection()

        assert selection.kind == "isoparms"
        assert selection.isoparms == ["plane.u[0.5]", "plane.v[1]"]

    def test_a_non_mesh_object_is_never_expanded_to_edges(self):
        """Reported live: a selected NURBS sphere reached the mesh fallback
        and filterExpand("nurbsSphere1.e[*]") raised "No object matches
        name". Only transforms with a mesh shape get .e[*] expanded."""
        from control_me.maya.control_creation import resolve_control_selection

        mock = self._cmds_for(["locator1"], {})
        with patch("control_me.maya.control_creation._get_cmds", return_value=mock):
            selection = resolve_control_selection()

        assert selection.kind == "invalid"
        expanded = [c for c in mock.filterExpand.call_args_list if c.args]
        assert expanded == []

    def test_create_from_isoparms_selects_new_control(self):
        from control_me.maya.control_creation import ControlSelection, create_shapes_from_selection

        selection = ControlSelection(kind="isoparms", curve_transforms=[], edges=[],
                                     isoparms=["s.u[0.0]"])
        ctrl = MagicMock()
        ctrl.name = "ctrl_tmp"
        shapes = [{"cv_positions": [[0, 0, 0], [1, 0, 0]], "degree": 3, "knots": None}]
        mock = _cmds()
        with patch("control_me.maya.control_creation._get_cmds", return_value=mock), \
             patch("control_me.maya.operations.undo_chunk"), \
             patch("control_me.maya.operations.create_control_from_isoparms",
                   return_value=(ctrl, shapes)):
            result = create_shapes_from_selection(selection)

        assert result.ok is True
        assert result.shapes_data == shapes
        mock.select.assert_called_once_with("ctrl_tmp")


class TestCreateControlFromIsoparms:
    """A sphere's isoparms are merged into as few curves as possible."""

    @staticmethod
    def _sphere_patches(create_mod):
        """om2 helpers faked as Maya's default nurbsSphere: U periodic over
        0..8 (8 sections), V open over 0..4 (4 spans, poles at 0 and 4)."""
        import math

        def point(u, v):
            theta, phi = 2 * math.pi * u / 8, math.pi * v / 4
            return (math.sin(phi) * math.cos(theta), math.cos(phi),
                    math.sin(phi) * math.sin(theta))

        om2 = MagicMock()
        om2.get_nurbs_surface_isoparm_params.return_value = (
            [float(i) for i in range(8)], [0.0, 1.0, 2.0, 3.0, 4.0])
        om2.get_nurbs_surface_domain.return_value = ((0.0, 8.0), (0.0, 4.0))
        om2.get_nurbs_surface_points.side_effect = (
            lambda surface, uvs: [point(u, v) for u, v in uvs])
        om2.create_nurbs_curve.side_effect = (
            lambda pts, knots, degree: f"crv{len(om2.create_nurbs_curve.call_args_list)}")
        mock = _cmds()
        mock.createNode.return_value = "ctrl_tmp"
        mock.listRelatives.side_effect = lambda node, **k: [f"{node}Shape"]
        mock.exactWorldBoundingBox.return_value = [-1, -1, -1, 1, 1, 1]
        ctrl = MagicMock()
        ctrl.get_all_shapes_data.return_value = [{"degree": 1}]
        return (patch.object(create_mod, "om2_utils", om2),
                patch.object(create_mod, "cmds", mock),
                patch.object(create_mod, "Control", return_value=ctrl)), om2, mock

    def test_a_whole_sphere_becomes_one_curve(self):
        """Reported live: one curve per isoparm split the sphere into
        separate pieces. Meridians, circles and poles all weld, and the
        Euler walk covers every one of them in a single linear curve."""
        from control_me.maya.operations import create as create_mod

        (a, b, c), om2, _ = self._sphere_patches(create_mod)
        shape = "|nurbsSphere1|nurbsSphereShape1"
        isoparms = ([f"{shape}.u[{float(u)!r}]" for u in range(8)]
                    + [f"{shape}.v[{float(v)!r}]" for v in range(5)])
        with a, b, c:
            create_mod.create_control_from_isoparms(isoparms)

        assert om2.create_nurbs_curve.call_count == 1
        points, _knots, degree = om2.create_nurbs_curve.call_args.args
        assert degree == 1
        # Round, not a coarse cage: many points along the walk.
        assert len(points) > 8 * 4 * create_mod.SURFACE_SAMPLES_PER_SPAN

    def test_crossings_land_on_shared_points(self):
        """A u isoparm is sampled at every v isoparm's parameter (and the
        reverse), so where they cross both polylines hold the same point."""
        from control_me.maya.operations import create as create_mod

        (a, b, c), om2, _ = self._sphere_patches(create_mod)
        with a, b, c:
            lines = create_mod._isoparm_polylines("s", [0.5], [1.5])
        meridian, circle = lines
        assert set(meridian) & set(circle)

    def test_raises_when_nothing_converts(self):
        import pytest

        from control_me.maya.operations import create as create_mod

        (a, b, c), om2, _ = self._sphere_patches(create_mod)
        with a, b, c, pytest.raises(RuntimeError):
            create_mod.create_control_from_isoparms(["not an isoparm"])
        om2.create_nurbs_curve.assert_not_called()

    def test_parse_isoparm(self):
        from control_me.maya.operations.create import _parse_isoparm

        assert _parse_isoparm("|a|bShape.u[0.5]") == ("|a|bShape", "u", 0.5)
        assert _parse_isoparm("nurbsSphere1.v[2]") == ("nurbsSphere1", "v", 2.0)
        assert _parse_isoparm("mesh.e[3]") is None


class TestSurfaceIsoparmParams:
    def test_distinct_knots_in_domain_dropping_the_periodic_seam(self):
        from control_me.maya import om2_utils

        fn = MagicMock()
        fn.knotsInU.return_value = [-2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
        fn.knotDomainInU = (0.0, 4.0)
        fn.formInU = "periodic"
        fn.knotsInV.return_value = [0.0, 0.0, 0.0, 1.0, 2.0, 2.0, 2.0]
        fn.knotDomainInV = (0.0, 2.0)
        fn.formInV = "open"
        om = MagicMock()
        om.MFnNurbsSurface.return_value = fn
        om.MFnNurbsSurface.kPeriodic = "periodic"
        with patch.object(om2_utils, "om", om), \
             patch.object(om2_utils, "_surface_dag_path", return_value="dag"):
            us, vs = om2_utils.get_nurbs_surface_isoparm_params("nurbsSphereShape1")

        assert us == [0.0, 1.0, 2.0, 3.0]  # 4.0 is the seam, same line as 0.0
        assert vs == [0.0, 1.0, 2.0]
