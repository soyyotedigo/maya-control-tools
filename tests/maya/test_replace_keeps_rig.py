"""Replace on rig controls: what the rig hangs on a control's curve shapes
(IK/FK visibility, a control box's overrideVisibility, custom attrs, the
utility nodes in between) must survive, whatever the curve count does.

Found by a full-rig test: replacing every control of an mGear-style body cut
the IK/FK switch from 102 controls and deleted 14 reverse nodes, and on a
face it deleted the blink rig's skinClusters and blendShapes.
"""

import maya.cmds as cmds
import pytest

from control_me.maya.control import Control
from control_me.maya.operations import replace_control, replace_controls_in_selection
from control_me.maya.operations.replace import CurveIsDriven
from tests.maya.conftest import needs_curve_deformers


def _library_shape(curves):
    """A library shape dict with ``curves`` circles, as Replace receives it."""
    tmp = cmds.createNode("transform")
    for i in range(curves):
        circle = cmds.circle(normal=(0, 1, 0), radius=1 + i * 0.3, constructionHistory=False)[0]
        cmds.parent(cmds.listRelatives(circle, shapes=True, fullPath=True)[0], tmp, relative=True, shape=True)
        cmds.delete(circle)
    shape = {"name": "lib", "label": "Lib", "shapes": Control(tmp).get_all_shapes_data()}
    cmds.delete(tmp)
    return shape


def _rig_control(curves):
    """A control with ``curves`` square curves, wired like an FK control:
    switch.blend -> reverse -> each shape's visibility, plus a custom attr
    and an x-ray toggle on each shape."""
    ctl = cmds.createNode("transform", name="L_arm_fk_ctl")
    for _ in range(curves):
        sq = cmds.curve(degree=1, point=[(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1), (-1, 0, -1)])
        cmds.parent(cmds.listRelatives(sq, shapes=True, fullPath=True)[0], ctl, relative=True, shape=True)
        cmds.delete(sq)
    switch = cmds.createNode("transform", name="L_arm_ui_ctl")
    cmds.addAttr(switch, longName="blend", attributeType="double", min=0, max=1)
    cmds.addAttr(switch, longName="x_ray", attributeType="bool")
    rev = cmds.createNode("reverse", name="arm_fk_vis_rev")
    cmds.connectAttr(switch + ".blend", rev + ".inputX")
    for sh in cmds.listRelatives(ctl, shapes=True, fullPath=True):
        cmds.connectAttr(rev + ".outputX", sh + ".visibility")
        cmds.connectAttr(switch + ".x_ray", sh + ".alwaysDrawOnTop")
        cmds.addAttr(sh, longName="namingLegacyName", dataType="string")
        cmds.setAttr(sh + ".namingLegacyName", "legacy", type="string")
        cmds.setAttr(sh + ".lineWidth", 2)
    return ctl, switch, rev


def _shapes(node):
    return cmds.listRelatives(node, shapes=True, fullPath=True, noIntermediate=True) or []


@pytest.mark.parametrize("before,after", [(1, 1), (1, 4), (3, 3), (3, 1), (4, 1)])
def test_replace_keeps_the_switch_wiring_whatever_the_curve_count(empty_scene, before, after):
    ctl, switch, rev = _rig_control(before)
    first = cmds.ls(_shapes(ctl)[0], uuid=True)[0]

    replace_control(ctl, _library_shape(after))

    shapes = _shapes(ctl)
    assert len(shapes) == after
    assert cmds.ls(shapes[0], uuid=True)[0] == first, "the control's own shape node is kept"
    assert cmds.objExists(rev), "the switch's reverse node survives"
    for sh in shapes:
        assert cmds.listConnections(sh + ".visibility", source=True, plugs=True) == [rev + ".outputX"]
        assert cmds.listConnections(sh + ".alwaysDrawOnTop", source=True, plugs=True) == [switch + ".x_ray"]
        assert cmds.getAttr(sh + ".namingLegacyName") == "legacy"
        assert cmds.getAttr(sh + ".lineWidth") == 2
    cmds.setAttr(switch + ".blend", 1)
    assert not any(cmds.getAttr(sh + ".visibility") for sh in shapes), "the switch still hides it"


def test_override_visibility_stays_on_when_the_colour_is_cleared(empty_scene):
    """A control box hides controls through overrideVisibility, which only
    works while overrideEnabled is on -- clearing the colour must not turn
    it off."""
    ctl = cmds.circle(constructionHistory=False, name="C_jaw_ctl")[0]
    sh = _shapes(ctl)[0]
    box = cmds.createNode("transform", name="ctrlBox")
    cmds.addAttr(box, longName="ACtrlVis", attributeType="bool")
    cmds.setAttr(sh + ".overrideEnabled", True)
    cmds.setAttr(sh + ".overrideColor", 13)
    cmds.connectAttr(box + ".ACtrlVis", sh + ".overrideVisibility")

    replace_control(ctl, _library_shape(1), replace_color=True)

    sh = _shapes(ctl)[0]
    assert cmds.getAttr(sh + ".overrideEnabled")
    assert cmds.getAttr(sh + ".overrideColor") == 0
    assert cmds.listConnections(sh + ".overrideVisibility", source=True, plugs=True) == ["ctrlBox.ACtrlVis"]


@needs_curve_deformers
def test_a_deformed_control_is_skipped_and_left_untouched(empty_scene):
    ctl = cmds.circle(constructionHistory=False, name="L_lid_curve_ctl")[0]
    joint = cmds.createNode("joint")
    skin = cmds.skinCluster(joint, ctl)[0]
    cvs = cmds.getAttr(_shapes(ctl)[0] + ".spans")

    with pytest.raises(CurveIsDriven):
        replace_control(ctl, _library_shape(2))

    assert cmds.objExists(skin)
    assert len(_shapes(ctl)) == 1 and cmds.getAttr(_shapes(ctl)[0] + ".spans") == cvs


@needs_curve_deformers
def test_a_curve_the_rig_reads_is_skipped(empty_scene):
    """A blink's closed-lid curve is a blendShape target: its shape is the
    rig, and changing it moved every lid control."""
    target = cmds.circle(constructionHistory=False, name="L_closed_lid_curve_ctl")[0]
    base = cmds.circle(constructionHistory=False, name="L_lid_curve")[0]
    cmds.blendShape(target, base)

    with pytest.raises(CurveIsDriven):
        replace_control(target, _library_shape(1))


def test_plain_construction_history_is_baked_and_replaced(empty_scene):
    ctl = cmds.circle(constructionHistory=True, name="hand_made_ctl")[0]

    replace_control(ctl, _library_shape(2))

    assert len(_shapes(ctl)) == 2
    assert not cmds.ls(type="makeNurbCircle")


@needs_curve_deformers
def test_a_batch_skips_the_driven_control_and_replaces_the_rest(empty_scene):
    free, _switch, rev = _rig_control(1)
    driven = cmds.circle(constructionHistory=False, name="L_lid_curve_ctl")[0]
    cmds.skinCluster(cmds.createNode("joint"), driven)
    shape = _library_shape(3)  # before selecting: building it changes the selection
    cmds.select(free, driven)

    assert replace_controls_in_selection(shape) == 1

    assert len(_shapes(free)) == 3 and cmds.objExists(rev)
    assert len(_shapes(driven)) == 1


def test_one_undo_restores_the_control_exactly(empty_scene):
    ctl, _switch, rev = _rig_control(3)
    before = [cmds.ls(sh, uuid=True)[0] for sh in _shapes(ctl)]
    shape = _library_shape(1)
    cmds.select(ctl)

    replace_controls_in_selection(shape)
    cmds.undo()

    assert [cmds.ls(sh, uuid=True)[0] for sh in _shapes(ctl)] == before
    assert all(cmds.listConnections(sh + ".visibility", source=True, plugs=True) == [rev + ".outputX"]
               for sh in _shapes(ctl))


def test_an_offset_shape_on_a_turned_control_stays_where_it_was(empty_scene):
    """The new shape goes back to the old one's place in the control's own
    space. Aztek's object-space ``move`` of CVs went another way on a
    rotated control, so the new shape landed somewhere else."""
    ctl = cmds.circle(name="spine_ctl", center=(0, 3, 4), constructionHistory=False)[0]
    cmds.setAttr(ctl + ".rotate", 15, 45, 30)

    def centre():
        flat = cmds.xform(ctl + ".cv[*]", query=True, objectSpace=True, translation=True)
        pts = [flat[i:i + 3] for i in range(0, len(flat), 3)]
        return [(min(p[i] for p in pts) + max(p[i] for p in pts)) / 2 for i in range(3)]

    before = centre()

    replace_control(ctl, _library_shape(1))

    assert centre() == pytest.approx(before, abs=1e-3)


def _two_curve_control(offset=(0, 0, 0)):
    """A control with two square curves, its CVs away from the pivot by
    ``offset`` (so Replace moves the new curves back there)."""
    ctl = cmds.createNode("transform", name="L_eyebrow_ctl")
    ox, oy, oz = offset
    for size in (1, 2):
        sq = cmds.curve(degree=1, point=[(ox - size, oy, oz - size), (ox + size, oy, oz - size),
                                         (ox + size, oy, oz + size), (ox - size, oy, oz + size),
                                         (ox - size, oy, oz - size)])
        cmds.parent(cmds.listRelatives(sq, shapes=True, fullPath=True)[0], ctl, relative=True, shape=True)
        cmds.delete(sq)
    return ctl


def test_a_surplus_curve_that_is_only_in_a_set_is_removed(empty_scene):
    """Reported live on a face rig: every shape was in FaceAllSet, and
    Replace refused a one-curve shape because the second curve "fed" the
    set. Leaving a set breaks nothing: the control stays in it."""
    ctl = _two_curve_control()
    shapes = _shapes(ctl)
    face_set = cmds.sets([ctl] + shapes, name="FaceAllSet")

    replace_control(ctl, _library_shape(1))

    after = _shapes(ctl)
    assert len(after) == 1
    members = cmds.sets(face_set, query=True) or []
    assert cmds.ls(ctl)[0] in members
    assert cmds.ls(after[0])[0] in [cmds.ls(m)[0] for m in members]


def test_a_surplus_curve_another_node_reads_is_kept_hidden(empty_scene, caplog):
    ctl = _two_curve_control()
    read = _shapes(ctl)[1]
    info = cmds.createNode("curveInfo")
    cmds.connectAttr(read + ".worldSpace[0]", info + ".inputCurve")
    length = cmds.getAttr(info + ".arcLength")

    replace_control(ctl, _library_shape(1))

    assert len(_shapes(ctl)) == 1, "only the new curve is drawn"
    assert cmds.objExists(read) and cmds.getAttr(read + ".intermediateObject")
    assert cmds.listConnections(info + ".inputCurve", source=True, shapes=True) \
        == [cmds.ls(read)[0]]
    assert cmds.getAttr(info + ".arcLength") == pytest.approx(length)
    assert f"kept the curve {read.rpartition('|')[2]} hidden" in caplog.text


def test_the_controls_intermediate_curve_is_left_alone(empty_scene):
    """The face rig's control also carried an intermediate region curve
    feeding a transformGeometry. Replace renamed every curve under the
    transform and moved all their CVs, that one included."""
    ctl = _two_curve_control(offset=(10, 0, 0))
    region = cmds.curve(degree=1, point=[(9, 0, 0), (11, 0, 0), (11, 1, 0)])
    orig = cmds.parent(cmds.listRelatives(region, shapes=True, fullPath=True)[0], ctl,
                       relative=True, shape=True)[0]
    cmds.delete(region)
    orig = cmds.rename(orig, "EyeBrowRegion1_LOrigShape")
    cmds.setAttr(orig + ".intermediateObject", True)
    tg = cmds.createNode("transformGeometry", name="EyeBrowRegion_LTG")
    cmds.connectAttr(orig + ".worldSpace[0]", tg + ".inputGeometry")
    # One xform query: getAttr .cv[*] comes back nested in Maya and flat in
    # Aztek, and pytest 9's approx refuses the nested form.
    cvs = cmds.xform(orig + ".cv[*]", query=True, translation=True, objectSpace=True)

    replace_control(ctl, _library_shape(1))

    assert cmds.objExists("EyeBrowRegion1_LOrigShape")
    after = cmds.xform("EyeBrowRegion1_LOrigShape.cv[*]", query=True, translation=True,
                       objectSpace=True)
    assert after == pytest.approx(cvs)
    assert cmds.listConnections(tg + ".inputGeometry", source=True, shapes=True) \
        == ["EyeBrowRegion1_LOrigShape"]
