"""Loading a snapshot and Mirror reshape rig controls too: what the rig hangs
on a control's curve shapes (IK/FK visibility through a reverse node, custom
attrs, x-ray) must survive when the curve count changes.

Both used to delete the curve shapes they could not reuse: a snapshot
loaded after a Replace changed the curve count rebuilt every shape and cut
the IK/FK switch; Mirror deleted surplus curves and gave added ones only a
colour.
"""

import maya.cmds as cmds
import pytest

from control_me.maya.operations import mirror_selected_controls
from control_me.maya.scene_snapshot import load_scene_snapshot, save_scene_snapshot
from tests.maya.conftest import needs_curve_deformers


def _square():
    sq = cmds.curve(degree=1, point=[(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1), (-1, 0, -1)])
    shape = cmds.listRelatives(sq, shapes=True, fullPath=True)[0]
    return sq, shape


def _control(name, curves, switch=None):
    """``curves`` squares under ``name``; with ``switch``, wired like an FK
    control: switch.blend -> reverse -> each shape's visibility, plus a
    custom attr and an x-ray toggle on each shape."""
    ctl = cmds.createNode("transform", name=name)
    for _ in range(curves):
        sq, shape = _square()
        cmds.parent(shape, ctl, relative=True, shape=True)
        cmds.delete(sq)
    if switch is None:
        return ctl, None
    rev = cmds.createNode("reverse", name=f"{name}_vis_rev")
    cmds.connectAttr(switch + ".blend", rev + ".inputX")
    for sh in _shapes(ctl):
        cmds.connectAttr(rev + ".outputX", sh + ".visibility")
        cmds.connectAttr(switch + ".x_ray", sh + ".alwaysDrawOnTop")
        cmds.addAttr(sh, longName="namingLegacyName", dataType="string")
        cmds.setAttr(sh + ".namingLegacyName", "legacy", type="string")
    return ctl, rev


def _switch():
    switch = cmds.createNode("transform", name="arm_ui_ctl")
    cmds.addAttr(switch, longName="blend", attributeType="double", min=0, max=1)
    cmds.addAttr(switch, longName="x_ray", attributeType="bool")
    return switch


def _shapes(node):
    return cmds.listRelatives(node, shapes=True, fullPath=True, noIntermediate=True) or []


def _assert_wired(ctl, switch, rev):
    shapes = _shapes(ctl)
    assert cmds.objExists(rev), "the switch's reverse node survives"
    for sh in shapes:
        assert cmds.listConnections(sh + ".visibility", source=True, plugs=True) == [rev + ".outputX"]
        assert cmds.listConnections(sh + ".alwaysDrawOnTop", source=True, plugs=True) == [switch + ".x_ray"]
        assert cmds.getAttr(sh + ".namingLegacyName") == "legacy"
    cmds.setAttr(switch + ".blend", 1)
    assert not any(cmds.getAttr(sh + ".visibility") for sh in shapes), "the switch still hides it"


def _set_curve_count(ctl, count):
    """Change ``ctl``'s curve count the way Replace does, keeping the wiring."""
    from control_me.maya.curve_swap import swap_curves

    tmp = cmds.createNode("transform")
    for i in range(count):
        circle = cmds.circle(radius=1 + i * 0.3, constructionHistory=False)[0]
        cmds.parent(cmds.listRelatives(circle, shapes=True, fullPath=True)[0], tmp, relative=True, shape=True)
        cmds.delete(circle)
    swap_curves(cmds, ctl, cmds.listRelatives(tmp, shapes=True, fullPath=True))
    cmds.delete(tmp)


@pytest.mark.parametrize("saved,now", [(1, 4), (3, 1), (2, 3)])
def test_loading_a_snapshot_across_a_curve_count_change_keeps_the_wiring(
        empty_scene, tmp_path, saved, now):
    switch = _switch()
    ctl, rev = _control("L_arm_fk_ctl", saved, switch)
    first = cmds.ls(_shapes(ctl)[0], uuid=True)[0]
    path = str(tmp_path / "snap.json")
    save_scene_snapshot(path, [cmds.ls(ctl, long=True)[0]])
    _set_curve_count(ctl, now)

    result = load_scene_snapshot(path)

    assert result.replaced == ["L_arm_fk_ctl"]
    assert len(_shapes(ctl)) == saved
    assert cmds.ls(_shapes(ctl)[0], uuid=True)[0] == first, "the control's own shape node is kept"
    _assert_wired(ctl, switch, rev)


def test_loading_a_snapshot_never_deletes_a_mesh_on_the_control(empty_scene, tmp_path):
    ctl, _rev = _control("L_hand_ctl", 1)
    mesh = cmds.polyCube()[0]
    cmds.parent(cmds.listRelatives(mesh, shapes=True, fullPath=True)[0], ctl, relative=True, shape=True)
    cmds.delete(mesh)
    path = str(tmp_path / "snap.json")
    save_scene_snapshot(path, [cmds.ls(ctl, long=True)[0]])
    _set_curve_count(ctl, 2)

    load_scene_snapshot(path)

    assert cmds.listRelatives(ctl, shapes=True, type="mesh")


@needs_curve_deformers
def test_a_deformed_control_whose_curves_changed_is_skipped(empty_scene, tmp_path):
    ctl, _rev = _control("L_lid_ctl", 2)
    path = str(tmp_path / "snap.json")
    save_scene_snapshot(path, [cmds.ls(ctl, long=True)[0]])
    _set_curve_count(ctl, 1)
    skin = cmds.skinCluster(cmds.createNode("joint"), ctl)[0]

    result = load_scene_snapshot(path)

    assert result.replaced == []
    assert cmds.objExists(skin)
    assert len(_shapes(ctl)) == 1


@pytest.mark.parametrize("source,target", [(3, 1), (1, 3)])
def test_mirror_across_a_curve_count_change_keeps_the_target_wiring(empty_scene, source, target):
    switch = _switch()
    src, _ = _control("L_arm_fk_ctl", source)
    dst, rev = _control("R_arm_fk_ctl", target, switch)
    first = cmds.ls(_shapes(dst)[0], uuid=True)[0]
    cmds.select(src)

    mirrored, _missing, skipped = mirror_selected_controls("x")

    assert (mirrored, skipped) == (1, 0)
    assert len(_shapes(dst)) == source
    assert cmds.ls(_shapes(dst)[0], uuid=True)[0] == first
    _assert_wired(dst, switch, rev)


def test_mirror_keeps_a_surplus_curve_that_feeds_the_rig_hidden(empty_scene):
    """It used to skip the whole target; the curve now stays, not drawn,
    and what reads it keeps reading the same geometry."""
    src, _ = _control("L_arm_fk_ctl", 1)
    dst, _ = _control("R_arm_fk_ctl", 2)
    read = _shapes(dst)[1]
    info = cmds.createNode("curveInfo")
    cmds.connectAttr(read + ".worldSpace[0]", info + ".inputCurve")
    length = cmds.getAttr(info + ".arcLength")
    cmds.select(src)

    mirrored, _missing, skipped = mirror_selected_controls("x")

    assert (mirrored, skipped) == (1, 0)
    assert len(_shapes(dst)) == 1
    assert cmds.getAttr(read + ".intermediateObject")
    assert cmds.getAttr(info + ".arcLength") == pytest.approx(length)
