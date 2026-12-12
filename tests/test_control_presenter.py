"""Tests for ControlPresenter — exercise orchestration without a widget."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

# Inject the Maya mock before importing anything that references maya.cmds.
import control_me.compat

control_me.compat.ensure_maya_mock()

from control_me.presenter.control_presenter import ControlPresenter, slider_scale_factor


class _FakeService:
    """Minimal stand-in for ShapeService — captures call args, no DB."""

    from contextlib import nullcontext as _nullcontext

    def undo_group(self, label):  # the real one records a library Undo step
        return self._nullcontext()

    def undo_label(self):
        return None

    def redo_label(self):
        return None

    def undo(self):
        return None

    def redo(self):
        return None

    def __init__(self) -> None:
        self.imported_from: list[str] = []
        self.merged_from: list[str] = []
        self.merge_adds: list[str] = ["square"]
        self.shapes: dict[str, dict] = {}
        self.color_calls: list[tuple[str, tuple | None]] = []
        self.saved: list[dict] = []
        self.deleted: list[str] = []
        self.curve_lists: dict[str, list[dict]] = {}
        self.curve_calls: list[tuple] = []

    def import_database(self, src: str) -> None:
        self.imported_from.append(src)

    def merge_database(self, src: str):
        from control_me.model.shape_service import MergeDatabaseResult
        self.merged_from.append(src)
        return MergeDatabaseResult(added=self.merge_adds, skipped=["arrow"])

    def duplicate_shape(self, name: str) -> str | None:
        if name not in self.shapes:
            return None
        new_name = f"{name}_copy"
        self.shapes[new_name] = {**self.shapes[name], "name": new_name}
        return new_name

    def get_shape(self, name: str) -> dict | None:
        return self.shapes.get(name)

    def rename_shape(self, old: str, new_label: str) -> str:
        new_key = new_label.lower().replace(" ", "_")
        shape = self.shapes.pop(old)
        shape["label"] = new_label
        self.shapes[new_key] = shape
        return new_key

    def delete_shape(self, name: str) -> None:
        self.deleted.append(name)
        self.shapes.pop(name, None)

    def update_color(self, name: str, rgb: tuple | None) -> None:
        self.color_calls.append((name, rgb))

    def list_shapes(self, search: str = "") -> list[dict]:
        return list(self.shapes.values())

    def save_shape(
        self, name: str, label: str, shapes_data: list[dict], color=None
    ) -> None:
        self.saved.append(
            {"name": name, "label": label, "shapes_data": shapes_data, "color": color}
        )
        self.shapes[name] = {"name": name, "label": label, "color": color}

    def get_shape_curves(self, name: str) -> list[dict]:
        return self.curve_lists.get(name, [])

    def rename_curve(self, name: str, index: int, new_name: str) -> None:
        self.curve_calls.append(("rename", name, index, new_name))

    def set_curve_color(self, name: str, index: int, rgb: tuple) -> None:
        self.curve_calls.append(("set_color", name, index, rgb))

    def reset_curve_color(self, name: str, index: int) -> None:
        self.curve_calls.append(("reset_color", name, index, None))

    def update_preview_rotation(self, name: str, pitch: float, yaw: float) -> None:
        self.curve_calls.append(("preview_rotation", name, pitch, yaw))


# ---------------------------------------------------------------------------
# Selection sync re-entrance guard
# ---------------------------------------------------------------------------

class TestSelectionSync:
    def test_first_acquisition_returns_true(self):
        presenter = ControlPresenter(svc=_FakeService())
        with presenter.selection_sync() as acquired:
            assert acquired is True

    def test_nested_acquisition_returns_false(self):
        presenter = ControlPresenter(svc=_FakeService())
        with presenter.selection_sync() as outer:
            assert outer is True
            with presenter.selection_sync() as inner:
                assert inner is False

    def test_lock_released_after_with_block(self):
        presenter = ControlPresenter(svc=_FakeService())
        with presenter.selection_sync():
            pass
        # Should be acquirable again
        with presenter.selection_sync() as acquired:
            assert acquired is True

    def test_lock_released_on_exception(self):
        presenter = ControlPresenter(svc=_FakeService())
        with pytest.raises(RuntimeError):
            with presenter.selection_sync() as acquired:
                assert acquired is True
                raise RuntimeError("boom")
        # Despite the exception the guard must release.
        with presenter.selection_sync() as acquired:
            assert acquired is True


# ---------------------------------------------------------------------------
# Scale drag lifecycle — snapshot capture & incremental factor
# ---------------------------------------------------------------------------

class TestScaleDragLifecycle:
    def test_drag_start_captures_snapshots_and_opens_session(self):
        presenter = ControlPresenter(svc=_FakeService())
        ensure_mock = MagicMock()
        session_mock = MagicMock()
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection",
            ensure_mock,
        ), patch(
            "control_me.maya.operations.ScaleDragSession.start",
            return_value=session_mock,
        ):
            presenter.scale_drag_start(slider_value=100)

        ensure_mock.assert_called_once_with(presenter._cv_snapshots)
        assert presenter._scale_drag_session is session_mock
        assert presenter._scale_drag_last == 100

    def test_drag_apply_uses_incremental_factor(self):
        presenter = ControlPresenter(svc=_FakeService())
        session_mock = MagicMock()
        presenter._scale_drag_session = session_mock
        presenter._scale_drag_last = 0  # detent, factor 1.0

        presenter.scale_drag_apply(100)

        # A full span is two doublings: factor(100)/factor(0) == 4.0/1.0
        session_mock.apply.assert_called_once_with(4.0)
        assert presenter._scale_drag_last == 100

    def test_drag_apply_skips_identity(self):
        presenter = ControlPresenter(svc=_FakeService())
        session_mock = MagicMock()
        presenter._scale_drag_session = session_mock
        presenter._scale_drag_last = 50

        presenter.scale_drag_apply(50)

        session_mock.apply.assert_not_called()

    def test_drag_apply_scales_from_the_shrink_end(self):
        """The far shrink end is a valid baseline, not a degenerate one.

        Under the old linear map, -100 meant a factor of exactly 0.0 and had
        to be guarded against. Exponentially it is 0.25, so dragging back out
        from the end scales normally instead of being silently skipped.
        """
        presenter = ControlPresenter(svc=_FakeService())
        session_mock = MagicMock()
        presenter._scale_drag_session = session_mock
        presenter._scale_drag_last = -100  # 0.25x

        presenter.scale_drag_apply(0)      # back to 1.0x

        session_mock.apply.assert_called_once_with(4.0)

    def test_drag_apply_without_session_is_noop(self):
        presenter = ControlPresenter(svc=_FakeService())
        assert presenter._scale_drag_session is None
        # Must not raise.
        presenter.scale_drag_apply(150)

    def test_drag_end_closes_session_and_resets_state(self):
        presenter = ControlPresenter(svc=_FakeService())
        session_mock = MagicMock()
        presenter._scale_drag_session = session_mock
        presenter._scale_drag_last = 175

        presenter.scale_drag_end()

        session_mock.end.assert_called_once()
        assert presenter._scale_drag_session is None
        assert presenter._scale_drag_last == 0

    def test_drag_end_without_session_is_noop(self):
        presenter = ControlPresenter(svc=_FakeService())
        presenter.scale_drag_end()  # must not raise
        assert presenter._scale_drag_session is None

    def test_drag_start_closes_a_session_left_open(self):
        """A second start must never orphan the first session.

        The session holds an open Maya undo chunk that only ``end()``
        closes; overwriting the attribute would leave that chunk open for
        the rest of the Maya session, breaking Ctrl+Z globally.
        """
        presenter = ControlPresenter(svc=_FakeService())
        stale_session = MagicMock()
        presenter._scale_drag_session = stale_session
        new_session = MagicMock()

        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection",
            MagicMock(),
        ), patch(
            "control_me.maya.operations.ScaleDragSession.start",
            return_value=new_session,
        ):
            presenter.scale_drag_start(slider_value=20)

        stale_session.end.assert_called_once()
        assert presenter._scale_drag_session is new_session
        assert presenter._scale_drag_last == 20


# ---------------------------------------------------------------------------
# Move
# ---------------------------------------------------------------------------

class TestSliderMoveDistance:
    def test_is_linear_unlike_the_scale_map(self):
        """Half the travel must be half the distance.

        The scale slider is exponential because scale is a ratio. Distance
        is not, and an exponential map here would make the middle of the
        bar — where the small nudges this is for happen — unusable.
        """
        from control_me.presenter.control_presenter import slider_move_distance

        assert slider_move_distance(0, 1.0) == 0.0
        assert slider_move_distance(50, 1.0) == pytest.approx(0.5)
        assert slider_move_distance(100, 1.0) == pytest.approx(1.0)
        assert slider_move_distance(-100, 1.0) == pytest.approx(-1.0)

    def test_scales_with_units_per_span(self):
        from control_me.presenter.control_presenter import slider_move_distance

        assert slider_move_distance(100, 10.0) == pytest.approx(10.0)
        assert slider_move_distance(25, 4.0) == pytest.approx(1.0)


class TestMoveDragLifecycle:
    def test_drag_start_captures_snapshots_and_opens_session(self):
        presenter = ControlPresenter(svc=_FakeService())
        ensure_mock = MagicMock()
        session_mock = MagicMock()
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection",
            ensure_mock,
        ), patch(
            "control_me.maya.operations.MoveDragSession.start",
            return_value=session_mock,
        ) as start_mock:
            presenter.move_drag_start(slider_value=30, axes="z")

        ensure_mock.assert_called_once_with(presenter._cv_snapshots)
        start_mock.assert_called_once_with(axes="z")
        assert presenter._move_drag_session is session_mock
        assert presenter._move_drag_last == 30

    def test_drag_apply_uses_the_incremental_distance(self):
        presenter = ControlPresenter(svc=_FakeService())
        presenter.move_units_per_span = 1.0
        session_mock = MagicMock()
        presenter._move_drag_session = session_mock
        presenter._move_drag_last = 0

        presenter.move_drag_apply(50)

        # Half the travel from the centre, at 1.0 units per span.
        session_mock.apply.assert_called_once_with(pytest.approx(0.5))
        assert presenter._move_drag_last == 50

    def test_drag_apply_is_relative_to_the_previous_tick(self):
        """Consecutive ticks must not re-apply the whole offset each time."""
        presenter = ControlPresenter(svc=_FakeService())
        presenter.move_units_per_span = 1.0
        session_mock = MagicMock()
        presenter._move_drag_session = session_mock
        presenter._move_drag_last = 50

        presenter.move_drag_apply(75)

        session_mock.apply.assert_called_once_with(pytest.approx(0.25))

    def test_drag_apply_skips_an_unchanged_slider(self):
        presenter = ControlPresenter(svc=_FakeService())
        session_mock = MagicMock()
        presenter._move_drag_session = session_mock
        presenter._move_drag_last = 40

        presenter.move_drag_apply(40)

        session_mock.apply.assert_not_called()

    def test_drag_apply_without_session_is_noop(self):
        presenter = ControlPresenter(svc=_FakeService())
        assert presenter._move_drag_session is None
        presenter.move_drag_apply(80)  # must not raise

    def test_drag_end_closes_session_and_resets_state(self):
        presenter = ControlPresenter(svc=_FakeService())
        session_mock = MagicMock()
        presenter._move_drag_session = session_mock
        presenter._move_drag_last = 60

        presenter.move_drag_end()

        session_mock.end.assert_called_once()
        assert presenter._move_drag_session is None
        assert presenter._move_drag_last == 0

    def test_drag_start_closes_a_session_left_open(self):
        """Same undo-chunk leak the scale drag guards against."""
        presenter = ControlPresenter(svc=_FakeService())
        stale_session = MagicMock()
        presenter._move_drag_session = stale_session

        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection",
            MagicMock(),
        ), patch(
            "control_me.maya.operations.MoveDragSession.start",
            return_value=MagicMock(),
        ):
            presenter.move_drag_start(slider_value=10)

        stale_session.end.assert_called_once()

    def test_move_and_scale_drags_are_independent(self):
        """Starting a move must not close an in-flight scale drag.

        Both sliders live in the same panel and each owns its own Maya undo
        chunk. If one reset the other's state, a scale gesture interrupted
        by touching the move slider would land in two Ctrl+Z steps.
        """
        presenter = ControlPresenter(svc=_FakeService())
        scale_session = MagicMock()
        presenter._scale_drag_session = scale_session

        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection",
            MagicMock(),
        ), patch(
            "control_me.maya.operations.MoveDragSession.start",
            return_value=MagicMock(),
        ):
            presenter.move_drag_start(slider_value=5)

        scale_session.end.assert_not_called()
        assert presenter._scale_drag_session is scale_session


class TestManualMoveAndReset:
    def test_manual_move_delegates_with_the_axis(self):
        presenter = ControlPresenter(svc=_FakeService())
        move_mock = MagicMock(return_value=3)
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", MagicMock()
        ), patch("control_me.maya.operations.move_selected_cvs", move_mock):
            moved = presenter.move_apply_manual(2.5, axes="y")

        assert moved == 3
        move_mock.assert_called_once_with(2.5, axes="y")

    def test_manual_move_of_zero_is_a_noop(self):
        presenter = ControlPresenter(svc=_FakeService())
        move_mock = MagicMock()
        with patch("control_me.maya.operations.move_selected_cvs", move_mock):
            assert presenter.move_apply_manual(0.0) == 0
        move_mock.assert_not_called()

    def test_reset_restores_only_the_named_axis(self):
        presenter = ControlPresenter(svc=_FakeService())
        reset_mock = MagicMock(return_value=1)
        with patch("control_me.maya.operations.reset_selected_cvs", reset_mock):
            assert presenter.move_reset(axes="z") == 1

        reset_mock.assert_called_once_with(presenter._cv_snapshots, axes="z")


# ---------------------------------------------------------------------------
# Rotate
# ---------------------------------------------------------------------------

class TestRotateSlider:
    def test_maps_linearly_to_half_a_turn_per_span(self):
        from control_me.presenter.control_presenter import slider_rotate_degrees

        assert slider_rotate_degrees(0) == 0.0
        assert slider_rotate_degrees(50) == pytest.approx(90.0)
        assert slider_rotate_degrees(-100) == pytest.approx(-180.0)

    def test_drag_start_captures_snapshots_and_opens_session(self):
        presenter = ControlPresenter(svc=_FakeService())
        ensure_mock = MagicMock()
        session_mock = MagicMock()
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection",
            ensure_mock,
        ), patch(
            "control_me.maya.operations.RotateDragSession.start",
            return_value=session_mock,
        ) as start_mock:
            presenter.rotate_drag_start(slider_value=20, axes="z", from_center=True)

        ensure_mock.assert_called_once_with(presenter._cv_snapshots)
        start_mock.assert_called_once_with(axes="z", from_center=True)
        assert presenter._rotate_drag_session is session_mock
        assert presenter._rotate_drag_last == 20

    def test_drag_apply_is_relative_to_the_previous_tick(self):
        presenter = ControlPresenter(svc=_FakeService())
        session_mock = MagicMock()
        presenter._rotate_drag_session = session_mock
        presenter._rotate_drag_last = 50

        presenter.rotate_drag_apply(75)
        presenter.rotate_drag_apply(75)  # unchanged: no second apply

        session_mock.apply.assert_called_once_with(pytest.approx(45.0))
        assert presenter._rotate_drag_last == 75

    def test_drag_apply_follows_the_degrees_per_span(self):
        """The Rotate multiplier lands here: 2x doubles a full drag's turn."""
        presenter = ControlPresenter(svc=_FakeService())
        presenter.rotate_degrees_per_span = 360.0
        session_mock = MagicMock()
        presenter._rotate_drag_session = session_mock
        presenter._rotate_drag_last = 50

        presenter.rotate_drag_apply(75)

        session_mock.apply.assert_called_once_with(pytest.approx(90.0))

    def test_default_degrees_per_span_is_half_a_turn(self):
        assert ControlPresenter(svc=_FakeService()).rotate_degrees_per_span == 180.0

    def test_drag_end_closes_session_and_resets_state(self):
        presenter = ControlPresenter(svc=_FakeService())
        session_mock = MagicMock()
        presenter._rotate_drag_session = session_mock
        presenter._rotate_drag_last = 60

        presenter.rotate_drag_end()

        session_mock.end.assert_called_once()
        assert presenter._rotate_drag_session is None
        assert presenter._rotate_drag_last == 0

    def test_rotate_drag_leaves_move_and_scale_drags_alone(self):
        presenter = ControlPresenter(svc=_FakeService())
        scale_session, move_session = MagicMock(), MagicMock()
        presenter._scale_drag_session = scale_session
        presenter._move_drag_session = move_session
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", MagicMock()
        ), patch(
            "control_me.maya.operations.RotateDragSession.start",
            return_value=MagicMock(),
        ):
            presenter.rotate_drag_start(slider_value=0)

        scale_session.end.assert_not_called()
        move_session.end.assert_not_called()

    def test_manual_rotate_delegates_with_axis_and_center(self):
        presenter = ControlPresenter(svc=_FakeService())
        rot_mock = MagicMock(return_value=2)
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", MagicMock()
        ), patch("control_me.maya.operations.rotate_selected_cvs_around", rot_mock):
            assert presenter.rotate_apply_manual(30.0, axes="xz", from_center=True) == 2

        rot_mock.assert_called_once_with(30.0, axes="xz", from_center=True)

    def test_manual_rotate_of_zero_is_a_noop(self):
        presenter = ControlPresenter(svc=_FakeService())
        rot_mock = MagicMock()
        with patch("control_me.maya.operations.rotate_selected_cvs_around", rot_mock):
            assert presenter.rotate_apply_manual(0.0) == 0
        rot_mock.assert_not_called()

    def test_reset_restores_all_three_axes(self):
        presenter = ControlPresenter(svc=_FakeService())
        reset_mock = MagicMock(return_value=1)
        with patch("control_me.maya.operations.reset_selected_cvs", reset_mock):
            assert presenter.rotate_reset() == 1

        reset_mock.assert_called_once_with(presenter._cv_snapshots, axes="xyz")


# ---------------------------------------------------------------------------
# scale_apply_manual / scale_reset
# ---------------------------------------------------------------------------

class TestManualScaleAndReset:
    def test_manual_apply_captures_snapshots_and_scales(self):
        presenter = ControlPresenter(svc=_FakeService())
        ensure_mock = MagicMock()
        scale_mock = MagicMock(return_value=3)
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", ensure_mock,
        ), patch(
            "control_me.maya.operations.scale_selected_cvs", scale_mock,
        ):
            count = presenter.scale_apply_manual(2.5)

        assert count == 3
        ensure_mock.assert_called_once_with(presenter._cv_snapshots)
        scale_mock.assert_called_once_with(
            2.5, axes="xyz", from_center=False, scale_together=False
        )

    def test_manual_apply_scales_down_on_factor_below_one(self):
        presenter = ControlPresenter(svc=_FakeService())
        scale_mock = MagicMock(return_value=1)
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", MagicMock(),
        ), patch(
            "control_me.maya.operations.scale_selected_cvs", scale_mock,
        ):
            presenter.scale_apply_manual(0.5)

        scale_mock.assert_called_once_with(
            0.5, axes="xyz", from_center=False, scale_together=False
        )

    def test_manual_apply_skips_identity_and_invalid(self):
        presenter = ControlPresenter(svc=_FakeService())
        ensure_mock = MagicMock()
        scale_mock = MagicMock()
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", ensure_mock,
        ), patch(
            "control_me.maya.operations.scale_selected_cvs", scale_mock,
        ):
            assert presenter.scale_apply_manual(1.0) == 0  # no change
            assert presenter.scale_apply_manual(0.0) == 0  # invalid
            assert presenter.scale_apply_manual(-1.0) == 0  # invalid

        ensure_mock.assert_not_called()
        scale_mock.assert_not_called()

    def test_reset_delegates_to_reset_selected_cvs(self):
        presenter = ControlPresenter(svc=_FakeService())
        # Pre-seed snapshots so has_scale_snapshots reads true.
        presenter._cv_snapshots["arm_ctrl"] = {"shape1": [(0, 0, 0)]}
        reset_mock = MagicMock(return_value=1)
        with patch("control_me.maya.operations.reset_selected_cvs", reset_mock):
            count = presenter.scale_reset()

        assert count == 1
        reset_mock.assert_called_once_with(
            presenter._cv_snapshots, axes="xyz",
        )
        assert presenter.has_scale_snapshots is True  # snapshots survive reset

    def test_reset_forwards_axes(self):
        presenter = ControlPresenter(svc=_FakeService())
        presenter._cv_snapshots["arm_ctrl"] = {"shape1": [(0, 0, 0)]}
        reset_mock = MagicMock(return_value=1)
        with patch("control_me.maya.operations.reset_selected_cvs", reset_mock):
            presenter.scale_reset(axes="xz")

        reset_mock.assert_called_once_with(
            presenter._cv_snapshots, axes="xz",
        )

    def test_drag_start_forwards_axes(self):
        presenter = ControlPresenter(svc=_FakeService())
        start_mock = MagicMock(return_value=MagicMock())
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", MagicMock(),
        ), patch(
            "control_me.maya.operations.ScaleDragSession.start", start_mock,
        ):
            presenter.scale_drag_start(slider_value=100, axes="xy")

        start_mock.assert_called_once_with(axes="xy", from_center=False, scale_together=False)

    def test_manual_apply_forwards_axes(self):
        presenter = ControlPresenter(svc=_FakeService())
        scale_mock = MagicMock(return_value=2)
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", MagicMock(),
        ), patch(
            "control_me.maya.operations.scale_selected_cvs", scale_mock,
        ):
            presenter.scale_apply_manual(2.5, axes="z")

        scale_mock.assert_called_once_with(
            2.5, axes="z", from_center=False, scale_together=False
        )

    def test_drag_start_forwards_from_center(self):
        presenter = ControlPresenter(svc=_FakeService())
        start_mock = MagicMock(return_value=MagicMock())
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", MagicMock(),
        ), patch(
            "control_me.maya.operations.ScaleDragSession.start", start_mock,
        ):
            presenter.scale_drag_start(slider_value=100, from_center=True)

        start_mock.assert_called_once_with(axes="xyz", from_center=True, scale_together=False)

    def test_manual_apply_forwards_from_center(self):
        presenter = ControlPresenter(svc=_FakeService())
        scale_mock = MagicMock(return_value=2)
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", MagicMock(),
        ), patch(
            "control_me.maya.operations.scale_selected_cvs", scale_mock,
        ):
            presenter.scale_apply_manual(2.5, from_center=True)

        scale_mock.assert_called_once_with(
            2.5, axes="xyz", from_center=True, scale_together=False
        )

    def test_drag_start_forwards_scale_together(self):
        presenter = ControlPresenter(svc=_FakeService())
        start_mock = MagicMock(return_value=MagicMock())
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", MagicMock(),
        ), patch(
            "control_me.maya.operations.ScaleDragSession.start", start_mock,
        ):
            presenter.scale_drag_start(slider_value=100, scale_together=True)

        start_mock.assert_called_once_with(
            axes="xyz", from_center=False, scale_together=True
        )

    def test_manual_apply_forwards_scale_together(self):
        presenter = ControlPresenter(svc=_FakeService())
        scale_mock = MagicMock(return_value=2)
        with patch(
            "control_me.maya.operations.ensure_snapshots_for_selection", MagicMock(),
        ), patch(
            "control_me.maya.operations.scale_selected_cvs", scale_mock,
        ):
            presenter.scale_apply_manual(2.5, scale_together=True)

        scale_mock.assert_called_once_with(
            2.5, axes="xyz", from_center=False, scale_together=True
        )


# ---------------------------------------------------------------------------
# Mirror delegates to operations
# ---------------------------------------------------------------------------

class TestMirrorControls:
    def test_mirror_forwards_axis_and_returns_counts(self):
        presenter = ControlPresenter(svc=_FakeService())
        mirror_mock = MagicMock(return_value=(2, 1, 0))
        with patch("control_me.maya.operations.mirror_selected_controls", mirror_mock):
            result = presenter.mirror_controls("y")

        assert result == (2, 1, 0)
        # user_tokens defaults to None -- mirror_controls forwards it
        # positionally even when the caller (here) doesn't pass one.
        mirror_mock.assert_called_once_with("y", None)


# ---------------------------------------------------------------------------
# Viewport control colour delegates to operations
# ---------------------------------------------------------------------------

class TestViewportColor:
    def test_set_delegates(self):
        presenter = ControlPresenter(svc=_FakeService())
        set_mock = MagicMock(return_value=3)
        with patch("control_me.maya.operations.set_selected_controls_color", set_mock):
            count = presenter.set_viewport_color((1.0, 0.0, 0.0))

        assert count == 3
        set_mock.assert_called_once_with((1.0, 0.0, 0.0))

    def test_reset_delegates(self):
        presenter = ControlPresenter(svc=_FakeService())
        reset_mock = MagicMock(return_value=3)
        with patch("control_me.maya.operations.reset_selected_controls_color", reset_mock):
            count = presenter.reset_viewport_color()

        assert count == 3
        reset_mock.assert_called_once_with()


# ---------------------------------------------------------------------------
# Library replacement broadcasts a signal so the view can re-render
# ---------------------------------------------------------------------------

class TestImportDatabaseSignal:
    def test_import_emits_library_replaced(self):
        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)
        signal_seen: list[bool] = []
        presenter.library_replaced.connect(lambda: signal_seen.append(True))

        presenter.import_database("/tmp/x.db")

        assert svc.imported_from == ["/tmp/x.db"]
        assert signal_seen == [True]

    def test_merge_returns_the_result_and_emits_library_replaced(self):
        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)
        signal_seen: list[bool] = []
        presenter.library_replaced.connect(lambda: signal_seen.append(True))

        assert presenter.merge_database("/tmp/x.db").added == ["square"]

        assert svc.merged_from == ["/tmp/x.db"]
        assert signal_seen == [True]

    def test_a_merge_that_adds_nothing_skips_the_reload(self):
        svc = _FakeService()
        svc.merge_adds = []
        presenter = ControlPresenter(svc=svc)
        signal_seen: list[bool] = []
        presenter.library_replaced.connect(lambda: signal_seen.append(True))

        presenter.merge_database("/tmp/x.db")

        assert signal_seen == []


# ---------------------------------------------------------------------------
# Replace / rotate / drop simply delegate (smoke tests)
# ---------------------------------------------------------------------------

class TestDelegation:
    def test_replace_returns_operation_count(self):
        presenter = ControlPresenter(svc=_FakeService())
        with patch(
            "control_me.maya.operations.replace_controls_in_selection",
            return_value=2,
        ):
            assert presenter.replace_control_shape({"name": "x"}) == 2

    def test_rotate_returns_operation_count(self):
        presenter = ControlPresenter(svc=_FakeService())
        with patch(
            "control_me.maya.operations.rotate_selected_cvs",
            return_value=1,
        ):
            assert presenter.rotate_cvs("x", 90) == 1

    def test_drop_skips_when_no_shapes(self):
        presenter = ControlPresenter(svc=_FakeService())
        drop_mock = MagicMock()
        with patch("control_me.maya.operations.drop_controls_at_origin", drop_mock):
            result = presenter.create_controls_from_drop([])

        assert result == []
        drop_mock.assert_not_called()

    def test_drop_forwards_shapes(self):
        presenter = ControlPresenter(svc=_FakeService())
        drop_mock = MagicMock(return_value=["ctrl1", "ctrl2"])
        with patch("control_me.maya.operations.drop_controls_at_origin", drop_mock):
            result = presenter.create_controls_from_drop([{"name": "a"}])

        assert result == ["ctrl1", "ctrl2"]
        drop_mock.assert_called_once()


# ---------------------------------------------------------------------------
# Library CRUD (shape database)
# ---------------------------------------------------------------------------

class TestLibraryCrud:
    def test_duplicate_shapes_returns_source_new_key_and_label(self):
        """The source key is what lets the UI place the duplicate next to
        it instead of always at the end of the library — see
        ControlMe._insert_shape_ui / add_shape_item's after_key."""
        svc = _FakeService()
        svc.shapes["circle"] = {"name": "circle", "label": "Circle"}
        presenter = ControlPresenter(svc=svc)

        result = presenter.duplicate_shapes(["circle"])

        assert result == [("circle", "circle_copy", "Circle")]

    def test_duplicate_shapes_skips_failed_duplicates(self):
        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)

        result = presenter.duplicate_shapes(["missing"])

        assert result == []

    def test_combine_shapes_delegates_to_service(self):
        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)
        svc.combine_shapes = lambda keys: ("merged", "Merged Label")

        assert presenter.combine_shapes(["a", "b"]) == ("merged", "Merged Label")

    def test_reorder_shapes_delegates_to_service(self):
        svc = _FakeService()
        calls = []
        svc.reorder_shapes = lambda keys: calls.append(keys)
        presenter = ControlPresenter(svc=svc)

        presenter.reorder_shapes(["b", "a", "c"])

        assert calls == [["b", "a", "c"]]

    def test_rename_shape_delegates_to_service(self):
        svc = _FakeService()
        svc.shapes["circle"] = {"name": "circle", "label": "Circle"}
        presenter = ControlPresenter(svc=svc)

        new_key = presenter.rename_shape("circle", "Square")

        assert new_key == "square"
        assert "square" in svc.shapes

    def test_delete_shapes_removes_every_key(self):
        svc = _FakeService()
        svc.shapes["a"] = {"name": "a"}
        svc.shapes["b"] = {"name": "b"}
        presenter = ControlPresenter(svc=svc)

        presenter.delete_shapes(["a", "b"])

        assert svc.deleted == ["a", "b"]
        assert svc.shapes == {}

    def test_set_shapes_color_updates_every_key(self):
        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)

        presenter.set_shapes_color(["a", "b"], (1.0, 0.0, 0.0))

        assert svc.color_calls == [("a", (1.0, 0.0, 0.0)), ("b", (1.0, 0.0, 0.0))]

    def test_reset_shapes_color_clears_every_key(self):
        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)

        presenter.reset_shapes_color(["a", "b"])

        assert svc.color_calls == [("a", None), ("b", None)]

    def test_get_shape_curves_delegates_to_service(self):
        svc = _FakeService()
        svc.curve_lists["combo"] = [{"cv_positions": []}, {"cv_positions": []}]
        presenter = ControlPresenter(svc=svc)

        assert presenter.get_shape_curves("combo") == svc.curve_lists["combo"]

    def test_rename_curve_delegates_to_service(self):
        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)

        presenter.rename_curve("combo", 0, "Left Part")

        assert svc.curve_calls == [("rename", "combo", 0, "Left Part")]

    def test_update_preview_rotation_delegates_to_service(self):
        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)

        presenter.update_preview_rotation("combo", 12.5, -40.0)

        assert svc.curve_calls == [("preview_rotation", "combo", 12.5, -40.0)]

    def test_set_and_reset_curve_color_delegate_to_service(self):
        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)

        presenter.set_curve_color("combo", 0, (0.0, 1.0, 0.0))
        presenter.reset_curve_color("combo", 1)

        assert svc.curve_calls == [
            ("set_color", "combo", 0, (0.0, 1.0, 0.0)),
            ("reset_color", "combo", 1, None),
        ]


# ---------------------------------------------------------------------------
# Create control from Maya selection
# ---------------------------------------------------------------------------

class TestCreateControlFromSelection:
    def test_check_selection_returns_none_when_valid(self):
        from control_me.maya.control_creation import ControlSelection

        presenter = ControlPresenter(svc=_FakeService())
        selection = ControlSelection(kind="curves", curve_transforms=["c1"], edges=[])
        with patch("control_me.maya.control_creation.resolve_control_selection",
                   return_value=selection):
            assert presenter.check_selection_for_create() is None

    def test_check_selection_returns_error_when_invalid(self):
        from control_me.maya.control_creation import ControlSelection

        presenter = ControlPresenter(svc=_FakeService())
        selection = ControlSelection(
            kind="invalid", curve_transforms=[], edges=[], error="pick something"
        )
        with patch("control_me.maya.control_creation.resolve_control_selection",
                   return_value=selection):
            assert presenter.check_selection_for_create() == "pick something"

    def test_create_control_saves_shape_on_success(self):
        from control_me.maya.control_creation import ControlCreationResult, ControlSelection

        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)
        selection = ControlSelection(kind="curves", curve_transforms=["c1"], edges=[])
        conversion = ControlCreationResult(
            ok=True,
            shapes_data=[{"cv_positions": [[0, 0, 0]], "degree": 1, "knots": None}],
        )
        with patch("control_me.maya.control_creation.resolve_control_selection",
                   return_value=selection), \
             patch("control_me.maya.control_creation.create_shapes_from_selection",
                   return_value=conversion):
            result = presenter.create_control_from_selection("My Control")

        assert result.ok is True
        assert result.key == "my_control"
        assert result.label == "My Control"
        assert svc.saved[-1]["name"] == "my_control"

    def test_single_curve_color_is_promoted_to_the_shapes_own_color(self):
        """shapes_data[0]["color"] is otherwise ignored by the single-
        curve/flat save path -- promoting it to save_shape's own color=
        argument is the only way a scene control's override color
        survives Create from Selection at all for a plain, one-curve
        control."""
        from control_me.maya.control_creation import ControlCreationResult, ControlSelection

        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)
        selection = ControlSelection(kind="curves", curve_transforms=["c1"], edges=[])
        conversion = ControlCreationResult(
            ok=True,
            shapes_data=[{
                "cv_positions": [[0, 0, 0]], "degree": 1, "knots": None,
                "color": (1.0, 0.0, 0.0),
            }],
        )
        with patch("control_me.maya.control_creation.resolve_control_selection",
                   return_value=selection), \
             patch("control_me.maya.control_creation.create_shapes_from_selection",
                   return_value=conversion):
            presenter.create_control_from_selection("Red Control")

        assert svc.saved[-1]["color"] == (1.0, 0.0, 0.0)

    def test_multi_curve_colors_stay_per_curve_not_promoted(self):
        """2+ curves: no single color to promote if they differ -- same
        reasoning combine_shapes already uses. Each curve's own color
        stays inside shapes_data (untouched here); the shape's own
        overall color= must stay None."""
        from control_me.maya.control_creation import ControlCreationResult, ControlSelection

        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)
        selection = ControlSelection(kind="curves", curve_transforms=["c1"], edges=[])
        conversion = ControlCreationResult(
            ok=True,
            shapes_data=[
                {"cv_positions": [[0, 0, 0]], "degree": 1, "knots": None,
                 "color": (0.0, 1.0, 0.0)},
                {"cv_positions": [[1, 1, 1]], "degree": 1, "knots": None,
                 "color": (0.0, 0.0, 1.0)},
            ],
        )
        with patch("control_me.maya.control_creation.resolve_control_selection",
                   return_value=selection), \
             patch("control_me.maya.control_creation.create_shapes_from_selection",
                   return_value=conversion):
            presenter.create_control_from_selection("Two Tone")

        assert svc.saved[-1]["color"] is None
        assert svc.saved[-1]["shapes_data"][0]["color"] == (0.0, 1.0, 0.0)
        assert svc.saved[-1]["shapes_data"][1]["color"] == (0.0, 0.0, 1.0)

    def test_create_control_fails_on_invalid_selection(self):
        from control_me.maya.control_creation import ControlSelection

        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)
        selection = ControlSelection(
            kind="invalid", curve_transforms=[], edges=[], error="pick something"
        )
        with patch("control_me.maya.control_creation.resolve_control_selection",
                   return_value=selection):
            result = presenter.create_control_from_selection("My Control")

        assert result.ok is False
        assert result.error == "pick something"
        assert svc.saved == []

    def test_create_control_fails_on_conversion_error(self):
        from control_me.maya.control_creation import ControlCreationResult, ControlSelection

        svc = _FakeService()
        presenter = ControlPresenter(svc=svc)
        selection = ControlSelection(kind="curves", curve_transforms=["c1"], edges=[])
        conversion = ControlCreationResult(ok=False, shapes_data=[], error="bad topology")
        with patch("control_me.maya.control_creation.resolve_control_selection",
                   return_value=selection), \
             patch("control_me.maya.control_creation.create_shapes_from_selection",
                   return_value=conversion):
            result = presenter.create_control_from_selection("My Control")

        assert result.ok is False
        assert result.error == "bad topology"
        assert svc.saved == []


class TestSceneSelectionHasCurves:
    """Rotate/Scale/Move/Center-on-pivot's enable/disable check -- see
    ``_selection.selection_has_curve_shapes`` for the actual Maya
    query."""

    def test_delegates_to_the_selection_helper(self):
        presenter = ControlPresenter(svc=_FakeService())
        with patch(
            "control_me.maya.operations._selection.selection_has_curve_shapes",
            return_value=True,
        ) as mock_check:
            assert presenter.scene_selection_has_curves() is True
            mock_check.assert_called_once()

    def test_false_when_the_helper_says_no(self):
        presenter = ControlPresenter(svc=_FakeService())
        with patch(
            "control_me.maya.operations._selection.selection_has_curve_shapes",
            return_value=False,
        ):
            assert presenter.scene_selection_has_curves() is False


class TestSliderScaleFactor:
    """The jog bar's position → multiplier mapping."""

    def test_detent_is_no_change(self):
        assert slider_scale_factor(0) == 1.0

    def test_half_span_doubles_and_halves(self):
        assert slider_scale_factor(50) == pytest.approx(2.0)
        assert slider_scale_factor(-50) == pytest.approx(0.5)

    def test_full_span_quadruples_and_quarters(self):
        assert slider_scale_factor(100) == pytest.approx(4.0)
        assert slider_scale_factor(-100) == pytest.approx(0.25)

    def test_growing_and_shrinking_are_symmetric(self):
        """Equal travel either way must be exact inverses — that symmetry is
        the whole reason for the exponential map, and it is what lets the
        detent sit in the true middle of the bar."""
        for pos in (10, 25, 50, 100):
            assert slider_scale_factor(pos) * slider_scale_factor(-pos) == pytest.approx(1.0)

    def test_factor_is_never_zero_or_negative(self):
        """No position can produce a degenerate factor, so callers need no guard."""
        for pos in range(-100, 101):
            assert slider_scale_factor(pos) > 0


class TestSliderScaleMultiplier:
    """Settings > Scale > Multiplier, amplifying the same drag."""

    def test_multiplier_of_one_changes_nothing(self):
        """The default has to be byte-identical to the un-amplified map, or
        every existing rig's muscle memory shifts under it."""
        for pos in (-100, -50, -7, 0, 7, 50, 100):
            assert slider_scale_factor(pos, multiplier=1.0) == slider_scale_factor(pos)

    def test_detent_stays_neutral_at_any_multiplier(self):
        """The one invariant that must never break: an untouched slider
        scales by exactly 1.0. Multiplying the factor rather than its
        distance from 1.0 would scale by the multiplier here instead."""
        for mult in (0.5, 1.0, 20.0, 1000.0):
            assert slider_scale_factor(0, multiplier=mult) == 1.0

    def test_bigger_multiplier_scales_more(self):
        base = slider_scale_factor(100)
        amplified = slider_scale_factor(100, multiplier=20.0)
        assert amplified > base
        # 1 + (4 - 1) * 20
        assert amplified == pytest.approx(61.0)

    def test_symmetry_survives_amplification(self):
        for pos in (10, 25, 50, 100):
            grow = slider_scale_factor(pos, multiplier=20.0)
            shrink = slider_scale_factor(-pos, multiplier=20.0)
            assert grow * shrink == pytest.approx(1.0)

    def test_amplified_factor_is_never_zero_or_negative(self):
        for pos in range(-100, 101):
            assert slider_scale_factor(pos, multiplier=1000.0) > 0

    def test_drag_uses_the_presenter_multiplier(self):
        """The wiring, not the maths: a drag has to read the multiplier the
        Settings dialog wrote, or the setting is inert."""
        presenter = ControlPresenter(svc=_FakeService())
        presenter.scale_multiplier = 20.0
        session = MagicMock()
        presenter._scale_drag_session = session
        presenter._scale_drag_last = 0

        presenter.scale_drag_apply(100)

        session.apply.assert_called_once()
        assert session.apply.call_args[0][0] == pytest.approx(61.0)


def test_move_slider_base_travel_is_three_units():
    """A full drag covers 3 scene units before any multiplier.

    One unit edge-to-edge was a barely-visible nudge on a normal rig, and
    the panel papered over it with a 3x default multiplier -- which made
    Move's "1x" mean "a third of the useful travel" while Scale's meant
    "no amplification". The 3 belongs in the base.
    """
    from control_me.presenter.control_presenter import (
        SLIDER_UNITS_PER_SPAN,
        slider_move_distance,
    )

    assert SLIDER_UNITS_PER_SPAN == 3.0
    assert slider_move_distance(100) == pytest.approx(3.0)
    assert slider_move_distance(-100) == pytest.approx(-3.0)
    assert slider_move_distance(0) == 0.0


def test_undo_library_reloads_the_view_only_when_something_was_undone():
    presenter = ControlPresenter(svc=_FakeService())
    reloads = []
    presenter.library_replaced.connect(lambda: reloads.append(1))
    presenter._svc.undo = lambda: None
    assert presenter.undo_library() is None
    assert reloads == []

    presenter._svc.undo = lambda: "Join"
    assert presenter.undo_library() == "Join"
    assert reloads == [1]


def test_a_refused_library_undo_still_reloads_the_view():
    """The library changed outside the panel, so the grid is out of date
    even though nothing was undone; the refusal still reaches the view."""
    from control_me.model.shape_service import LibraryChangedElsewhere

    presenter = ControlPresenter(svc=_FakeService())
    reloads = []
    presenter.library_replaced.connect(lambda: reloads.append(1))

    def refuse():
        raise LibraryChangedElsewhere("Join")
    presenter._svc.redo = refuse

    with pytest.raises(LibraryChangedElsewhere):
        presenter.redo_library()
    assert reloads == [1]


class TestResetSnapshotsStayHonest:
    """The R buttons restore the CVs as first touched. Operations that
    rewrite the shape must drop that memory; ones that are scales/rotations
    in disguise must record it first."""

    def _presenter(self):
        presenter = ControlPresenter(svc=_FakeService())
        presenter._cv_snapshots["ctl"] = {"shape": [[0, 0, 0]]}
        return presenter

    @pytest.mark.parametrize("name,call,args", [
        ("mirror_selected_controls", "mirror_controls", ("x",)),
        ("replace_controls_in_selection", "replace_control_shape", ({"name": "x"},)),
        ("copy_shape_to_selected", "copy_shape_to_selected", ()),
    ])
    def test_shape_rewriting_ops_forget_the_originals(self, name, call, args):
        presenter = self._presenter()
        with patch(f"control_me.maya.operations.{name}", MagicMock(return_value=1)):
            getattr(presenter, call)(*args)
        assert presenter._cv_snapshots == {}

    def test_loading_a_scene_snapshot_forgets_the_originals(self):
        """Found by the architecture audit: Load Scene Controls rewrote the
        shapes but kept the old originals, so R put back pre-load CVs."""
        presenter = self._presenter()
        with patch("control_me.maya.scene_snapshot.load_scene_snapshot",
                   MagicMock(return_value="result")):
            assert presenter.load_scene_snapshot("x.json") == "result"
        assert presenter._cv_snapshots == {}

    def test_even_a_failing_op_forgets_the_originals(self):
        presenter = self._presenter()
        with patch("control_me.maya.operations.copy_shape_to_selected",
                   MagicMock(side_effect=RuntimeError("boom"))):
            with pytest.raises(RuntimeError):
                presenter.copy_shape_to_selected()
        assert presenter._cv_snapshots == {}

    def test_rot90_and_match_size_snapshot_first(self):
        presenter = ControlPresenter(svc=_FakeService())
        ensure = MagicMock()
        with patch("control_me.maya.operations.ensure_snapshots_for_selection", ensure), \
             patch("control_me.maya.operations.rotate_selected_cvs", MagicMock(return_value=1)), \
             patch("control_me.maya.operations.match_size_to_active", MagicMock(return_value=1)):
            presenter.rotate_cvs("x", 90)
            presenter.match_size_to_active()
        assert ensure.call_count == 2
        ensure.assert_called_with(presenter._cv_snapshots)

    def test_invalidate_clears_everything(self):
        presenter = self._presenter()
        presenter.invalidate_cv_snapshots()
        assert not presenter.has_scale_snapshots
