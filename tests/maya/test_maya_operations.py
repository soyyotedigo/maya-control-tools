"""
Real Maya integration tests for control_me.maya.operations.

Requires mayapy:
    mayapy -m pytest tests/maya/test_maya_operations.py -v
"""
import maya.cmds as cmds

from control_me.maya.operations import (
    create_control_from_curves,
    create_control_from_edges,
    replace_control,
    rotate_control_cvs,
    undo_chunk,
)

# ---------------------------------------------------------------------------
# rotate_control_cvs
# ---------------------------------------------------------------------------

class TestRotateControlCvs:
    def test_cvs_move_after_rotation(self, empty_scene):
        """Rotating CVs around Y must change their positions."""
        circle = cmds.circle(name="test_ctrl", normal=(0, 1, 0))[0]
        shape = cmds.listRelatives(circle, shapes=True)[0]

        before = [
            cmds.xform(cv, q=True, objectSpace=True, translation=True)
            for cv in cmds.ls(f"{shape}.cv[*]", flatten=True)
        ]
        rotate_control_cvs(circle, "y", 90.0)
        after = [
            cmds.xform(cv, q=True, objectSpace=True, translation=True)
            for cv in cmds.ls(f"{shape}.cv[*]", flatten=True)
        ]
        assert before != after, "CV positions should change after rotation"

    def test_four_rotations_returns_to_original(self, empty_scene):
        """Four 90° rotations around Z must return CVs to their start positions."""
        circle = cmds.circle(name="test_ctrl", normal=(0, 0, 1))[0]
        shape = cmds.listRelatives(circle, shapes=True)[0]
        cvs = cmds.ls(f"{shape}.cv[*]", flatten=True)

        before = [cmds.xform(cv, q=True, objectSpace=True, translation=True) for cv in cvs]
        for _ in range(4):
            rotate_control_cvs(circle, "z", 90.0)
        after = [cmds.xform(cv, q=True, objectSpace=True, translation=True) for cv in cvs]

        for b, a in zip(before, after):
            assert abs(b[0] - a[0]) < 1e-3
            assert abs(b[1] - a[1]) < 1e-3
            assert abs(b[2] - a[2]) < 1e-3


# ---------------------------------------------------------------------------
# create_control_from_edges
# ---------------------------------------------------------------------------

class TestCreateControlFromEdges:
    def test_creates_nurbs_curve(self, empty_scene):
        """A cube's edges should produce a transform with nurbsCurve shapes."""
        cube = cmds.polyCube()[0]
        edges = cmds.filterExpand(f"{cube}.e[*]", selectionMask=32, expand=True)
        ctrl, shapes_data = create_control_from_edges(edges)
        assert ctrl is not None
        shapes = cmds.listRelatives(ctrl.name, shapes=True, type="nurbsCurve") or []
        assert len(shapes) > 0, "Expected at least one nurbsCurve shape"

    def test_shapes_data_populated(self, empty_scene):
        """shapes_data must contain cv_positions, degree, and knots for each shape."""
        cube = cmds.polyCube()[0]
        edges = cmds.filterExpand(f"{cube}.e[*]", selectionMask=32, expand=True)
        _, shapes_data = create_control_from_edges(edges)
        assert len(shapes_data) > 0
        for sd in shapes_data:
            assert "cv_positions" in sd
            assert "degree" in sd
            assert "knots" in sd

    def test_the_mesh_is_left_as_it_was(self, empty_scene):
        """Aztek's delete(constructionHistory=True) on the new curve went on
        up to the mesh it was read from and deleted its shape: Create from
        edges destroyed the user's mesh."""
        cyl = cmds.polyCylinder(name="body_geo", subdivisionsX=20,
                                constructionHistory=False)[0]

        def on_bottom_rim(vertex):
            x, y, z = cmds.pointPosition(vertex, world=True)
            return y < -0.99 and x * x + z * z > 0.98

        # The bottom border: one plain loop (the polyToCurve path, not the
        # branching one a cap's inner edges would take).
        edges = [e for e in cmds.ls(f"{cyl}.e[*]", flatten=True)
                 if all(on_bottom_rim(v) for v in cmds.ls(
                     cmds.polyListComponentConversion(e, toVertex=True),
                     flatten=True))]
        faces = cmds.polyEvaluate(cyl, face=True)
        assert len(edges) == 20

        ctrl, _ = create_control_from_edges(edges)

        assert cmds.listRelatives(cyl, shapes=True, type="mesh")
        assert cmds.polyEvaluate(cyl, face=True) == faces
        shape = cmds.listRelatives(ctrl.name, shapes=True, fullPath=True)[0]
        assert not cmds.listConnections(f"{shape}.create", source=True,
                                        destination=False)


# ---------------------------------------------------------------------------
# replace_control
# ---------------------------------------------------------------------------

class TestReplaceControl:
    def test_cv_count_changes(self, empty_scene):
        """Replacing a circle with a square should change the CV count."""
        circle = cmds.circle(name="original_ctrl", sections=8)[0]
        circle_shape = cmds.listRelatives(circle, shapes=True)[0]
        cv_count_before = len(cmds.ls(f"{circle_shape}.cv[*]", flatten=True))

        # Build a square-ish shape with a different CV count.
        square = cmds.circle(name="square_src", sections=4)[0]
        from control_me.maya.control import Control
        square_ctrl = Control(name=square)
        shape_dict = {"name": "square", "label": "Square", "shapes": square_ctrl.get_all_shapes_data()}

        replace_control(circle, shape_dict)
        new_shapes = cmds.listRelatives(circle, shapes=True, type="nurbsCurve") or []
        assert len(new_shapes) > 0, "Replaced control must still have curve shapes"
        cv_count_after = len(cmds.ls(f"{new_shapes[0]}.cv[*]", flatten=True))
        assert cv_count_before != cv_count_after, "CV count should differ after replace"

    def test_transform_node_preserved(self, empty_scene):
        """The original transform node must survive shape replacement."""
        circle = cmds.circle(name="keep_me")[0]
        square = cmds.circle(name="src_shape", sections=4)[0]
        from control_me.maya.control import Control
        square_ctrl = Control(name=square)
        shape_dict = {"name": "square", "label": "Square", "shapes": square_ctrl.get_all_shapes_data()}

        replace_control(circle, shape_dict)
        assert cmds.objExists("keep_me"), "Original transform must still exist"


# ---------------------------------------------------------------------------
# create_control_from_curves
# ---------------------------------------------------------------------------

class TestCreateControlFromCurves:
    def test_captures_shapes_data(self, empty_scene):
        """Capturing a NURBS circle must produce non-empty shapes_data."""
        circle = cmds.circle(name="src_circle")[0]
        ctrl, shapes_data = create_control_from_curves([circle])
        assert ctrl is not None
        assert len(shapes_data) > 0

    def test_shapes_data_has_required_keys(self, empty_scene):
        circle = cmds.circle(name="src_circle")[0]
        _, shapes_data = create_control_from_curves([circle])
        for sd in shapes_data:
            assert "cv_positions" in sd
            assert "degree" in sd
            assert "knots" in sd


# ---------------------------------------------------------------------------
# undo_chunk
# ---------------------------------------------------------------------------

class TestUndoChunk:
    def test_undo_chunk_pairs_info_calls(self, empty_scene):
        """undo_chunk must open and close an undo chunk without raising."""
        with undo_chunk("test_chunk"):
            cmds.sphere(name="undo_test_sphere")
        assert cmds.objExists("undo_test_sphere")

    def test_undo_removes_node(self, empty_scene):
        """Objects created inside undo_chunk must be removable with one undo."""
        with undo_chunk("create_sphere"):
            cmds.sphere(name="undo_sphere")
        assert cmds.objExists("undo_sphere")
        cmds.undo()
        assert not cmds.objExists("undo_sphere"), "Undo should remove the sphere"



# ---------------------------------------------------------------------------
# The selection after an edit -- Aztek selects the CVs it moves
# ---------------------------------------------------------------------------

import pytest  # noqa: E402

from control_me.maya.operations.cv_ops import (  # noqa: E402
    center_selected_cvs_on_pivot,
    move_selected_cvs,
    rotate_selected_cvs,
    scale_selected_cvs,
)


@pytest.mark.parametrize("edit", [
    lambda: rotate_selected_cvs("x", 90),
    lambda: scale_selected_cvs(1.25),
    lambda: move_selected_cvs(1.0, "x"),
    lambda: center_selected_cvs_on_pivot(),
], ids=["rotate", "scale", "move", "center"])
def test_the_control_stays_selected_after_an_edit(empty_scene, edit):
    """In Aztek move/rotate/scale of CVs select those CVs: the user was left
    with CVs selected instead of the control, and the next click failed."""
    ctl = cmds.circle(name="L_arm_ctl", constructionHistory=False)[0]
    cmds.selectMode(object=True)
    # Read back rather than assumed: Maya's batch mode has no selection
    # mode to set, and answers False whatever was asked.
    object_mode = cmds.selectMode(query=True, object=True)
    cmds.select(ctl)

    edit()

    assert cmds.ls(selection=True) == [ctl]
    # Aztek also switched to component mode, and stayed there.
    assert cmds.selectMode(query=True, object=True) == object_mode


def test_two_edits_in_a_row_both_apply(empty_scene):
    ctl = cmds.circle(name="L_arm_ctl", constructionHistory=False)[0]
    cmds.select(ctl)

    assert rotate_selected_cvs("x", 90) == 1
    assert rotate_selected_cvs("x", -90) == 1


def test_selected_isoparms_resolve_for_create(empty_scene):
    """Aztek's filterExpand has no isoparm mask: selected isoparms were not
    found, and Create from them said there was nothing valid selected."""
    from control_me.maya.control_creation import resolve_control_selection
    from control_me.maya.om2_utils import get_nurbs_surface_isoparm_params

    plane = cmds.nurbsPlane(name="plane", patchesU=2, patchesV=2)[0]
    shape = cmds.listRelatives(plane, shapes=True, fullPath=True)[0]
    # The middle span isoparms: Maya parameterizes this plane 0..1, Aztek 0..2.
    us, vs = get_nurbs_surface_isoparm_params(shape)
    cmds.select(f"{plane}.u[{us[1]:g}]", f"{plane}.v[{vs[1]:g}]")

    selection = resolve_control_selection()

    assert selection.kind == "isoparms"
    assert len(selection.isoparms) == 2


# ---------------------------------------------------------------------------
# Components of a parented node -- Aztek's objectsOnly gives the transform
# ---------------------------------------------------------------------------


def test_cvs_of_a_child_control_resolve_to_that_control(empty_scene):
    """Aztek's objectsOnly turns "elbow.cv[0]" into the transform "elbow"
    (Maya: its shape). Taken for a shape, it climbed one level too far:
    Replace or a colour on the elbow's CVs changed the upper arm."""
    from control_me.maya.operations._selection import selected_transforms

    arm = cmds.circle(name="L_upperArm_ctl", constructionHistory=False)[0]
    elbow = cmds.circle(name="L_elbow_ctl", constructionHistory=False)[0]
    cmds.parent(elbow, arm)
    cmds.select(f"{elbow}.cv[0:3]")

    assert selected_transforms(cmds) == [elbow]


def test_edges_of_a_mesh_under_a_control_create_from_the_edges(empty_scene):
    """The same climb made Create from edges of a mesh parented under a
    control use that control instead, and no new control appeared."""
    from control_me.maya.control_creation import resolve_control_selection

    ctl = cmds.circle(name="C_chest_ctl", constructionHistory=False)[0]
    mesh = cmds.polyCylinder(name="C_torso_geo", constructionHistory=False)[0]
    cmds.parent(mesh, ctl)
    cmds.select(f"{mesh}.e[0:3]")

    selection = resolve_control_selection()

    assert selection.kind == "edges"
    assert selection.curve_transforms == []
    assert len(selection.edges) == 4


# ---------------------------------------------------------------------------
# CV edits never select the CVs, and give Maya's result in every host
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("drag", [
    lambda: __import__("control_me.maya.operations.cv_ops", fromlist=["x"]).MoveDragSession.start(axes="x"),
    lambda: __import__("control_me.maya.operations.cv_ops", fromlist=["x"]).ScaleDragSession.start(),
    lambda: __import__("control_me.maya.operations.cv_ops", fromlist=["x"]).RotateDragSession.start(axes="y"),
], ids=["move", "scale", "rotate"])
def test_a_drag_never_selects_the_cvs(empty_scene, drag):
    """Aztek's move/scale/rotate of CVs select them: dragging a Fine adjust
    bar showed the control in component mode until the mouse was let go."""
    ctl = cmds.circle(name="L_arm_ctl", constructionHistory=False)[0]
    cmds.select(ctl)

    session = drag()
    try:
        session.apply(1.1)
        assert cmds.ls(selection=True) == [ctl]
    finally:
        session.end()


def _rotated_offset_control():
    """A control turned on all three axes, its CVs off the origin and its
    rotate and scale pivots apart -- where the hosts' commands disagree."""
    ctl = cmds.circle(name="ctl", center=(3, 1, 0), constructionHistory=False)[0]
    cmds.setAttr(f"{ctl}.translate", 5, 2, 1)
    cmds.setAttr(f"{ctl}.rotate", 10, 20, 30)
    cmds.xform(ctl, objectSpace=True, rotatePivot=(1, 4, 2), scalePivot=(-2, 1, 3))
    shape = cmds.listRelatives(ctl, shapes=True, fullPath=True)[0]
    return ctl, shape


def _cvs(shape):
    flat = cmds.xform(f"{shape}.cv[*]", query=True, objectSpace=True, translation=True)
    return [flat[i:i + 3] for i in range(0, len(flat), 3)]


def _assert_points(actual, expected):
    assert len(actual) == len(expected)
    for a, e in zip(actual, expected):
        assert a == pytest.approx(e, abs=1e-6)


def test_move_offsets_along_the_controls_own_axes(empty_scene):
    """What Maya's object-space move does; Aztek's went another way."""
    from control_me.maya.operations.cv_ops import move_control_cvs

    ctl, shape = _rotated_offset_control()
    before = _cvs(shape)

    move_control_cvs(ctl, 1.5, axes="xz")

    _assert_points(_cvs(shape), [[x + 1.5, y, z + 1.5] for x, y, z in before])


def test_scale_is_about_the_scale_pivot(empty_scene):
    """What Maya's scale of the CVs does; Aztek's used their centroid."""
    from control_me.maya.operations.cv_ops import scale_control_cvs

    ctl, shape = _rotated_offset_control()
    before = _cvs(shape)
    sp = cmds.xform(ctl, query=True, objectSpace=True, scalePivot=True)

    scale_control_cvs(ctl, 1.5)

    _assert_points(_cvs(shape), [[c + (v - c) * 1.5 for v, c in zip(p, sp)]
                                 for p in before])


def test_rot_90_is_about_the_rotate_pivot(empty_scene):
    """What Maya's rotate of the CVs does; Aztek's turned about another point."""
    from control_me.maya.operations.cv_ops import rotate_control_cvs

    ctl, shape = _rotated_offset_control()
    before = _cvs(shape)
    px, py, pz = cmds.xform(ctl, query=True, objectSpace=True, rotatePivot=True)

    rotate_control_cvs(ctl, "x", 90.0)

    # +90 around X, right-handed: (y, z) -> (-z, y) about the pivot.
    _assert_points(_cvs(shape), [[x, py - (z - pz), pz + (y - py)]
                                 for x, y, z in before])
