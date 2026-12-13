"""Colour, width and CV edits on what a production rig looks like.

Found recording the README demos on Autodesk's Emma rig: two controls share
a short name (both of Emma's hands have a ``leftHand_CTRL``), and the root
control's drawing override is driven by a display layer. By side and Width
stopped with "More than one object matches name", and a colour preset on a
selection holding the root recoloured nothing at all.
"""

import maya.cmds as cmds
import pytest

from control_me.maya.operations import (
    move_selected_cvs,
    scale_selected_cvs,
    set_selected_controls_color,
    set_selected_controls_color_by_side,
    set_selected_line_width,
)


def _control(name, parent):
    ctl = cmds.circle(name=name, constructionHistory=False)[0]
    return cmds.parent(ctl, parent)[0] if parent else ctl


def _twins():
    """Two controls called ``left_hand_ctl``, one under each arm group."""
    arms = [cmds.createNode("transform", name=n) for n in ("arm_a_grp", "arm_b_grp")]
    return [cmds.ls(_control("left_hand_ctl", a), long=True)[0] for a in arms]


def _shape(ctl):
    return cmds.listRelatives(ctl, shapes=True, fullPath=True)[0]


def _rgb(ctl):
    sh = _shape(ctl)
    return tuple(round(cmds.getAttr(f"{sh}.overrideColor{c}"), 3) for c in "RGB")


def _cv0(ctl):
    return cmds.xform(f"{ctl}.cv[0]", query=True, worldSpace=True, translation=True)


def _colored(ctl, _before):
    return bool(cmds.getAttr(_shape(ctl) + ".overrideEnabled"))


def _wide(ctl, _before):
    return cmds.getAttr(_shape(ctl) + ".lineWidth") == 3.0


def _moved(ctl, before):
    return _cv0(ctl) != pytest.approx(before)


@pytest.mark.parametrize("op, edited", [
    (lambda: set_selected_controls_color((1.0, 0.5, 0.0)), _colored),
    (lambda: set_selected_controls_color_by_side(("left_", "right_")), _colored),
    (lambda: set_selected_line_width(3), _wide),
    (lambda: scale_selected_cvs(1.5), _moved),
    (lambda: move_selected_cvs(1.0, axes="y"), _moved),
], ids=["color", "by_side", "width", "scale", "move"])
def test_controls_sharing_a_short_name_are_both_edited(empty_scene, op, edited):
    twins = _twins()
    before = [_cv0(t) for t in twins]
    cmds.select(twins)

    assert op() == 2

    for t, b in zip(twins, before):
        assert edited(t, b), f"{t} was not edited"


def test_a_control_whose_override_the_rig_drives_does_not_stop_the_others(empty_scene):
    root = _control("root_ctl", None)
    hand = _control("hand_ctl", None)
    layer = cmds.createDisplayLayer(name="ctl_LYR", empty=True)
    cmds.editDisplayLayerMembers(layer, _shape(root), noRecurse=True)
    # The layer holds the shape itself, as Emma's body_LYR holds her root
    # control's: none of the shape's drawing overrides can be set.
    assert not cmds.getAttr(_shape(root) + ".overrideEnabled", settable=True)
    cmds.select(root, hand)

    set_selected_controls_color((1.0, 0.5, 0.0))

    assert cmds.getAttr(_shape(hand) + ".overrideEnabled")
    assert _rgb(hand) == (1.0, 0.5, 0.0)
