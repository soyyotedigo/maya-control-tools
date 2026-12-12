"""Control Settings quick actions: colour by side, line width, copy shape,
match size. No Maya required -- ``cmds`` is mocked."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import control_me.compat

control_me.compat.ensure_maya_mock()

from control_me.maya.operations import color_ops, shape_ops  # noqa: E402
from control_me.maya.operations.mirror import side_of  # noqa: E402


class TestSideOf:
    def test_prefix_suffix_and_infix(self):
        assert side_of("L_arm_ctl") == "l"
        assert side_of("R_arm_ctl") == "r"
        assert side_of("arm_L_ctl") == "l"
        assert side_of("arm_ctl_R") == "r"
        assert side_of("LeftHand") == "l"

    def test_no_token_is_centre(self):
        assert side_of("spine_ctl") == "c"

    def test_namespace_and_dag_path_are_ignored(self):
        assert side_of("|rig|guides:R_leg_ctl") == "r"

    def test_user_tokens_win(self):
        assert side_of("arm_lf_ctl", ("_lf_", "_rt_")) == "l"
        assert side_of("arm_rt_ctl", ("_lf_", "_rt_")) == "r"


def _color_cmds(selection, shapes_by_node):
    m = MagicMock()
    m.ls.return_value = selection
    m.listRelatives.side_effect = (
        lambda node, **kw: shapes_by_node.get(node, [])
        if kw.get("shapes") else []
    )
    return m


class TestColorBySide:
    def test_each_control_gets_its_side_colour(self):
        cmds = _color_cmds(
            ["L_a", "R_a", "mid"],
            {"L_a": ["L_aShape"], "R_a": ["R_aShape"], "mid": ["midShape"]},
        )
        with patch.object(color_ops, "cmds", cmds), \
             patch("control_me.maya.operations.mirror.cmds", cmds), \
             patch("control_me.maya.color.cmds", cmds), \
             patch.object(color_ops, "selected_transforms",
                          return_value=["L_a", "R_a", "mid"]):
            assert color_ops.set_selected_controls_color_by_side() == 3
        calls = {c.args[0]: c.args[1]
                 for c in cmds.setAttr.call_args_list
                 if c.args[0].endswith("overrideColorR")}
        assert calls["L_aShape.overrideColorR"] == color_ops.SIDE_COLORS["l"][0]
        assert calls["R_aShape.overrideColorR"] == color_ops.SIDE_COLORS["r"][0]
        assert calls["midShape.overrideColorR"] == color_ops.SIDE_COLORS["c"][0]

    def test_custom_colors_override_the_defaults(self):
        cmds = _color_cmds(["L_a", "mid"],
                           {"L_a": ["L_aShape"], "mid": ["midShape"]})
        with patch.object(color_ops, "cmds", cmds), \
             patch("control_me.maya.color.cmds", cmds), \
             patch.object(color_ops, "selected_transforms",
                          return_value=["L_a", "mid"]):
            color_ops.set_selected_controls_color_by_side(
                colors={"l": (0.0, 1.0, 0.0)}
            )
        reds = {c.args[0]: c.args[1] for c in cmds.setAttr.call_args_list
                if c.args[0].endswith("overrideColorR")}
        assert reds["L_aShape.overrideColorR"] == 0.0           # custom left
        assert reds["midShape.overrideColorR"] == color_ops.SIDE_COLORS["c"][0]

    def test_center_token_leaves_unmatched_controls_alone(self):
        cmds = _color_cmds(["mid_C_ctl", "spine", "L_a"],
                           {"mid_C_ctl": ["midShape"], "spine": ["spineShape"],
                            "L_a": ["L_aShape"]})
        with patch.object(color_ops, "cmds", cmds), \
             patch("control_me.maya.color.cmds", cmds), \
             patch.object(color_ops, "selected_transforms",
                          return_value=["mid_C_ctl", "spine", "L_a"]):
            assert color_ops.set_selected_controls_color_by_side(
                center_token="_C_") == 3
        touched = {c.args[0].split(".")[0] for c in cmds.setAttr.call_args_list}
        assert touched == {"midShape", "L_aShape"}  # "spine" has no token

    def test_nothing_selected_returns_zero(self):
        with patch.object(color_ops, "selected_transforms", return_value=[]):
            assert color_ops.set_selected_controls_color_by_side() == 0


class TestLineWidth:
    def test_sets_line_width_on_every_shape(self):
        cmds = MagicMock()
        cmds.listRelatives.return_value = ["aShape", "aShape1"]
        with patch.object(color_ops, "cmds", cmds), \
             patch.object(color_ops, "selected_transforms", return_value=["a"]):
            assert color_ops.set_selected_line_width(3) == 1
        cmds.setAttr.assert_any_call("aShape.lineWidth", 3.0)
        cmds.setAttr.assert_any_call("aShape1.lineWidth", 3.0)

    def test_zero_restores_default(self):
        cmds = MagicMock()
        cmds.listRelatives.return_value = ["aShape"]
        with patch.object(color_ops, "cmds", cmds), \
             patch.object(color_ops, "selected_transforms", return_value=["a"]):
            color_ops.set_selected_line_width(0)
        cmds.setAttr.assert_any_call("aShape.lineWidth", -1.0)

    def test_nothing_selected_returns_zero(self):
        with patch.object(color_ops, "selected_transforms", return_value=[]):
            assert color_ops.set_selected_line_width(2) == 0


class TestCopyShape:
    def test_needs_two_controls(self):
        with patch.object(shape_ops, "selected_transforms", return_value=["a"]):
            assert shape_ops.copy_shape_to_selected() == (0, 0)

    def test_last_selected_is_the_source(self):
        copied = []
        with patch.object(shape_ops, "selected_transforms",
                          return_value=["t1", "t2", "src"]), \
             patch.object(shape_ops, "undo_chunk"), \
             patch.object(shape_ops, "_copy_shape_onto",
                          side_effect=lambda s, d: copied.append((s, d)) or True):
            assert shape_ops.copy_shape_to_selected() == (2, 0)
        assert copied == [("src", "t1"), ("src", "t2")]

    def test_reports_targets_it_could_not_copy_onto(self):
        with patch.object(shape_ops, "selected_transforms",
                          return_value=["ok", "deformed", "src"]), \
             patch.object(shape_ops, "undo_chunk"), \
             patch.object(shape_ops, "_copy_shape_onto",
                          side_effect=lambda s, d: d == "ok"):
            assert shape_ops.copy_shape_to_selected() == (1, 1)

    def test_a_deformed_target_with_another_topology_is_refused(self):
        """It used to report success whatever the rebuild did; the rebuild
        now refuses a deformed target rather than cut its deformer."""
        with patch.object(shape_ops, "cmds", MagicMock()), \
             patch.object(shape_ops, "list_curve_shapes",
                          side_effect=lambda mc, n, **kw: [f"{n}Shape"]), \
             patch.object(shape_ops, "shapes_match", return_value=False), \
             patch.object(shape_ops, "_rebuild_mirror", return_value=False) as rebuild:
            assert shape_ops._copy_shape_onto("src", "dst") is False
        rebuild.assert_called_once()

    def test_same_topology_moves_cvs_in_object_space(self):
        cmds = MagicMock()
        cmds.ls.side_effect = lambda pat, **kw: (
            [f"{pat[:-6]}.cv[0]", f"{pat[:-6]}.cv[1]"]
        )
        cmds.xform.side_effect = lambda cv, **kw: (
            [1.0, 2.0, 3.0] if kw.get("query") else None
        )
        with patch.object(shape_ops, "cmds", cmds), \
             patch.object(shape_ops, "list_curve_shapes",
                          side_effect=lambda mc, n, **kw: [f"{n}Shape"]), \
             patch.object(shape_ops, "shapes_match", return_value=True):
            assert shape_ops._copy_shape_onto("src", "dst") is True
        cmds.xform.assert_any_call(
            "dstShape.cv[0]", objectSpace=True, translation=[1.0, 2.0, 3.0]
        )

    def test_source_without_curves_is_refused(self):
        with patch.object(shape_ops, "list_curve_shapes", return_value=[]):
            assert shape_ops._copy_shape_onto("src", "dst") is False


class TestMatchSize:
    def test_scales_targets_to_the_last_selected(self):
        sizes = {"a": 2.0, "b": 8.0, "ref": 4.0}
        scaled = []
        with patch.object(shape_ops, "selected_transforms",
                          return_value=["a", "b", "ref"]), \
             patch.object(shape_ops, "undo_chunk"), \
             patch.object(shape_ops, "_extent", side_effect=sizes.get), \
             patch.object(shape_ops, "scale_control_cvs",
                          side_effect=lambda n, f, **kw: scaled.append((n, f, kw))):
            assert shape_ops.match_size_to_active() == 2
        assert scaled == [("a", 2.0, {"from_center": True}),
                          ("b", 0.5, {"from_center": True})]

    def test_needs_two_controls(self):
        with patch.object(shape_ops, "selected_transforms", return_value=["a"]):
            assert shape_ops.match_size_to_active() == 0
