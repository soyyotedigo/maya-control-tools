"""Real-Maya scoped multi-shape snapshots, without a ControlMe window."""

from typing import Any

import maya.cmds as cmds
import pytest

from control_me import api
from control_me.maya.control import Control


def test_component_snapshot_rebuilds_multiple_colors_without_touching_trs(
    empty_scene: Any,
    tmp_path: Any,
) -> None:
    control = cmds.circle(name="test_ctl", constructionHistory=False)[0]
    extra = cmds.curve(name="accent_tmp", degree=1, point=[(0, 0, 0), (1, 1, 0), (2, 0, 0)])
    shape = cmds.listRelatives(extra, shapes=True, fullPath=True)[0]
    shape = cmds.parent(shape, control, shape=True, relative=True)[0]
    cmds.rename(shape, "test_accentShape")
    cmds.delete(extra)
    for shape, rgb in zip(cmds.listRelatives(control, shapes=True), [(0, 0, 1), (1, 0, 0)]):
        cmds.setAttr(shape + ".overrideEnabled", True)
        cmds.setAttr(shape + ".overrideRGBColors", True)
        cmds.setAttr(shape + ".overrideColorRGB", *rgb)
    expected = Control(control).get_all_shapes_data(space="object")
    path = str(tmp_path / "controls.json")
    api.save_controls_snapshot(path, [control])
    cmds.delete(control)
    control = cmds.circle(name="test_ctl", constructionHistory=False)[0]
    cmds.setAttr(control + ".translate", 4.0, 5.0, 6.0)
    cmds.setAttr(control + ".rotate", 15.0, 20.0, -35.0)
    before = cmds.getAttr(control + ".matrix")
    other = cmds.circle(name="other_ctl", constructionHistory=False)[0]
    other_uuid = cmds.ls(other, uuid=True)
    result = api.load_controls_snapshot(path, [control], allow_rebuild=True)
    actual = Control(control).get_all_shapes_data(space="object")
    assert len(actual) == 2
    assert result.replaced == [control]
    for restored, saved in zip(actual, expected):
        assert restored["degree"] == saved["degree"]
        assert restored["form"] == saved["form"]
        assert restored["knots"] == saved["knots"]
        assert restored["color"] == saved["color"]
        for a, b in zip(restored["cv_positions"], saved["cv_positions"]):
            assert a == pytest.approx(b)
    assert cmds.getAttr(control + ".matrix") == before
    assert cmds.ls(other, uuid=True) == other_uuid
    assert cmds.objExists("test_accentShape")


def test_component_snapshot_preserves_connected_shapes_when_topology_matches(
    empty_scene: Any,
    tmp_path: Any,
) -> None:
    control = cmds.circle(name="test_ctl", constructionHistory=False)[0]
    shape = cmds.listRelatives(control, shapes=True, fullPath=True)[0]
    info = cmds.createNode("curveInfo", name="test_curve_info")
    cmds.connectAttr(shape + ".worldSpace[0]", info + ".inputCurve")
    path = str(tmp_path / "controls.json")
    api.save_controls_snapshot(path, [control])
    original_uuid = cmds.ls(shape, uuid=True)
    cmds.move(1, 0, 0, shape + ".cv[*]", relative=True, objectSpace=True)
    api.load_controls_snapshot(path, [control])
    assert cmds.ls(shape, uuid=True) == original_uuid
    assert cmds.isConnected(shape + ".worldSpace[0]", info + ".inputCurve")
