"""Tests for Control operations — no Maya required.

Uses ``patch("control_me.maya.control.cmds")`` to mock the module-level
``cmds`` reference inside control.py, so the tests run without a live
Maya session.
"""
from __future__ import annotations

import json
from unittest.mock import MagicMock, call, patch

import pytest

# Ensure the Maya mock is injected before we import anything that
# references maya.cmds (e.g. control_me.maya.control at module level).
import control_me.compat  # noqa: F401 — side-effect: calls ensure_maya_mock() path

control_me.compat.ensure_maya_mock()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _cmds(
    *,
    listRelatives: list | None = None,
    ls: list | None = None,
    xform: list | None = None,
    getAttr: int = 1,
    exactWorldBoundingBox: list | None = None,
    curve: str = "mock_CTRL",
    circle: tuple = ("mock_circle_CTRL", "makeNurbCircle1"),
) -> MagicMock:
    """Build a MagicMock for maya.cmds with sensible per-test defaults."""
    m = MagicMock()
    m.listRelatives.return_value = listRelatives if listRelatives is not None else []
    m.ls.return_value = ls if ls is not None else []
    m.xform.return_value = xform if xform is not None else [0.0, 0.0, 0.0]
    m.getAttr.return_value = getAttr
    m.exactWorldBoundingBox.return_value = (
        exactWorldBoundingBox if exactWorldBoundingBox is not None else [0, 0, 0, 1, 1, 1]
    )
    m.curve.return_value = curve
    m.circle.return_value = circle
    return m


# ---------------------------------------------------------------------------
# Control.create_from_db
# ---------------------------------------------------------------------------

class TestCreateFromDb:
    def test_flat_cv_data_calls_curve(self):
        """create_from_db should call cmds.curve with the stored cv list."""
        from control_me.maya.control import Control

        shape = {
            "label": "triangle",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0], [0.5, 1, 0]]),
            "degree": 1,
            "knots": None,
        }
        mock = _cmds(curve="triangle_CTRL")

        with patch("control_me.maya.control.cmds", mock):
            node = Control.create_from_db(shape)

        assert node == "triangle_CTRL"
        mock.curve.assert_called_once()
        kwargs = mock.curve.call_args.kwargs
        assert kwargs["degree"] == 1
        assert kwargs["point"] == [[0, 0, 0], [1, 0, 0], [0.5, 1, 0]]

    def test_none_cv_data_uses_circle(self):
        """create_from_db should use cmds.circle when cv_data is None."""
        from control_me.maya.control import Control

        shape = {
            "label": "my_circle",
            "cv_data": None,
            "degree": 3,
            "knots": None,
        }
        mock = _cmds(circle=("my_circle_CTRL", "makeNurbCircle1"))

        with patch("control_me.maya.control.cmds", mock):
            node = Control.create_from_db(shape)

        assert node == "my_circle_CTRL"
        mock.circle.assert_called_once()
        mock.curve.assert_not_called()

    def test_v1_dict_format(self):
        """create_from_db should unwrap the v1 dict format before calling cmds.curve."""
        from control_me.maya.control import Control

        cv_data = {"v": 1, "cv": [[0, 0, 0], [1, 0, 0]], "form": 0}
        shape = {
            "label": "v1_shape",
            "cv_data": json.dumps(cv_data),
            "degree": 1,
            "knots": None,
        }
        mock = _cmds(curve="v1_shape_CTRL")

        with patch("control_me.maya.control.cmds", mock):
            node = Control.create_from_db(shape)

        assert node == "v1_shape_CTRL"
        kwargs = mock.curve.call_args.kwargs
        assert kwargs["point"] == [[0, 0, 0], [1, 0, 0]]

    def test_knots_passed_only_when_length_correct(self):
        """Knots are forwarded only when len(knots) == len(cvs) + degree - 1."""
        from control_me.maya.control import Control

        cvs = [[0, 0, 0], [1, 0, 0], [2, 0, 0]]  # 3 CVs, degree 1 → need 3 knots
        correct_knots = [0, 1, 2]
        shape = {
            "label": "knotted",
            "cv_data": json.dumps(cvs),
            "degree": 1,
            "knots": json.dumps(correct_knots),
        }
        mock = _cmds(curve="knotted_CTRL")

        with patch("control_me.maya.control.cmds", mock):
            Control.create_from_db(shape)

        kwargs = mock.curve.call_args.kwargs
        assert kwargs.get("knot") == correct_knots

    def test_wrong_knot_length_omitted(self):
        """Knots with wrong length must NOT be forwarded to cmds.curve."""
        from control_me.maya.control import Control

        cvs = [[0, 0, 0], [1, 0, 0], [2, 0, 0]]
        bad_knots = [0, 1]   # wrong: need 3
        shape = {
            "label": "bad_knots",
            "cv_data": json.dumps(cvs),
            "degree": 1,
            "knots": json.dumps(bad_knots),
        }
        mock = _cmds(curve="bad_knots_CTRL")

        with patch("control_me.maya.control.cmds", mock):
            Control.create_from_db(shape)

        kwargs = mock.curve.call_args.kwargs
        assert "knot" not in kwargs


# ---------------------------------------------------------------------------
# _create_curve_with_fallback / create_from_db's use of it
#
# Reported live: replacing a combined shape whose own periodic (form=2)
# curve had no explicit knots stored raised "RuntimeError: Maya command
# error" straight out of cmds.curve, killing the whole Replace Control
# operation -- even though the exact same points create fine as a flat,
# non-combined shape. These pin the fallback that fixes it: cmds.curve
# failing once is now recoverable, not fatal.
# ---------------------------------------------------------------------------

class TestCreateCurveWithFallback:
    def test_succeeds_on_first_try_unchanged(self):
        from control_me.maya.control import _create_curve_with_fallback

        mock = _cmds(curve="ok_curve")
        with patch("control_me.maya.control.cmds", mock):
            name, form = _create_curve_with_fallback(
                {"degree": 1, "point": [[0, 0, 0], [1, 0, 0]]}, 0
            )

        assert (name, form) == ("ok_curve", 0)
        mock.curve.assert_called_once()

    def test_drops_periodic_then_knot_in_order(self):
        """periodic is tried before knot is even touched -- a periodic
        curve's implicit knot derivation is the likelier failure point,
        and dropping it lets the caller fall back to closeCurve instead
        of guessing which of the two kwargs was actually the problem."""
        from control_me.maya.control import _create_curve_with_fallback

        mock = _cmds()
        mock.curve.side_effect = [RuntimeError("bad"), RuntimeError("still bad"), "final_curve"]
        kwargs = {
            "degree": 3, "point": [[0, 0, 0]] * 6,
            "periodic": True, "knot": [1, 2, 3, 4, 5, 6, 7, 8],
        }

        with patch("control_me.maya.control.cmds", mock):
            name, form = _create_curve_with_fallback(kwargs, 2)

        assert (name, form) == ("final_curve", 1)
        calls = mock.curve.call_args_list
        assert calls[0].kwargs.get("periodic") is True
        assert "periodic" not in calls[1].kwargs and calls[1].kwargs.get("knot")
        assert "knot" not in calls[2].kwargs and "periodic" not in calls[2].kwargs

    def test_bad_knots_alone_fall_back_without_touching_periodic(self):
        from control_me.maya.control import _create_curve_with_fallback

        mock = _cmds()
        mock.curve.side_effect = [RuntimeError("bad"), "final_curve"]
        kwargs = {"degree": 1, "point": [[0, 0, 0], [1, 0, 0], [2, 0, 0]], "knot": [5, 5, 5]}

        with patch("control_me.maya.control.cmds", mock):
            name, form = _create_curve_with_fallback(kwargs, 0)

        assert (name, form) == ("final_curve", 0)
        assert "knot" not in mock.curve.call_args_list[1].kwargs

    def test_no_periodic_or_knot_to_drop_reraises_immediately(self):
        from control_me.maya.control import _create_curve_with_fallback

        mock = _cmds()
        mock.curve.side_effect = RuntimeError("Maya command error")

        with patch("control_me.maya.control.cmds", mock), pytest.raises(RuntimeError):
            _create_curve_with_fallback({"degree": 1, "point": [[0, 0, 0], [1, 0, 0]]}, 0)

        mock.curve.assert_called_once()

    def test_every_fallback_exhausted_still_raises_the_last_error(self):
        from control_me.maya.control import _create_curve_with_fallback

        mock = _cmds()
        mock.curve.side_effect = RuntimeError("Maya command error")
        kwargs = {"degree": 3, "point": [[0, 0, 0]] * 6, "periodic": True, "knot": [1] * 8}

        with patch("control_me.maya.control.cmds", mock), pytest.raises(RuntimeError):
            _create_curve_with_fallback(kwargs, 2)

        assert mock.curve.call_count == 3  # original, no-periodic, no-periodic-no-knot


class TestCreateFromDbFallback:
    def test_periodic_v2_curve_falls_back_to_closed_when_cmds_curve_rejects_it(self):
        from control_me.maya.control import Control

        cv_data = {
            "v": 2,
            "shapes": [
                {"cv": [[0, 0, 0], [1, 0, 0], [0.5, 1, 0]], "degree": 3, "form": 2},
            ],
        }
        shape = {"label": "combo", "cv_data": json.dumps(cv_data), "degree": 3, "knots": None}
        mock = _cmds()
        mock.curve.side_effect = [RuntimeError("Maya command error"), "combo_curve1"]

        with patch("control_me.maya.control.cmds", mock):
            Control.create_from_db(shape)

        assert mock.curve.call_count == 2
        assert mock.curve.call_args_list[0].kwargs.get("periodic") is True
        assert "periodic" not in mock.curve.call_args_list[1].kwargs
        mock.closeCurve.assert_called_once()
        assert mock.closeCurve.call_args.args[0] == "combo_curve1"

    def test_flat_periodic_curve_falls_back_the_same_way(self):
        from control_me.maya.control import Control

        cv_data = {"v": 1, "cv": [[0, 0, 0], [1, 0, 0], [0.5, 1, 0]], "form": 2}
        shape = {"label": "single", "cv_data": json.dumps(cv_data), "degree": 3, "knots": None}
        mock = _cmds()
        mock.curve.side_effect = [RuntimeError("Maya command error"), "single_CTRL"]

        with patch("control_me.maya.control.cmds", mock):
            node = Control.create_from_db(shape)

        assert node == "single_CTRL"
        assert mock.curve.call_count == 2
        mock.closeCurve.assert_called_once()

    def test_live_captured_shapes_list_also_falls_back(self):
        """The ``shapes`` key path -- used for a live Maya-edge-selection
        capture rather than a DB row -- has its own cmds.curve call and
        needed the same fallback."""
        from control_me.maya.control import Control

        shape = {
            "label": "captured",
            "shapes": [
                {"cv_positions": [[0, 0, 0], [1, 0, 0], [0.5, 1, 0]], "degree": 3, "form": 2, "knots": None},
            ],
        }
        mock = _cmds()
        mock.curve.side_effect = [RuntimeError("Maya command error"), "captured_curve1"]

        with patch("control_me.maya.control.cmds", mock):
            Control.create_from_db(shape)

        assert mock.curve.call_count == 2
        mock.closeCurve.assert_called_once()

    def test_bad_knot_values_fall_back_to_default_knots(self):
        """Same knot LENGTH as the length guard requires, but Maya still
        rejects the actual values -- the length check alone can't catch
        that; only actually trying (and falling back) can."""
        from control_me.maya.control import Control

        cvs = [[0, 0, 0], [1, 0, 0], [2, 0, 0]]
        shape = {
            "label": "garbage_knots",
            "cv_data": json.dumps(cvs),
            "degree": 1,
            "knots": json.dumps([5, 5, 5]),  # correct length, invalid values
        }
        mock = _cmds()
        mock.curve.side_effect = [RuntimeError("Maya command error"), "garbage_knots_CTRL"]

        with patch("control_me.maya.control.cmds", mock):
            node = Control.create_from_db(shape)

        assert node == "garbage_knots_CTRL"
        assert mock.curve.call_args_list[0].kwargs.get("knot") == [5, 5, 5]
        assert "knot" not in mock.curve.call_args_list[1].kwargs

    def test_every_fallback_failing_still_raises(self):
        from control_me.maya.control import Control

        cv_data = {"v": 1, "cv": [[0, 0, 0], [1, 0, 0], [0.5, 1, 0]], "form": 2}
        shape = {"label": "hopeless", "cv_data": json.dumps(cv_data), "degree": 3, "knots": None}
        mock = _cmds()
        mock.curve.side_effect = RuntimeError("Maya command error")

        with patch("control_me.maya.control.cmds", mock), pytest.raises(RuntimeError):
            Control.create_from_db(shape)


# ---------------------------------------------------------------------------
# Control.set_color / reset_color
# ---------------------------------------------------------------------------

class TestColor:
    def test_set_color_enables_override_on_all_shapes(self):
        """set_color must set overrideEnabled + RGB attributes on every shape."""
        from control_me.maya.control import Control

        mock = _cmds(listRelatives=["shapeA", "shapeB"])
        ctrl = Control(name="arm_ctrl")

        with patch("control_me.maya.control.cmds", mock), \
             patch("control_me.maya.color.cmds", mock):
            ctrl.set_color((1.0, 0.5, 0.0))

        expected = [
            call("shapeA.overrideEnabled", True),
            call("shapeA.overrideRGBColors", True),
            call("shapeA.overrideColorR", 1.0),
            call("shapeA.overrideColorG", 0.5),
            call("shapeA.overrideColorB", 0.0),
            call("shapeB.overrideEnabled", True),
            call("shapeB.overrideRGBColors", True),
            call("shapeB.overrideColorR", 1.0),
            call("shapeB.overrideColorG", 0.5),
            call("shapeB.overrideColorB", 0.0),
        ]
        mock.setAttr.assert_has_calls(expected, any_order=False)

    def test_set_color_no_shapes_is_noop(self):
        """set_color with no shapes should not call setAttr at all."""
        from control_me.maya.control import Control

        mock = _cmds(listRelatives=[])
        ctrl = Control(name="empty_ctrl")

        with patch("control_me.maya.control.cmds", mock):
            ctrl.set_color((1.0, 0.0, 0.0))

        mock.setAttr.assert_not_called()


class TestRgbOverrideOrNone:
    """get_all_shapes_data's own per-curve color capture -- the bug was
    that it never called this at all, so a colored scene control saved
    to the library came back out with no color, single-curve or not."""

    def test_reads_an_rgb_override_as_a_plain_tuple(self):
        from control_me.maya.control import _rgb_override_or_none

        mock = MagicMock()
        mock.getAttr.side_effect = lambda attr: {
            "shapeA.overrideEnabled": True,
            "shapeA.overrideRGBColors": True,
            "shapeA.overrideColor": 0,
            "shapeA.overrideColorR": 1.0,
            "shapeA.overrideColorG": 0.5,
            "shapeA.overrideColorB": 0.0,
        }[attr]

        with patch("control_me.maya.color.cmds", mock):
            assert _rgb_override_or_none("shapeA") == (1.0, 0.5, 0.0)

    def test_returns_none_when_override_is_disabled(self):
        from control_me.maya.control import _rgb_override_or_none

        mock = MagicMock()
        mock.getAttr.side_effect = lambda attr: {
            "shapeA.overrideEnabled": False,
        }[attr]

        with patch("control_me.maya.color.cmds", mock):
            assert _rgb_override_or_none("shapeA") is None

    def test_returns_none_for_an_index_based_override(self):
        """An index-based (Maya's 0-31 palette) override has no RGB
        triple the library's plain-tuple "color" can represent."""
        from control_me.maya.control import _rgb_override_or_none

        mock = MagicMock()
        mock.getAttr.side_effect = lambda attr: {
            "shapeA.overrideEnabled": True,
            "shapeA.overrideRGBColors": False,
            "shapeA.overrideColor": 17,
            "shapeA.overrideColorR": 0.0,
            "shapeA.overrideColorG": 0.0,
            "shapeA.overrideColorB": 0.0,
        }[attr]

        with patch("control_me.maya.color.cmds", mock):
            assert _rgb_override_or_none("shapeA") is None

# ---------------------------------------------------------------------------
# Control.get_bounding_box / get_dimensions / get_scale_factor
# ---------------------------------------------------------------------------

class TestGeometry:
    def test_get_bounding_box(self):
        from control_me.maya.control import Control

        mock = _cmds(exactWorldBoundingBox=[-1, -1, -1, 1, 1, 1])
        ctrl = Control(name="box_ctrl")

        with patch("control_me.maya.control.cmds", mock):
            bb = ctrl.get_bounding_box()

        assert bb == [-1, -1, -1, 1, 1, 1]

    def test_get_dimensions(self):
        from control_me.maya.control import Control

        mock = _cmds(exactWorldBoundingBox=[0, 0, 0, 2, 4, 6])
        ctrl = Control(name="box_ctrl")

        with patch("control_me.maya.control.cmds", mock):
            dims = ctrl.get_dimensions()

        assert dims == (2, 4, 6)

    def test_get_scale_factor_zero_when_zero_dim(self):
        """Scale factor is 0 when the bounding box is degenerate."""
        from control_me.maya.control import Control

        mock = _cmds(exactWorldBoundingBox=[0, 0, 0, 0, 0, 0])
        ctrl = Control(name="flat_ctrl")

        with patch("control_me.maya.control.cmds", mock):
            factor = ctrl.get_scale_factor()

        assert factor == 0.0

    def test_get_scale_factor_normalizes(self):
        from control_me.maya.control import Control

        mock = _cmds(exactWorldBoundingBox=[0, 0, 0, 4, 2, 1])
        ctrl = Control(name="rect_ctrl")

        with patch("control_me.maya.control.cmds", mock):
            factor = ctrl.get_scale_factor()

        assert abs(factor - 0.25) < 1e-9   # 1 / 4


# ---------------------------------------------------------------------------
# Control.to_dict
# ---------------------------------------------------------------------------

class TestToDict:
    def test_keys_present(self):
        """to_dict must return all required keys."""
        from control_me.maya.control import Control

        mock = _cmds(
            listRelatives=["curveShape1"],
            ls=["curveShape1.cv[0]", "curveShape1.cv[1]"],
            xform=[1.0, 2.0, 3.0],
            getAttr=1,
            exactWorldBoundingBox=[-1, -1, -1, 1, 1, 1],
        )
        ctrl = Control(name="arm_ctrl")

        with patch("control_me.maya.control.cmds", mock):
            d = ctrl.to_dict()

        assert set(d) == {"name", "cv_positions", "cv_count", "degree", "knots",
                          "position", "bounding_box"}
        assert d["name"] == "arm_ctrl"
        assert d["cv_count"] == 2




# ---------------------------------------------------------------------------
# Control.get_cv_positions / get_all_shapes_data — OpenMaya 2.0 path
# ---------------------------------------------------------------------------

class _FakePoint:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z


class _FakeMFnNurbsCurve:
    """Stand-in for ``om.MFnNurbsCurve`` with real (non-mock) attribute types."""

    def __init__(self, dag_path):
        self.numCVs = 2
        self.degree = 3

    def cvPositions(self, space):
        return [_FakePoint(1.0, 2.0, 3.0), _FakePoint(4.0, 5.0, 6.0)]

    def knots(self):
        return [0.0, 0.0, 0.0, 1.0]


class _FakeSelectionList:
    def add(self, name):
        pass

    def getDagPath(self, index):
        return object()


def _fake_om():
    """A minimal fake of ``maya.api.OpenMaya`` that behaves like real OM2
    (unlike the MagicMock installed by ``ensure_maya_mock``), so the fast
    path in ``om2_utils`` can be exercised without a live Maya session."""
    fake = MagicMock()
    fake.MSelectionList = _FakeSelectionList
    fake.MFnNurbsCurve = _FakeMFnNurbsCurve
    fake.MSpace.kWorld = "world"
    fake.MSpace.kObject = "object"
    return fake


class TestGetCvPositionsOm2Path:
    def test_uses_om2_bulk_read_when_available(self):
        from control_me.maya.control import Control

        ctrl = Control(name="arm_ctrl")
        mock = _cmds(listRelatives=["curveShape1"])

        with patch("control_me.maya.control.cmds", mock), \
             patch("control_me.maya.om2_utils.om", _fake_om()):
            positions = ctrl.get_cv_positions()

        assert positions == [(1.0, 2.0, 3.0), (4.0, 5.0, 6.0)]
        mock.xform.assert_not_called()

    def test_falls_back_to_cmds_when_om2_is_mocked(self):
        """With the default ensure_maya_mock() stub (no real int attrs),
        get_cv_positions must fall back to per-CV cmds.xform reads."""
        from control_me.maya.control import Control

        ctrl = Control(name="arm_ctrl")
        mock = _cmds(
            listRelatives=["curveShape1"],
            ls=["curveShape1.cv[0]"],
            xform=[7.0, 8.0, 9.0],
        )

        with patch("control_me.maya.control.cmds", mock):
            positions = ctrl.get_cv_positions()

        assert positions == [(7.0, 8.0, 9.0)]


class TestGetAllShapesDataOm2Path:
    def test_uses_om2_bulk_read_when_available(self):
        from control_me.maya.control import Control

        ctrl = Control(name="arm_ctrl")
        mock = _cmds(listRelatives=["curveShape1"], getAttr=0)

        with patch("control_me.maya.control.cmds", mock), \
             patch("control_me.maya.om2_utils.om", _fake_om()):
            data = ctrl.get_all_shapes_data(space="object")

        assert len(data) == 1
        assert data[0]["cv_positions"] == [(1.0, 2.0, 3.0), (4.0, 5.0, 6.0)]
        assert data[0]["degree"] == 3
        assert data[0]["knots"] == [0.0, 0.0, 0.0, 1.0]

    def test_the_degree_comes_back_a_plain_int_in_aztek(self):
        """Aztek's OpenMaya hands back a callable int-like for ``degree``;
        passed on, its ``cmds.curve`` took it for a callback and refused it,
        so no control could be built from a curve read in Aztek."""
        from control_me.maya.control import Control

        class CallableInt(int):  # what Aztek's _CInt looks like from Python
            def __call__(self):
                return int(self)

        class AztekCurveFn(_FakeMFnNurbsCurve):
            def __init__(self, dag_path):
                super().__init__(dag_path)
                self.numCVs = CallableInt(2)
                self.degree = CallableInt(3)

        fake = _fake_om()
        fake.MFnNurbsCurve = AztekCurveFn
        mock = _cmds(listRelatives=["curveShape1"], getAttr=0)

        with patch("control_me.maya.control.cmds", mock), \
             patch("control_me.maya.om2_utils.om", fake):
            data = Control(name="arm_ctrl").get_all_shapes_data(space="object")

        assert type(data[0]["degree"]) is int

    def test_falls_back_to_cmds_when_om2_is_mocked(self):
        from control_me.maya.control import Control

        ctrl = Control(name="arm_ctrl")
        mock = _cmds(
            listRelatives=["curveShape1"],
            ls=["curveShape1.cv[0]"],
            xform=[7.0, 8.0, 9.0],
            getAttr=0,
        )

        with patch("control_me.maya.control.cmds", mock):
            data = ctrl.get_all_shapes_data(space="world")

        assert data[0]["cv_positions"] == [(7.0, 8.0, 9.0)]
