from __future__ import annotations

import json

import pytest

from control_me.compat import QtCore, QtGui, QtWidgets
from control_me.maya.control_creation import ControlCreationResult, ControlSelection
from control_me.model.shape_data import decode_color
from control_me.presenter import control_presenter
from control_me.views import main_view, maya_integration


def settle(until=None, timeout_ms: int = 3000) -> None:
    """Drive the event loop until the jog bars' recentre animation lands.

    ``_recentre_scale_slider`` animates the handle home over 180ms with a
    QPropertyAnimation -- that glide is the behaviour, not an implementation
    detail. Asserting the end value straight after the trigger reads the
    handle mid-flight, which is why these assertions have to wait.

    Waits on a CONDITION rather than a fixed duration. A fixed 400ms budget
    passed on an idle machine and failed under a full-suite run, which is the
    worst kind of test: green alone, red in CI, and neither result about the
    code. ``until`` is polled; the timeout only bounds a genuine failure.

    They did not have to wait at all under the old headless Qt stub: its
    QPropertyAnimation jumped to the end value the instant it started,
    because with no event loop to drive frames a live animation would have
    left the value stuck at the start forever. Faithful to the outcome, but
    it erased the difference between "the app left the slider at 0" and "the
    app asked for an animation towards 0". Only the second is true at the
    moment these tests look.
    """
    from control_me.compat import QtCore, QtWidgets

    deadline = QtCore.QDeadlineTimer(timeout_ms)
    while not deadline.hasExpired():
        QtWidgets.QApplication.processEvents()
        if until is not None and until():
            return


def laid_out(widget) -> list:
    """The widgets a layout holds, in order.

    The stub exposed its own `_layout.children` list; real Qt has no such
    attribute, so the order has to be read back off the layout itself.
    Spacers and nested layouts have no widget and are skipped -- these
    assertions are about which widgets sit where.
    """
    layout = widget.layout()
    if layout is None:
        return []
    items = (layout.itemAt(i) for i in range(layout.count()))
    return [item.widget() for item in items if item is not None and item.widget()]


def _sample_shapes() -> list[dict]:
    return [
        {
            "name": "circle",
            "label": "Circle",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0], [0, 1, 0]]),
            "degree": 1,
            "color": None,
        },
        {
            "name": "arrow",
            "label": "Arrow",
            "cv_data": json.dumps(
                {"v": 1, "cv": [[0, 0, 0], [1, 0, 0], [1, 1, 0]], "form": 0}
            ),
            "degree": 1,
            "color": json.dumps([0.2, 0.4, 0.6]),
        },
    ]


def _huge_combined_shape(name: str = "huge", n: int = 51) -> dict:
    """A shape with more than MAX_INLINE_SUBSHAPES curves -- the
    pathological case (reported live: 5430 curves from what was almost
    certainly an accidental dense-mesh capture) that must never be
    expanded inline."""
    return {
        "name": name,
        "label": name,
        "cv_data": json.dumps({
            "v": 2,
            "shapes": [
                {"cv": [[i, 0, 0], [i, 1, 0]], "degree": 1} for i in range(n)
            ],
        }),
        "degree": 1,
        "color": None,
    }


def _combined_shape() -> dict:
    return {
        "name": "combo",
        "label": "Combo Shape",
        "cv_data": json.dumps({
            "v": 2,
            "shapes": [
                {"cv": [[0, 0, 0], [1, 0, 0]], "degree": 1, "color": [1.0, 0.0, 0.0]},
                {"cv": [[0, 1, 0], [1, 1, 0]], "degree": 1, "color": [0.0, 1.0, 0.0]},
            ],
        }),
        "degree": 1,
        "color": None,
    }


def _combined_shape_3() -> dict:
    """Same as _combined_shape but with a third curve -- needed to test
    multi-curve Remove without tripping the "never remove the last
    curve" guard."""
    return {
        "name": "combo3",
        "label": "Combo3 Shape",
        "cv_data": json.dumps({
            "v": 2,
            "shapes": [
                {"cv": [[0, 0, 0], [1, 0, 0]], "degree": 1, "color": [1.0, 0.0, 0.0]},
                {"cv": [[0, 1, 0], [1, 1, 0]], "degree": 1, "color": [0.0, 1.0, 0.0]},
                {"cv": [[0, 2, 0], [1, 2, 0]], "degree": 1, "color": [0.0, 0.0, 1.0]},
            ],
        }),
        "degree": 1,
        "color": None,
    }


def _touching_combined_shape() -> dict:
    """Three curves: the first two touch end-to-end (a valid Join
    target), the third sits apart untouched -- needed alongside
    _combined_shape_3 (whose three curves are parallel and never touch)
    for testing Join Sub-shapes specifically."""
    return {
        "name": "touching",
        "label": "Touching Shape",
        "cv_data": json.dumps({
            "v": 2,
            "shapes": [
                {"cv": [[0, 0, 0], [1, 0, 0]], "degree": 1},
                {"cv": [[1, 0, 0], [2, 0, 0]], "degree": 1},
                {"cv": [[5, 5, 5], [6, 6, 6]], "degree": 1},
            ],
        }),
        "degree": 1,
        "color": None,
    }


class _FakeSettings:
    def __init__(self):
        self._values: dict[str, object] = {}

    def value(self, key: str):
        return self._values.get(key)

    def setValue(self, key: str, value) -> None:
        self._values[key] = value


class _FakeShapeService:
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

    def __init__(self, shapes: list[dict] | None = None):
        self.shapes = {
            shape["name"]: dict(shape) for shape in (shapes or _sample_shapes())
        }
        self.initialize_calls = 0
        self.seed_calls = 0
        self.save_calls: list[dict] = []
        self.color_calls: list[tuple[str, tuple | None]] = []
        self.delete_calls: list[str] = []

    def initialize(self) -> None:
        self.initialize_calls += 1

    def seed_builtins(self) -> None:
        self.seed_calls += 1

    def list_shapes(self, search: str = "") -> list[dict]:
        shapes = [dict(shape) for shape in self.shapes.values()]
        if not search:
            return shapes
        q = search.lower()
        return [shape for shape in shapes if q in shape["label"].lower()]

    def get_shape(self, name: str) -> dict | None:
        shape = self.shapes.get(name)
        return dict(shape) if shape else None

    def save_shape(
        self, name: str, label: str, shapes_data: list[dict], color=None
    ) -> None:
        if len(shapes_data) == 1:
            cv_data = json.dumps(shapes_data[0]["cv_positions"])
        else:
            cv_data = json.dumps(
                {
                    "v": 2,
                    "shapes": [
                        {
                            "cv": shape["cv_positions"],
                            "degree": shape.get("degree", 1),
                            "knots": shape.get("knots"),
                            "form": shape.get("form", 0),
                        }
                        for shape in shapes_data
                    ],
                }
            )
        self.shapes[name] = {
            "name": name,
            "label": label,
            "cv_data": cv_data,
            "degree": shapes_data[0].get("degree", 1),
            "color": json.dumps(list(color)) if color is not None else None,
        }
        self.save_calls.append(
            {
                "name": name,
                "label": label,
                "shapes_data": shapes_data,
                "color": color,
            }
        )

    def update_color(self, name: str, rgb: tuple | None) -> None:
        self.color_calls.append((name, rgb))
        if name in self.shapes:
            self.shapes[name]["color"] = (
                json.dumps(list(rgb)) if rgb is not None else None
            )
            # Mirrors database/manager.py's update_shape_color: clearing
            # the whole-shape color also strips every curve's own color
            # from a combined (v2) shape's cv_data.
            if rgb is None:
                cv_data = json.loads(self.shapes[name]["cv_data"])
                if isinstance(cv_data, dict) and cv_data.get("v") == 2:
                    for s in cv_data["shapes"]:
                        s.pop("color", None)
                    self.shapes[name]["cv_data"] = json.dumps(cv_data)

    def duplicate_shape(self, name: str) -> str | None:
        shape = self.shapes.get(name)
        if not shape:
            return None
        counter = 1
        new_name = f"{name}{counter}"
        while new_name in self.shapes:
            counter += 1
            new_name = f"{name}{counter}"
        self.shapes[new_name] = dict(
            shape, name=new_name, label=f"{shape['label']} {counter}"
        )
        return new_name

    def rename_shape(self, old: str, new_label: str) -> str:
        new_name = new_label.lower().replace(" ", "_")
        shape = self.shapes.pop(old)
        shape["name"] = new_name
        shape["label"] = new_label
        self.shapes[new_name] = shape
        return new_name

    def delete_shape(self, name: str) -> None:
        self.delete_calls.append(name)
        self.shapes.pop(name, None)

    def combine_shapes(self, names: list[str]) -> tuple[str, str] | None:
        shapes = [self.shapes[n] for n in names if n in self.shapes]
        if len(shapes) < 2:
            return None
        new_name = "combined"
        counter = 1
        while new_name in self.shapes:
            new_name = f"combined{counter}"
            counter += 1
        label = " + ".join(s["label"] for s in shapes)
        self.shapes[new_name] = dict(shapes[0], name=new_name, label=label)
        return new_name, label

    def get_shape_curves(self, name: str) -> list[dict]:
        from control_me.model.shape_data import decode_cv_data, shape_curves

        shape = self.shapes.get(name)
        if not shape:
            return []
        return shape_curves(decode_cv_data(shape["cv_data"]), shape.get("degree", 1))

    def _update_curve_field(self, name: str, index: int, field: str, value) -> None:
        shape = self.shapes.get(name)
        if not shape:
            return
        data = json.loads(shape["cv_data"])
        if not isinstance(data, dict) or data.get("v") != 2:
            return
        if value is None:
            data["shapes"][index].pop(field, None)
        else:
            data["shapes"][index][field] = value
        shape["cv_data"] = json.dumps(data)

    def update_preview_rotation(self, name: str, pitch: float, yaw: float) -> None:
        shape = self.shapes.get(name)
        if shape:
            shape["preview_pitch"] = pitch
            shape["preview_yaw"] = yaw

    def set_thumbnail_rotation(self, name: str, pitch: float, yaw: float) -> None:
        shape = self.shapes.get(name)
        if shape:
            shape["thumb_pitch"] = pitch
            shape["thumb_yaw"] = yaw

    def reset_thumbnail(self, name: str) -> None:
        shape = self.shapes.get(name)
        if shape:
            shape["thumb_pitch"] = shape["thumb_yaw"] = None

    def rename_curve(self, name: str, index: int, new_name: str) -> None:
        self._update_curve_field(name, index, "name", new_name)

    def set_curve_color(self, name: str, index: int, rgb: tuple) -> None:
        self._update_curve_field(name, index, "color", list(rgb))

    def reset_curve_color(self, name: str, index: int) -> None:
        self._update_curve_field(name, index, "color", None)

    def remove_curve(self, name: str, index: int) -> None:
        shape = self.shapes.get(name)
        if not shape:
            return
        data = json.loads(shape["cv_data"])
        if not isinstance(data, dict) or data.get("v") != 2:
            return
        shapes = data.get("shapes", [])
        if not (0 <= index < len(shapes)) or len(shapes) <= 1:
            return
        del shapes[index]
        shape["cv_data"] = json.dumps(data)

    def join_curves(self, name: str, indices: list, tolerance: float | None = None):
        from control_me.model.shape_data import JoinCurvesResult
        from control_me.model.shape_data import join_curves as _join_curves

        if len(indices) < 2:
            return JoinCurvesResult(ok=False, error="Select at least two sub-shapes to join.")
        shape = self.shapes.get(name)
        if not shape:
            return JoinCurvesResult(ok=False, error="Shape not found.")
        data = json.loads(shape["cv_data"])
        if not isinstance(data, dict) or data.get("v") != 2:
            return JoinCurvesResult(
                ok=False, error="This shape has no separate sub-shapes to join."
            )
        shapes = data.get("shapes", [])
        if not all(0 <= i < len(shapes) for i in indices):
            return JoinCurvesResult(ok=False, error="Selected sub-shapes are out of range.")
        curves = [
            {
                "cv_positions": shapes[i]["cv"],
                "degree": shapes[i].get("degree", 1),
                "form": shapes[i].get("form", 0),
                "color": tuple(shapes[i]["color"]) if shapes[i].get("color") else None,
            }
            for i in indices
        ]
        result = _join_curves(curves, tolerance=tolerance)
        if not result.ok or result.curve is None:
            return result
        new_entry = {
            "cv": [list(p) for p in result.curve["cv_positions"]],
            "degree": result.curve["degree"],
            "form": result.curve["form"],
        }
        if result.curve.get("color"):
            new_entry["color"] = list(result.curve["color"])
        joined = set(indices)
        new_shapes, inserted = [], False
        for i, s in enumerate(shapes):
            if i in joined:
                if not inserted:
                    new_shapes.append(new_entry)
                    inserted = True
                continue
            new_shapes.append(s)
        data["shapes"] = new_shapes
        shape["cv_data"] = json.dumps(data)
        return None

    def join_shapes(self, names: list, tolerance: float | None = None):
        from control_me.model.shape_data import (
            JoinCurvesResult,
            decode_cv_data,
            shape_curves,
        )
        from control_me.model.shape_data import (
            join_curves as _join_curves,
        )

        curves, labels = [], []
        for name in names:
            shape = self.shapes.get(name)
            if not shape:
                continue
            source_curves = shape_curves(
                decode_cv_data(shape["cv_data"]), shape.get("degree", 1)
            )
            if len(source_curves) > 1:
                return JoinCurvesResult(
                    ok=False, error=f'"{shape["label"]}" is already a combined shape.'
                )
            curves.append(source_curves[0])
            labels.append(shape["label"])
        if len(labels) < 2:
            return None
        result = _join_curves(curves, tolerance=tolerance)
        if not result.ok or result.curve is None:
            return result
        new_name = "_".join(label.replace(" ", "_") for label in labels)
        new_label = " + ".join(labels)
        self.shapes[new_name] = {
            "name": new_name,
            "label": new_label,
            "cv_data": json.dumps(result.curve["cv_positions"]),
            "degree": result.curve["degree"],
            "color": None,
        }
        return new_name, new_label


@pytest.fixture
def controlme_factory(monkeypatch, qapp):
    # Earlier tests (e.g. test_control_creation) register fake maya modules
    # in sys.modules, which makes control_me.compat.is_maya() return True. Force it
    # back to False inside maya_integration so maya_main_window() short-circuits
    # to None instead of touching the mocked maya.OpenMayaUI.
    monkeypatch.setattr(maya_integration, "is_maya", lambda: False)
    # Same reason, for ControlPresenter.scene_selection_has_curves() --
    # every ControlMe construction below calls it once up front (see
    # main_view.py's __init__), and it must not touch real/mocked
    # maya.cmds in these _FakeShapeService-based tests.
    monkeypatch.setattr(control_presenter, "is_maya", lambda: False)

    created: list[main_view.ControlMe] = []

    def _make(
        service: _FakeShapeService | None = None,
        settings: _FakeSettings | None = None,
    ) -> tuple[main_view.ControlMe, _FakeShapeService, _FakeSettings]:
        fake_service = service or _FakeShapeService()
        fake_settings = settings or _FakeSettings()
        monkeypatch.setattr(
            main_view.QtCore, "QSettings", lambda *args, **kwargs: fake_settings
        )
        widget = main_view.ControlMe(service=fake_service)
        created.append(widget)
        return widget, fake_service, fake_settings

    yield _make

    for widget in created:
        widget.close()


def test_load_shapes_refreshes_panels_from_service(controlme_factory):
    widget, service, _settings = controlme_factory()

    assert service.initialize_calls == 1
    assert service.seed_calls == 1
    assert widget.outliner.list_widget.count() == 2
    assert widget.image_view.list_widget.count() == 2

    service.shapes["cross"] = {
        "name": "cross",
        "label": "Cross",
        "cv_data": json.dumps([[0, 0, 0], [0, 1, 0]]),
        "degree": 1,
        "color": None,
    }

    widget._load_shapes()

    assert widget.outliner.list_widget.count() == 3
    assert widget.image_view.list_widget.count() == 3
    assert widget._shape_labels["cross"] == "Cross"


def test_selected_keys_fall_back_to_outliner_when_image_selection_is_empty(
    controlme_factory,
):
    widget, _service, _settings = controlme_factory()

    widget.image_view.list_widget.clearSelection()
    widget.outliner.list_widget.blockSignals(True)
    widget.outliner.list_widget.setCurrentRow(1)
    widget.outliner.list_widget.item(1).setSelected(True)
    widget.outliner.list_widget.blockSignals(False)

    assert widget._selected_keys() == ["arrow"]


def test_sync_outliner_from_image_selection_updates_the_selection(
    controlme_factory,
):
    widget, _service, _settings = controlme_factory()

    widget.image_view.list_widget.setCurrentRow(1)
    widget.image_view.list_widget.item(0).setSelected(True)
    widget.image_view.list_widget.item(1).setSelected(True)

    widget._sync_outliner_from_image_selection()

    assert set(widget.outliner.selected_keys()) == {"circle", "arrow"}
    assert widget.outliner.selected_key() == "arrow"


def test_duplicate_shape_adds_new_item_to_both_panels(controlme_factory):
    widget, _service, _settings = controlme_factory()

    widget.image_view.list_widget.setCurrentRow(0)
    widget.image_view.list_widget.item(0).setSelected(True)

    widget._duplicate_shape()

    assert "circle1" in widget._shape_labels
    assert widget.outliner.list_widget.count() == 3
    assert widget.image_view.list_widget.count() == 3


def test_combine_btn_enabled_only_with_two_or_more_selected(controlme_factory):
    """The Combine toolbar button enables/disables with selection count.

    Same convention as the context menu's Combine entry (present but
    greyed out below 2 selections): the button always stays in the
    Library group so the row doesn't reflow as the selection changes.
    """
    widget, _service, _settings = controlme_factory()
    assert widget.combine_btn.isEnabled() is False

    widget.image_view.list_widget.item(0).setSelected(True)
    widget._update_combine_btn_visibility()
    assert widget.combine_btn.isEnabled() is False

    widget.image_view.list_widget.item(1).setSelected(True)
    widget._update_combine_btn_visibility()
    assert widget.combine_btn.isEnabled() is True

    widget.image_view.list_widget.item(0).setSelected(False)
    widget._update_combine_btn_visibility()
    assert widget.combine_btn.isEnabled() is False


def test_combine_btn_click_combines_the_current_selection(controlme_factory):
    widget, _service, _settings = controlme_factory()

    widget.image_view.list_widget.item(0).setSelected(True)
    widget.image_view.list_widget.item(1).setSelected(True)

    widget._combine_selected_shapes()

    assert "combined" in widget._shape_labels
    assert widget.image_view.list_widget.count() == 3


def test_join_shapes_from_context_menu_welds_selected_shapes(controlme_factory):
    shapes = [
        {
            "name": "left", "label": "Left",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0]]), "degree": 1, "color": None,
        },
        {
            "name": "right", "label": "Right",
            "cv_data": json.dumps([[1, 0, 0], [2, 0, 0]]), "degree": 1, "color": None,
        },
    ]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    widget._join_shapes(["left", "right"])

    assert "Left_Right" in widget._shape_labels
    curves = widget._presenter.get_shape_curves("Left_Right")
    assert len(curves) == 1
    assert curves[0]["cv_positions"] == [[0, 0, 0], [1, 0, 0], [2, 0, 0]]


def test_join_shapes_that_dont_touch_warns_instead_of_creating_a_shape(
    controlme_factory, monkeypatch
):
    shapes = [
        {
            "name": "left", "label": "Left",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0]]), "degree": 1, "color": None,
        },
        {
            "name": "far", "label": "Far",
            "cv_data": json.dumps([[50, 50, 50], [51, 51, 51]]), "degree": 1, "color": None,
        },
    ]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    # "left"/"far" are genuinely far apart, so this failure carries a
    # suggested_tolerance -- _offer_join_retry asks via .question, not
    # .warning, in that case. Declining (No) keeps this test's original
    # intent: nothing gets created.
    monkeypatch.setattr(main_view.ControlMe, "_confirm", lambda self, *a, **k: False)

    widget._join_shapes(["left", "far"])

    assert "Left_Far" not in widget._shape_labels


def test_join_shapes_retry_with_the_suggested_tolerance_creates_the_shape(
    controlme_factory, monkeypatch
):
    """Accepting the retry offer re-attempts the SAME join with the
    tolerance the failure suggested, instead of just failing outright --
    requested live so a real small capture gap doesn't need a whole
    separate settings trip to bridge."""
    shapes = [
        {
            "name": "left", "label": "Left",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0]]), "degree": 1, "color": None,
        },
        {
            "name": "near", "label": "Near",
            "cv_data": json.dumps([[1.5, 0, 0], [2, 0, 0]]), "degree": 1, "color": None,
        },
    ]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    monkeypatch.setattr(main_view.ControlMe, "_confirm", lambda self, *a, **k: True)

    widget._join_shapes(["left", "near"])

    assert "Left_Near" in widget._shape_labels


def test_join_sub_curves_welds_selected_curves_of_the_same_shape(controlme_factory):
    shapes = _sample_shapes() + [_touching_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    widget._join_sub_curves([("touching", 0), ("touching", 1)])

    curves = widget._presenter.get_shape_curves("touching")
    assert len(curves) == 2  # 3 curves -> 2 after welding the touching pair
    assert curves[0]["cv_positions"] == [[0, 0, 0], [1, 0, 0], [2, 0, 0]]
    assert curves[1]["cv_positions"] == [[5, 5, 5], [6, 6, 6]]  # untouched


def test_join_sub_curves_from_different_shapes_warns_and_changes_nothing(
    controlme_factory, monkeypatch
):
    shapes = _sample_shapes() + [_combined_shape(), _combined_shape_3()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    warned = []
    monkeypatch.setattr(
        main_view.QtWidgets.QMessageBox, "warning",
        staticmethod(lambda *a, **k: warned.append(a)),
    )

    widget._join_sub_curves([("combo", 0), ("combo3", 0)])

    assert warned
    assert len(widget._presenter.get_shape_curves("combo")) == 2
    assert len(widget._presenter.get_shape_curves("combo3")) == 3


def test_duplicate_shape_lands_next_to_its_source_not_at_the_end(controlme_factory):
    """Reported by hand: duplicating always appended at the end of a long
    library instead of next to the shape it came from. The database
    already orders a duplicate right after its source (see
    duplicate_shape in database/manager.py); the UI's granular add was
    what ignored that and always appended."""
    widget, _service, _settings = controlme_factory()
    # circle=0, arrow=1 -- duplicating circle must land at index 1,
    # pushing arrow to index 2, not append circle1 after arrow.
    widget.image_view.list_widget.setCurrentRow(0)
    widget.image_view.list_widget.item(0).setSelected(True)

    widget._duplicate_shape()

    def _key(widget_list, row):
        return widget_list.item(row).data(main_view.QtCore.Qt.UserRole)

    assert _key(widget.image_view.list_widget, 0) == "circle"
    assert _key(widget.image_view.list_widget, 1) == "circle1"
    assert _key(widget.image_view.list_widget, 2) == "arrow"

    assert _key(widget.outliner.list_widget, 0) == "circle"
    assert _key(widget.outliner.list_widget, 1) == "circle1"
    assert _key(widget.outliner.list_widget, 2) == "arrow"


def test_delete_shape_aborts_when_user_cancels(controlme_factory, monkeypatch):
    widget, service, _settings = controlme_factory()

    widget.image_view.list_widget.setCurrentRow(0)
    widget.image_view.list_widget.item(0).setSelected(True)
    monkeypatch.setattr(main_view.ControlMe, "_confirm", lambda self, *a, **k: False)

    widget._delete_shape()

    assert service.delete_calls == []
    assert widget.outliner.list_widget.count() == 2
    assert widget.image_view.list_widget.count() == 2


def test_delete_shape_removes_selected_items_when_confirmed(
    controlme_factory, monkeypatch
):
    widget, service, _settings = controlme_factory()

    widget.image_view.list_widget.setCurrentRow(0)
    widget.image_view.list_widget.item(0).setSelected(True)
    monkeypatch.setattr(main_view.ControlMe, "_confirm", lambda self, *a, **k: True)

    widget._delete_shape()

    assert service.delete_calls == ["circle"]
    assert "circle" not in widget._shape_labels
    assert widget.outliner.list_widget.count() == 1
    assert widget.image_view.list_widget.count() == 1


def test_set_color_and_reset_color_update_service_and_view(controlme_factory):
    widget, service, _settings = controlme_factory()

    widget.image_view.list_widget.setCurrentRow(1)
    widget.image_view.list_widget.item(1).setSelected(True)

    widget._set_color((0.1, 0.2, 0.3))
    assert service.color_calls[-1] == ("arrow", (0.1, 0.2, 0.3))
    assert decode_color(widget.image_view._shapes[1]["color"]) == (0.1, 0.2, 0.3)

    widget._reset_color()
    assert service.color_calls[-1] == ("arrow", None)
    assert widget.image_view._shapes[1]["color"] is None


def test_grid_color_picker_persists_even_with_no_selection(controlme_factory):
    """Reported live: right-clicking a shape's Color... in the grid while
    it wasn't the current selection visibly recolored its thumbnail
    (ImageView.update_shape_color does that locally, before the signal
    even fires) but the color never reached the database -- color_picked
    used to route through _set_color, which applies to _selected_keys()
    rather than the exact shape the menu was opened for. Dragging that
    shape into the viewport afterward silently re-fetched the OLD color
    from the DB. _on_grid_color_picked now applies directly to the
    emitted shape key, with no dependency on what else is selected."""
    widget, service, _settings = controlme_factory()
    widget.image_view.list_widget.clearSelection()
    widget.outliner.list_widget.clearSelection()

    widget.image_view.color_picked.emit("arrow", (0.4, 0.5, 0.6))

    assert service.color_calls[-1] == ("arrow", (0.4, 0.5, 0.6))
    assert decode_color(widget.image_view._shapes[1]["color"]) == (0.4, 0.5, 0.6)


def test_grid_color_picker_ignores_a_different_selection(controlme_factory):
    """Same bug, the mismatched-selection variant: picking Color... for
    one shape while a DIFFERENT one is selected must recolor only the
    shape the menu was actually opened for."""
    widget, service, _settings = controlme_factory()
    widget.image_view.list_widget.setCurrentRow(0)
    widget.image_view.list_widget.item(0).setSelected(True)  # "circle" selected

    widget.image_view.color_picked.emit("arrow", (0.7, 0.1, 0.9))

    assert service.color_calls[-1] == ("arrow", (0.7, 0.1, 0.9))
    assert decode_color(widget.image_view._shapes[1]["color"]) == (0.7, 0.1, 0.9)
    assert widget.image_view._shapes[0]["color"] is None  # "circle" untouched


def test_toolbar_reset_color_also_clears_an_already_expanded_groups_curves(
    controlme_factory,
):
    """The toolbar's whole-shape Reset Color already clears every curve's
    own color in the DB (see database/manager.py's update_shape_color),
    but _set_color/_reset_color used to only ever re-render the PARENT's
    own icon (image_view.update_shape_color) -- an already-expanded
    child row kept showing its old color until the next collapse/
    re-expand. _refresh_shape_display is what both now call instead."""
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget._toggle_sub_shapes(widget.image_view, "combo")
    row = widget.image_view._row_of_key("combo")
    assert decode_color(widget.image_view._shapes[row + 1]["color"]) == (1.0, 0.0, 0.0)
    assert decode_color(widget.image_view._shapes[row + 2]["color"]) == (0.0, 1.0, 0.0)

    widget.image_view.list_widget.setCurrentItem(widget.image_view.list_widget.item(row))
    widget.image_view.list_widget.item(row).setSelected(True)
    widget._reset_color()

    row = widget.image_view._row_of_key("combo")
    assert widget.image_view._shapes[row + 1]["color"] is None
    assert widget.image_view._shapes[row + 2]["color"] is None


def test_toolbar_reset_color_targets_a_selected_curve_row_not_the_whole_shape(
    controlme_factory,
):
    """Reported live: selecting a sub-shape row ("Shape 1" under a
    combined control) and hitting the toolbar's Reset Color did
    nothing at all -- _selected_keys() never sees a curve row (it
    carries no Qt.UserRole, by design), so _reset_color()'s old
    "no keys, nothing to do" guard silently swallowed the click.
    _current_curve_selection() is checked first now, ahead of the
    whole-shape path, so this targets exactly the selected curve."""
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget._toggle_sub_shapes(widget.outliner, "combo")
    row = widget.outliner._row_of_key("combo")
    curve_item = widget.outliner.list_widget.item(row + 1)  # first curve
    widget.outliner.list_widget.setCurrentItem(curve_item)
    curve_item.setSelected(True)

    widget._reset_color()

    curves = widget._presenter.get_shape_curves("combo")
    assert curves[0].get("color") is None
    assert curves[1].get("color") == (0.0, 1.0, 0.0)  # untouched


def test_selecting_a_shape_restores_its_previously_saved_preview_rotation(
    controlme_factory,
):
    """Reported live: re-selecting a shape should open the preview at
    whatever angle it was left at, not always reset to the default
    view."""
    shapes = _sample_shapes()
    shapes[0]["preview_pitch"] = 12.5
    shapes[0]["preview_yaw"] = -40.0
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    widget.image_view.list_widget.setCurrentRow(0)
    widget.image_view.list_widget.item(0).setSelected(True)
    widget._sync_outliner_from_image_selection()

    assert widget.outliner.preview._pitch == 12.5
    assert widget.outliner.preview._yaw == -40.0


def test_rotating_the_preview_persists_the_angle_on_the_selected_shape(
    controlme_factory,
):
    shapes = _sample_shapes()
    widget, service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget.image_view.list_widget.setCurrentRow(0)
    widget.image_view.list_widget.item(0).setSelected(True)
    widget._sync_outliner_from_image_selection()

    widget._on_preview_rotated(12.5, -40.0)

    assert service.shapes["circle"]["preview_pitch"] == 12.5
    assert service.shapes["circle"]["preview_yaw"] == -40.0


def test_dragging_the_preview_widget_persists_via_the_presenter(controlme_factory):
    """End-to-end: a real drag on the widget fires rotation_changed,
    which main_view.py's own connection persists onto whatever shape is
    currently selected."""
    shapes = _sample_shapes()
    widget, service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget.image_view.list_widget.setCurrentRow(0)
    widget.image_view.list_widget.item(0).setSelected(True)
    widget._sync_outliner_from_image_selection()

    widget.outliner.preview.rotation_changed.emit(12.5, -40.0)

    assert service.shapes["circle"]["preview_pitch"] == 12.5
    assert service.shapes["circle"]["preview_yaw"] == -40.0


def test_selecting_a_curve_row_keeps_the_preview_on_its_parent_shape(
    controlme_factory,
):
    """Reported live: selecting a sub-shape row cleared the rotatable
    preview instead of continuing to show the whole combined control --
    _mirror_selection() used source.selected_key() alone, which is None
    for a curve row (no Qt.UserRole, by design). It now falls back to
    _current_curve_selection()'s parent key."""
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget._toggle_sub_shapes(widget.outliner, "combo")
    row = widget.outliner._row_of_key("combo")
    curve_item = widget.outliner.list_widget.item(row + 1)  # first curve
    widget.outliner.list_widget.setCurrentItem(curve_item)
    curve_item.setSelected(True)

    widget._sync_image_from_outliner_selection()

    assert widget._current_key() == "combo"


def test_selecting_two_curve_rows_highlights_both_in_the_preview(
    controlme_factory,
):
    """Reported live: ctrl+click-selecting two sub-shape rows left only
    one highlighted in the rotatable preview instead of both -- the
    click path only ever read _current_curve_selection()'s single
    currentItem(), unlike hover which is inherently one-at-a-time."""
    shapes = _sample_shapes() + [_combined_shape_3()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget._toggle_sub_shapes(widget.outliner, "combo3")
    row = widget.outliner._row_of_key("combo3")
    first = widget.outliner.list_widget.item(row + 1)
    second = widget.outliner.list_widget.item(row + 2)
    widget.outliner.list_widget.setCurrentItem(second)
    first.setSelected(True)
    second.setSelected(True)

    widget._sync_image_from_outliner_selection()

    assert widget.outliner.preview._selected_indices == {0, 1}


def test_selecting_a_curve_row_in_grid_selects_its_parent_in_the_outliner(
    controlme_factory,
):
    """Reported live: selecting a sub-shape row in the grid left the
    outliner showing nothing selected at all (curve rows carry no
    Qt.UserRole, so _mirror_selection's keys/current_key came back
    empty) -- it should at least select the parent shape's own row,
    same as clicking the parent itself would.

    Checks _current_key() (what the rest of the app -- color swatch,
    preview, etc. -- actually reads), not outliner.selected_key() alone:
    _toggle_sub_shapes mirrors "combo" expanded into BOTH panels, so the
    later per-curve-row mirroring (see the next test) also matches the
    same curve row in the outliner and makes IT the current item there
    -- selected_key() alone would see that curve row's absent UserRole
    and report None, even though the parent row is still marked
    selected and _current_key()'s own curve-selection fallback still
    resolves correctly."""
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget._toggle_sub_shapes(widget.image_view, "combo")
    row = widget.image_view._row_of_key("combo")
    curve_item = widget.image_view.list_widget.item(row + 1)
    widget.image_view.list_widget.setCurrentItem(curve_item)
    curve_item.setSelected(True)

    widget._sync_outliner_from_image_selection()

    assert widget._current_key() == "combo"
    parent_row = widget.outliner._row_of_key("combo")
    assert widget.outliner.list_widget.item(parent_row).isSelected()


def test_selecting_a_curve_row_mirrors_the_same_curve_row_when_both_expanded(
    controlme_factory,
):
    """Reported live: mirroring a sub-shape row's selection only ever
    selected the PARENT shape's own row in the other panel, never the
    matching sub-shape row -- even when that shape's sub-shapes were
    already expanded there too ("selecciono en la lista se selecciona
    en la grid si los controles pero no las shapes")."""
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget._toggle_sub_shapes(widget.outliner, "combo")  # mirrors to image_view too
    row = widget.outliner._row_of_key("combo")
    curve_item = widget.outliner.list_widget.item(row + 1)  # Shape 1 (index 0)
    widget.outliner.list_widget.setCurrentItem(curve_item)
    curve_item.setSelected(True)

    widget._sync_image_from_outliner_selection()

    grid_row = widget.image_view._row_of_key("combo")
    grid_curve_item = widget.image_view.list_widget.item(grid_row + 1)
    assert grid_curve_item.isSelected()
    assert widget.image_view.list_widget.currentItem() is grid_curve_item


def test_double_click_replace_works_with_a_curve_row_selected(
    controlme_factory,
):
    """Same root cause as the two tests above: apply_requested (double-
    click → Replace Control) resolves the shape via _current_key(),
    which must not go blank just because a curve row is what's actually
    selected."""
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget._toggle_sub_shapes(widget.outliner, "combo")
    row = widget.outliner._row_of_key("combo")
    curve_item = widget.outliner.list_widget.item(row + 1)
    widget.outliner.list_widget.setCurrentItem(curve_item)
    curve_item.setSelected(True)

    calls = []
    widget._presenter.replace_control_shape = lambda shape, **kw: (
        calls.append(shape) or 1
    )

    widget._replace_control_in_viewport()

    assert calls
    assert calls[-1]["name"] == "combo"


def test_drop_single_shape_replaces_when_a_control_is_selected(controlme_factory):
    """Dragging one library shape onto the viewport while a control is
    already selected there should swap that control's shape (Replace
    Shape), not stack a second control on top of it."""
    widget, _service, _settings = controlme_factory(
        service=_FakeShapeService(_sample_shapes())
    )

    replace_calls = []
    create_calls = []
    widget._presenter.replace_control_shape = lambda shape, **kw: (
        replace_calls.append(shape) or 1  # 1 selected control replaced
    )
    widget._presenter.create_controls_from_drop = lambda shapes: (
        create_calls.append(shapes) or []
    )

    widget._create_control_from_drop("circle")

    assert [s["name"] for s in replace_calls] == ["circle"]
    assert not create_calls


def test_drop_single_shape_creates_when_nothing_is_selected(controlme_factory):
    """Same drop, but nothing selected in the viewport -- replace_control_shape
    is a no-op (returns 0) in that case, so it must fall back to creating a
    new control at the origin, same as before this feature existed."""
    widget, _service, _settings = controlme_factory(
        service=_FakeShapeService(_sample_shapes())
    )

    create_calls = []
    widget._presenter.replace_control_shape = lambda shape, **kw: 0  # nothing selected
    widget._presenter.create_controls_from_drop = lambda shapes: (
        create_calls.append(shapes) or []
    )

    widget._create_control_from_drop("circle")

    assert [s["name"] for s in create_calls[0]] == ["circle"]


def test_drop_multiple_shapes_always_creates(controlme_factory):
    """Several shapes dragged at once have no sane one-to-one mapping onto
    the current viewport selection, so they always create -- replace is
    only attempted for a single dragged shape."""
    widget, _service, _settings = controlme_factory(
        service=_FakeShapeService(_sample_shapes())
    )

    replace_calls = []
    create_calls = []
    widget._presenter.replace_control_shape = lambda shape, **kw: (
        replace_calls.append(shape) or 1
    )
    widget._presenter.create_controls_from_drop = lambda shapes: (
        create_calls.append(shapes) or []
    )

    widget._create_control_from_drop("circle\narrow")

    assert not replace_calls
    assert [s["name"] for s in create_calls[0]] == ["circle", "arrow"]


def test_curve_context_menu_right_click_carries_every_selected_curve_row(
    controlme_factory, monkeypatch
):
    """Reported live: selecting several sub-shape rows and using the
    right-click menu's Rename/Color/Reset Color only ever applied to the
    row the click landed on. _show_context_menu (base_shape_list.py) now
    gathers every selected curve row, not just the clicked one, before
    emitting curve_context_menu_requested."""
    shapes = _sample_shapes() + [_combined_shape_3()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget._toggle_sub_shapes(widget.outliner, "combo3")
    row = widget.outliner._row_of_key("combo3")
    first = widget.outliner.list_widget.item(row + 1)
    second = widget.outliner.list_widget.item(row + 2)
    first.setSelected(True)
    second.setSelected(True)
    widget.outliner.list_widget.setCurrentItem(second)
    # itemAt() needs real on-screen geometry to resolve a QPoint to a row,
    # which a never-shown test widget doesn't have -- stub it to hand back
    # the clicked row directly instead. context_menu.exec_ is stubbed too,
    # as a safety net matching test_views_ui.py's own convention: were the
    # clicked item ever misread as not-a-curve-row, this would otherwise
    # fall through to a real, test-blocking modal exec_.
    monkeypatch.setattr(widget.outliner.list_widget, "itemAt", lambda pos: second)
    monkeypatch.setattr(widget.outliner.context_menu, "exec_", lambda *a, **k: None)
    # main_view.py's own create_connections already wired this signal to
    # _open_curve_menu, which builds and .exec_()s a real ad-hoc QMenu --
    # a genuinely blocking modal call under the offscreen QPA platform,
    # with nothing able to click or Escape it closed. Stub the WHOLE
    # method, not QMenu.exec_ itself: PySide2/Shiboken's built-in
    # QMenu.exec_ is a C++ slot wrapper, and overriding it at the class
    # level (main_view.QtWidgets.QMenu.exec_ = ...) is silently a no-op
    # -- the real, blocking exec_ still runs regardless, hanging this
    # test (and the whole suite) forever. Confirmed with a standalone
    # repro: an INSTANCE-level override (menu.exec_ = ...) works fine,
    # but there is no pre-existing menu instance to patch here since
    # _open_curve_menu builds a fresh one each call.
    monkeypatch.setattr(widget, "_open_curve_menu", lambda curves, pos: None)

    received = []
    widget.outliner.curve_context_menu_requested.connect(
        lambda curves, pos: received.append(curves)
    )
    widget.outliner._show_context_menu(main_view.QtCore.QPoint(0, 0))

    assert received == [[("combo3", 0), ("combo3", 1)]]


def test_rename_sub_curves_numbers_each_selected_curve(controlme_factory):
    shapes = _sample_shapes() + [_combined_shape_3()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    monkeypatch_result = ("Base", True)
    import control_me.views.main_view as mv

    orig = mv.QtWidgets.QInputDialog.getText
    mv.QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: monkeypatch_result)
    try:
        widget._rename_sub_curves([("combo3", 0), ("combo3", 2)])
    finally:
        mv.QtWidgets.QInputDialog.getText = orig

    curves = widget._presenter.get_shape_curves("combo3")
    assert curves[0]["name"] == "Base 1"
    assert curves[2]["name"] == "Base 2"
    assert curves[1].get("name") is None  # untouched -- not in the selection


def test_pick_sub_curve_color_applies_to_every_selected_curve(controlme_factory):
    shapes = _sample_shapes() + [_combined_shape_3()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    import control_me.views.main_view as mv

    class _FakeDialog:
        def __init__(self, initial_rgb=None, parent=None):
            pass

        def exec_(self):
            return mv.QtWidgets.QDialog.Accepted

        def result_rgb(self):
            return (0.5, 0.5, 0.5)

    import control_me.views.widgets as widgets_module

    orig = widgets_module._CompactColorDialog
    widgets_module._CompactColorDialog = _FakeDialog
    try:
        widget._pick_sub_curve_color([("combo3", 0), ("combo3", 2)])
    finally:
        widgets_module._CompactColorDialog = orig

    curves = widget._presenter.get_shape_curves("combo3")
    assert curves[0]["color"] == (0.5, 0.5, 0.5)
    assert curves[2]["color"] == (0.5, 0.5, 0.5)
    assert curves[1]["color"] == (0.0, 1.0, 0.0)  # untouched


def test_reset_sub_curve_color_applies_to_every_selected_curve(controlme_factory):
    shapes = _sample_shapes() + [_combined_shape_3()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    widget._reset_sub_curve_color([("combo3", 0), ("combo3", 2)])

    curves = widget._presenter.get_shape_curves("combo3")
    assert curves[0].get("color") is None
    assert curves[2].get("color") is None
    assert curves[1]["color"] == (0.0, 1.0, 0.0)  # untouched


def test_remove_sub_curves_removes_every_selected_curve(controlme_factory, monkeypatch):
    shapes = _sample_shapes() + [_combined_shape_3()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    import control_me.views.main_view as mv

    monkeypatch.setattr(mv.ControlMe, "_confirm", lambda self, *a, **k: True)

    widget._remove_sub_curves([("combo3", 0), ("combo3", 2)])

    curves = widget._presenter.get_shape_curves("combo3")
    assert len(curves) == 1
    assert curves[0]["color"] == (0.0, 1.0, 0.0)  # the untouched middle curve


def test_remove_sub_curves_refuses_to_remove_the_last_curve_and_collapses_it(
    controlme_factory, monkeypatch
):
    """Removing all-but-one of a shape's curves in one multi-select batch
    must stop at 1 remaining curve (never 0) -- the presenter/db layer
    already refuses the last one; this also checks the view collapses the
    now-single-curve shape and drops its Sub-shapes arrow, since
    mark_combined() is otherwise only recomputed on a full reload."""
    shapes = _sample_shapes() + [_combined_shape()]  # only 2 curves
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    import control_me.views.main_view as mv

    monkeypatch.setattr(mv.ControlMe, "_confirm", lambda self, *a, **k: True)
    widget._toggle_sub_shapes(widget.outliner, "combo")
    assert widget.outliner.is_expanded("combo")

    widget._remove_sub_curves([("combo", 0), ("combo", 1)])

    curves = widget._presenter.get_shape_curves("combo")
    assert len(curves) == 1
    assert "combo" not in widget.outliner.combined_keys()
    assert not widget.outliner.is_expanded("combo")


def test_expand_all_sub_shapes_expands_every_combined_control_in_both_panels(
    controlme_factory,
):
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    widget._expand_all_sub_shapes()

    assert widget.outliner.is_expanded("combo")
    assert widget.image_view.is_expanded("combo")


def test_collapse_all_sub_shapes_collapses_every_combined_control(
    controlme_factory,
):
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget._expand_all_sub_shapes()

    widget._collapse_all_sub_shapes()

    assert not widget.outliner.is_expanded("combo")
    assert not widget.image_view.is_expanded("combo")


def test_toggle_sub_shapes_refuses_a_shape_with_too_many_curves(
    controlme_factory, monkeypatch
):
    """Reported live: a shape saved with 5430 curves (almost certainly
    an accidental dense-mesh capture) made expanding it -- and Expand
    All -- painfully slow, nearly all of it rendering rows nobody could
    usefully browse one at a time. Past MAX_INLINE_SUBSHAPES, expand is
    refused with an explanation instead of building thousands of rows."""
    shapes = _sample_shapes() + [_huge_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    warned = []
    monkeypatch.setattr(
        main_view.QtWidgets.QMessageBox, "information",
        staticmethod(lambda *a, **k: warned.append(a)),
    )

    widget._toggle_sub_shapes(widget.outliner, "huge")

    assert not widget.outliner.is_expanded("huge")
    assert not widget.image_view.is_expanded("huge")
    assert len(warned) == 1


def test_expand_all_skips_a_shape_over_the_limit_but_expands_the_rest(
    controlme_factory, monkeypatch
):
    shapes = _sample_shapes() + [_combined_shape(), _huge_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    warned = []
    monkeypatch.setattr(
        main_view.QtWidgets.QMessageBox, "information",
        staticmethod(lambda *a, **k: warned.append(a)),
    )

    widget._expand_all_sub_shapes()

    assert widget.outliner.is_expanded("combo")
    assert widget.image_view.is_expanded("combo")
    assert not widget.outliner.is_expanded("huge")
    assert not widget.image_view.is_expanded("huge")
    assert len(warned) == 1


def test_normal_sized_shape_still_expands_under_the_limit(controlme_factory):
    """Confirms the cap doesn't affect the ordinary case -- a shape
    right at the limit still expands inline exactly as before."""
    shapes = _sample_shapes() + [_huge_combined_shape("at_limit", n=main_view.MAX_INLINE_SUBSHAPES)]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    widget._toggle_sub_shapes(widget.outliner, "at_limit")

    assert widget.outliner.is_expanded("at_limit")
    assert widget.image_view.is_expanded("at_limit")


def test_create_control_from_selection_warns_on_invalid_selection(
    controlme_factory, monkeypatch
):
    widget, _service, _settings = controlme_factory()

    captured = []
    monkeypatch.setattr(
        "control_me.maya.control_creation.resolve_control_selection",
        lambda: ControlSelection(
            kind="invalid", curve_transforms=[], edges=[], error="pick something"
        ),
    )
    monkeypatch.setattr(
        main_view.QtWidgets.QMessageBox,
        "warning",
        lambda *args, **kwargs: captured.append(args),
    )

    widget._create_control_from_selection()

    assert captured == [(widget, "No Valid Selection", "pick something")]


def test_create_control_from_selection_saves_shape_and_updates_ui(
    controlme_factory, monkeypatch
):
    widget, service, _settings = controlme_factory()

    monkeypatch.setattr(
        "control_me.maya.control_creation.resolve_control_selection",
        lambda: ControlSelection(
            kind="curves", curve_transforms=["curve_ctrl"], edges=[]
        ),
    )
    monkeypatch.setattr(
        main_view.QtWidgets.QInputDialog,
        "getText",
        lambda *args, **kwargs: ("My Control", True),
    )
    monkeypatch.setattr(
        "control_me.maya.control_creation.create_shapes_from_selection",
        lambda selection: ControlCreationResult(
            ok=True,
            shapes_data=[
                {"cv_positions": [[0, 0, 0], [1, 0, 0]], "degree": 1, "knots": None}
            ],
        ),
    )

    widget._create_control_from_selection()

    assert service.save_calls[-1]["name"] == "my_control"
    assert service.save_calls[-1]["label"] == "My Control"
    assert "my_control" in widget._shape_labels
    assert widget.outliner.list_widget.count() == 3
    assert widget.image_view.list_widget.count() == 3
    # The new shape lands at the end of a pre-populated library -- selecting
    # it (not just inserting it) is what a viewer actually sees, since a
    # QListWidget scrolls to follow its current item.
    assert widget.outliner.list_widget.currentItem().data(main_view.QtCore.Qt.UserRole) == "my_control"
    assert widget.image_view.list_widget.currentItem().data(main_view.QtCore.Qt.UserRole) == "my_control"


def test_create_control_from_selection_marks_a_multi_shape_result_as_combined(
    controlme_factory, monkeypatch
):
    """A selected transform with 2+ curve shapes is captured correctly
    (create_shapes_from_selection already returns every one of them) --
    the bug was that the freshly inserted row never got told it's
    expandable. _insert_shape_ui alone doesn't call mark_combined; only
    a full _load_shapes did, so the new row looked like a plain single-
    curve shape until the next app restart."""
    widget, service, _settings = controlme_factory()

    monkeypatch.setattr(
        "control_me.maya.control_creation.resolve_control_selection",
        lambda: ControlSelection(
            kind="curves", curve_transforms=["curve_ctrl"], edges=[]
        ),
    )
    monkeypatch.setattr(
        main_view.QtWidgets.QInputDialog,
        "getText",
        lambda *args, **kwargs: ("Multi Shape", True),
    )
    monkeypatch.setattr(
        "control_me.maya.control_creation.create_shapes_from_selection",
        lambda selection: ControlCreationResult(
            ok=True,
            shapes_data=[
                {"cv_positions": [[0, 0, 0], [1, 0, 0]], "degree": 1, "knots": None},
                {"cv_positions": [[0, 1, 0], [1, 1, 0]], "degree": 1, "knots": None},
            ],
        ),
    )

    widget._create_control_from_selection()

    assert "multi_shape" in widget.outliner.combined_keys()
    assert "multi_shape" in widget.image_view.combined_keys()


def test_create_from_selection_warns_before_a_huge_capture_and_cancels_on_no(
    controlme_factory, monkeypatch
):
    """Reported live: selecting far more mesh geometry than intended (a
    dense mesh instead of an edge loop) saved a shape with 5430 curves
    to the library, almost certainly by accident, with nothing warning
    beforehand. Past MAX_INLINE_SUBSHAPES curves/edges in the
    selection, a confirmation is asked BEFORE the name prompt even
    shows; declining must create nothing at all."""
    widget, service, _settings = controlme_factory()
    many = [f"curve_ctrl{i}" for i in range(main_view.MAX_INLINE_SUBSHAPES + 1)]

    monkeypatch.setattr(
        "control_me.maya.control_creation.resolve_control_selection",
        lambda: ControlSelection(kind="curves", curve_transforms=many, edges=[]),
    )
    asked = []
    monkeypatch.setattr(
        main_view.ControlMe, "_confirm",
        lambda self, *a, **k: (asked.append(a) or False),
    )
    name_prompted = []
    monkeypatch.setattr(
        main_view.QtWidgets.QInputDialog, "getText",
        lambda *a, **k: (name_prompted.append(1) or ("my_control", True)),
    )

    widget._create_control_from_selection()

    assert len(asked) == 1
    assert name_prompted == []  # never got that far
    assert service.save_calls == []


def test_create_from_selection_proceeds_past_the_warning_on_yes(
    controlme_factory, monkeypatch
):
    widget, service, _settings = controlme_factory()
    many = [f"curve_ctrl{i}" for i in range(main_view.MAX_INLINE_SUBSHAPES + 1)]

    monkeypatch.setattr(
        "control_me.maya.control_creation.resolve_control_selection",
        lambda: ControlSelection(kind="curves", curve_transforms=many, edges=[]),
    )
    monkeypatch.setattr(main_view.ControlMe, "_confirm", lambda self, *a, **k: True)
    monkeypatch.setattr(
        main_view.QtWidgets.QInputDialog, "getText",
        lambda *a, **k: ("Big One", True),
    )
    monkeypatch.setattr(
        "control_me.maya.control_creation.create_shapes_from_selection",
        lambda selection: ControlCreationResult(
            ok=True,
            shapes_data=[
                {"cv_positions": [[0, 0, 0], [1, 0, 0]], "degree": 1, "knots": None}
            ],
        ),
    )

    widget._create_control_from_selection()

    assert service.save_calls[-1]["name"] == "big_one"


def test_create_from_selection_under_the_limit_never_asks(
    controlme_factory, monkeypatch
):
    """The ordinary case (a normal edge loop / a couple of curves) must
    never see the confirmation at all."""
    widget, _service, _settings = controlme_factory()

    monkeypatch.setattr(
        "control_me.maya.control_creation.resolve_control_selection",
        lambda: ControlSelection(kind="curves", curve_transforms=["c1"], edges=[]),
    )
    monkeypatch.setattr(
        main_view.QtWidgets.QInputDialog, "getText",
        lambda *a, **k: ("", False),  # cancel the name prompt -- just checking we got there
    )
    asked = []
    monkeypatch.setattr(
        main_view.ControlMe, "_confirm",
        lambda self, *a, **k: (asked.append(a) or True),
    )

    widget._create_control_from_selection()

    assert asked == []


def test_duplicating_a_combined_shape_marks_the_copy_as_combined_too(
    controlme_factory,
):
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget.outliner.list_widget.setCurrentItem(
        widget.outliner.list_widget.item(widget.outliner._row_of_key("combo"))
    )
    widget.outliner.list_widget.currentItem().setSelected(True)

    widget._duplicate_shape()

    new_keys = widget.outliner.combined_keys() - {"combo"}
    assert len(new_keys) == 1


def test_save_and_restore_settings_round_trip(controlme_factory):
    settings = _FakeSettings()

    widget, _service, _settings = controlme_factory(settings=settings)
    widget.image_view.size_slider.setValue(3)
    widget.move_axis_btns["x"].setChecked(False)
    widget.move_axis_btns["z"].setChecked(True)
    widget._save_settings()
    widget.close()

    restored, _service2, _settings2 = controlme_factory(settings=settings)

    assert restored.image_view.size_slider.value() == 3
    assert restored._checked_move_axes() == "z"


@pytest.mark.parametrize("key,raw", [
    ("thumb_size", "abc"),
    ("scale_multiplier", "abc"),
    ("move_multiplier", "nan"),
    ("rotate_multiplier", "inf"),
    ("max_inline_subshapes", "1.5"),
    ("geometry", "not a QByteArray"),
    ("splitter", 42),
])
def test_an_unreadable_setting_does_not_stop_the_panel_opening(
    controlme_factory, key, raw
):
    """Found by the architecture audit: one preference that would not
    convert (a crash mid-write, a hand edit, another version) raised out
    of __init__, and the panel would not open at all."""
    settings = _FakeSettings()
    settings.setValue(key, raw)

    widget, _service, _settings = controlme_factory(settings=settings)

    assert widget._settings_restored
    dlg = widget.settings_dialog  # every other key is missing -> defaults
    assert dlg.scale_multiplier_spin.value() == 1.0
    assert dlg.move_multiplier_spin.value() == 3.0
    assert dlg.rotate_multiplier_spin.value() == 1.0
    assert widget._presenter.move_units_per_span == 3.0


def test_every_simple_setting_round_trips(controlme_factory):
    """Restore and save walk the same table, so whatever one writes the
    other reads back."""
    settings = _FakeSettings()
    widget, _service, _settings = controlme_factory(settings=settings)
    dlg = widget.settings_dialog
    widget.replace_name_cb.setChecked(not widget.replace_name_cb.isChecked())
    widget.rotate_center_cb.setChecked(not widget.rotate_center_cb.isChecked())
    dlg.mirror_left_token_edit.setText("Lf_")
    dlg.scale_multiplier_spin.setValue(2.5)
    dlg.max_inline_subshapes_spin.setValue(120)
    expected = {
        key: (w.isChecked() if kind == "bool" else
              w.text() if kind == "text" else w.value())
        for key, w, kind, _d in widget._simple_settings()
    }
    widget._save_settings()
    widget.close()

    restored, _service2, _settings2 = controlme_factory(settings=settings)

    actual = {
        key: (w.isChecked() if kind == "bool" else
              w.text() if kind == "text" else w.value())
        for key, w, kind, _d in restored._simple_settings()
    }
    assert actual == expected
    assert restored._presenter.scale_multiplier == 2.5
    assert restored._presenter.max_inline_subshapes == 120


def test_restore_brings_back_a_multi_axis_move_selection(controlme_factory):
    """A combination has to survive a restart, not collapse to one axis —
    the saved value is a string like "xz" now, not a single letter."""
    settings = _FakeSettings()

    widget, _service, _settings = controlme_factory(settings=settings)
    widget.move_axis_btns["z"].setChecked(True)  # X already on -> "xz"
    widget._save_settings()
    widget.close()

    restored, _service2, _settings2 = controlme_factory(settings=settings)

    assert restored._checked_move_axes() == "xz"


def test_restore_accepts_a_single_axis_saved_by_an_older_build(controlme_factory):
    """Preferences written before multi-axis existed used the "move_axis"
    key with one letter. Those must still restore rather than being
    ignored, which would silently reset the picker on upgrade."""
    settings = _FakeSettings()
    settings.setValue("move_axis", "y")

    restored, _service, _settings = controlme_factory(settings=settings)

    assert restored._checked_move_axes() == "y"


def test_max_inline_subshapes_round_trips_through_settings(controlme_factory):
    """Requested live: the 50-curve inline-expand limit should be
    raisable in Settings, at the user's own risk, and remembered."""
    settings = _FakeSettings()

    widget, _service, _settings = controlme_factory(settings=settings)
    widget.settings_dialog.max_inline_subshapes_spin.setValue(500)

    assert widget._presenter.max_inline_subshapes == 500
    widget.close()

    restored, _service2, _settings2 = controlme_factory(settings=settings)

    assert restored.settings_dialog.max_inline_subshapes_spin.value() == 500
    assert restored._presenter.max_inline_subshapes == 500


def test_rotate_multiplier_round_trips_and_sets_the_slider_travel(controlme_factory):
    """Settings > Multipliers > Rotate: 2x makes a full slider drag a full
    turn, is remembered, and the spinbox shows the angle actually applied."""
    settings = _FakeSettings()

    widget, _service, _settings = controlme_factory(settings=settings)
    assert widget._presenter.rotate_degrees_per_span == 180.0  # 1x by default
    widget.settings_dialog.rotate_multiplier_spin.setValue(2.0)

    assert widget._presenter.rotate_degrees_per_span == 360.0
    widget._sync_rotate_spin_to_slider(50)  # half a drag at 2x
    assert widget.rotate_spin.value() == pytest.approx(180.0)
    widget.close()

    restored, _service2, _settings2 = controlme_factory(settings=settings)
    assert restored.settings_dialog.rotate_multiplier_spin.value() == 2.0
    assert restored._presenter.rotate_degrees_per_span == 360.0


def test_raising_the_limit_lets_a_bigger_shape_expand_inline(
    controlme_factory, monkeypatch
):
    over_default = main_view.MAX_INLINE_SUBSHAPES + 1
    shapes = _sample_shapes() + [_huge_combined_shape("big_one", n=over_default)]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    warned = []
    monkeypatch.setattr(
        main_view.QtWidgets.QMessageBox, "information",
        staticmethod(lambda *a, **k: warned.append(a)),
    )

    widget._toggle_sub_shapes(widget.outliner, "big_one")
    assert warned  # refused at the default 50 limit
    assert not widget.outliner.is_expanded("big_one")

    widget.settings_dialog.max_inline_subshapes_spin.setValue(over_default)
    widget._toggle_sub_shapes(widget.outliner, "big_one")

    assert widget.outliner.is_expanded("big_one")


# ---------------------------------------------------------------------------
# Move row
# ---------------------------------------------------------------------------

def test_move_axis_picker_allows_several_at_once(controlme_factory):
    """Any combination, exactly like the scale row above it.

    These were exclusive at first, so that a nudge could not go diagonal
    by accident. Two pickers that look identical but answer clicks
    differently was the worse surprise, so both behave the same now.
    """
    widget, _service, _settings = controlme_factory()

    assert widget._checked_move_axes() == "x"

    widget.move_axis_btns["z"].setChecked(True)

    # Picking Z must NOT release X — that release is what used to happen.
    assert widget.move_axis_btns["x"].isChecked()
    assert widget.move_axis_btns["z"].isChecked()
    assert widget._checked_move_axes() == "xz"

    widget.move_axis_btns["y"].setChecked(True)
    assert widget._checked_move_axes() == "xyz"


def test_move_axes_can_be_emptied(controlme_factory):
    """Unticking everything has to mean "move nothing", not fall back to
    an axis the user just turned off — same shape the scale row has."""
    widget, _service, _settings = controlme_factory()

    widget.move_axis_btns["x"].setChecked(False)

    assert widget._checked_move_axes() == ""


def test_move_slider_drag_drives_the_presenter(controlme_factory, monkeypatch):
    """Press opens the session, movement applies, release closes it."""
    widget, _service, _settings = controlme_factory()
    calls: list[tuple] = []
    monkeypatch.setattr(
        widget._presenter, "move_drag_start",
        lambda value, axes="x": calls.append(("start", value, axes)),
    )
    monkeypatch.setattr(
        widget._presenter, "move_drag_apply",
        lambda value: calls.append(("apply", value)),
    )
    monkeypatch.setattr(
        widget._presenter, "move_drag_end", lambda: calls.append(("end",))
    )

    widget.move_axis_btns["x"].setChecked(False)
    widget.move_axis_btns["z"].setChecked(True)
    widget.move_slider.setValue(40)
    widget._move_slider_pressed()
    widget._move_slider_changed(60)
    widget._move_slider_released()

    assert ("start", 40, "z") in calls
    assert ("apply", 60) in calls
    assert calls[-1] == ("end",)


def test_move_reset_uses_every_picked_axis(controlme_factory, monkeypatch):
    """Reset has to undo what the move actually touched — if a drag moved
    X and Y, resetting only one of them leaves the shape half-moved."""
    widget, _service, _settings = controlme_factory()
    reset_calls: list[str] = []
    monkeypatch.setattr(
        widget._presenter, "move_reset", lambda axes="x": reset_calls.append(axes)
    )

    widget.move_axis_btns["y"].setChecked(True)  # X is already on
    widget._move_reset()

    assert reset_calls == ["xy"]


def test_changing_axis_recentres_the_slider(controlme_factory):
    """The handle means "this far along the current axis".

    Carrying its position over to a different axis would show an offset
    that was never applied there.
    """
    widget, _service, _settings = controlme_factory()
    widget.move_slider.setValue(80)

    widget.move_axis_btns["y"].setChecked(True)
    settle(lambda: widget.move_slider.value() == 0)

    assert widget.move_slider.value() == 0


def test_move_slider_disables_when_every_axis_is_off(controlme_factory):
    """With no axis ticked, a Move drag has nothing left to touch.

    The slider used to stay live and silently do nothing; it now disables
    itself instead, so the UI doesn't look like a drag would do something
    it actually can't.
    """
    widget, _service, _settings = controlme_factory()
    assert widget.move_slider.isEnabled()  # X ticked by default

    widget.move_axis_btns["x"].setChecked(False)
    assert not widget.move_slider.isEnabled()

    widget.move_axis_btns["y"].setChecked(True)
    assert widget.move_slider.isEnabled()


def test_scale_slider_disables_when_every_axis_is_off(controlme_factory):
    """Same rule as Move, for Scale's independent X/Y/Z gates."""
    widget, _service, _settings = controlme_factory()
    assert widget.scale_slider.isEnabled()  # all three ticked by default

    for ax in ("x", "y", "z"):
        widget.scale_axis_cbs[ax].setChecked(False)
    assert not widget.scale_slider.isEnabled()

    widget.scale_axis_cbs["y"].setChecked(True)
    assert widget.scale_slider.isEnabled()


def test_rotate_scale_move_disable_when_the_scene_selection_has_no_curves(
    controlme_factory,
):
    """Reported live: Rotate/Scale/Move/Center-on-pivot used to quietly
    do nothing at all with no valid Maya selection -- not even a log
    line the user would see. They now grey out instead, the same way
    the axis-gated sliders already did."""
    widget, _service, _settings = controlme_factory()
    gated = [
        widget.rot_x_btn, widget.rot_y_btn, widget.rot_z_btn,
        widget.scale_spin, widget.scale_reset_btn,
        widget.move_spin, widget.move_reset_btn,
        widget.center_on_pivot_btn, widget.center_pivot_on_shape_btn,
    ]
    assert all(w.isEnabled() for w in gated)
    assert widget.scale_slider.isEnabled()
    assert widget.move_slider.isEnabled()

    widget._presenter.scene_selection_has_curves = lambda: False
    widget._on_scene_selection_changed()

    assert not any(w.isEnabled() for w in gated)
    assert not widget.scale_slider.isEnabled()
    assert not widget.move_slider.isEnabled()

    widget._presenter.scene_selection_has_curves = lambda: True
    widget._on_scene_selection_changed()

    assert all(w.isEnabled() for w in gated)
    assert widget.scale_slider.isEnabled()
    assert widget.move_slider.isEnabled()


def test_scene_selection_gate_combines_with_the_axis_gate(controlme_factory):
    """The slider needs BOTH a ticked axis AND a curve to act on -- either
    one missing on its own has to be enough to disable it."""
    widget, _service, _settings = controlme_factory()

    widget._presenter.scene_selection_has_curves = lambda: False
    widget._on_scene_selection_changed()
    assert not widget.move_slider.isEnabled()  # no curves, X still ticked

    widget._presenter.scene_selection_has_curves = lambda: True
    widget._on_scene_selection_changed()
    assert widget.move_slider.isEnabled()  # curves back, X still ticked

    widget.move_axis_btns["x"].setChecked(False)
    assert not widget.move_slider.isEnabled()  # curves present, but no axis ticked


def test_close_ends_an_active_move_drag(controlme_factory, monkeypatch):
    """A drag interrupted by the panel closing must still close its chunk.

    The undo chunk opens on sliderPressed and closes on sliderReleased; if
    the panel is torn down in between, that release never arrives and the
    chunk would outlive the window, breaking Ctrl+Z for the rest of the
    Maya session.
    """
    widget, _service, _settings = controlme_factory()
    ended: list[str] = []
    monkeypatch.setattr(
        widget._presenter, "move_drag_end", lambda: ended.append("move")
    )
    monkeypatch.setattr(
        widget._presenter, "scale_drag_end", lambda: ended.append("scale")
    )

    widget.close()

    assert "move" in ended
    assert "scale" in ended


def test_selection_change_recentres_both_bars(controlme_factory):
    """Unconditional: both handles read against the OLD selection.

    Scale's handle means "this much bigger than when you selected them"
    and Move's means "this far from where the CVs were" — both are
    statements about controls the user has just left, so carrying either
    over to a new selection would display an edit that was never applied
    to it. This used to be a Settings checkbox; its OFF state only ever
    produced that wrong reading, so there is no toggle to honour now.
    """
    widget, _service, _settings = controlme_factory()
    widget.scale_slider.setValue(60)
    widget.move_slider.setValue(-40)

    widget._on_scene_selection_changed()
    settle(lambda: widget.scale_slider.value() == 0 and widget.move_slider.value() == 0)

    assert widget.scale_slider.value() == 0
    assert widget.move_slider.value() == 0


def test_releasing_at_an_end_restarts_the_travel(controlme_factory):
    """Unconditional: the applied edit is kept, the handle starts over.

    This is what removes the ceiling — the factor already applied stays,
    and the next drag multiplies on top of it, so scaling isn't capped by
    the width of the widget. A release short of an end must leave the
    handle alone, since that position is still a live reading.
    """
    widget, _service, _settings = controlme_factory()

    widget.scale_slider.setValue(main_view.SLIDER_SPAN)
    widget._scale_slider_released()
    widget.move_slider.setValue(-main_view.SLIDER_SPAN)
    widget._move_slider_released()
    settle(lambda: widget.scale_slider.value() == 0 and widget.move_slider.value() == 0)

    assert widget.scale_slider.value() == 0
    assert widget.move_slider.value() == 0

    widget.scale_slider.setValue(main_view.SLIDER_SPAN - 1)
    widget._scale_slider_released()

    assert widget.scale_slider.value() == main_view.SLIDER_SPAN - 1


def test_replace_options_sit_in_the_library_toolbar(controlme_factory):
    """The two replace options live in the top toolbar's Library group now.

    They used to hang off a "Replace options" disclosure button next to
    the Replace Control toolbar button -- one click away, but nothing on
    the visible toolbar hinted they existed. Then they moved to the image
    grid's own toolbar, beside the thumbnail-size slider. Now, with the
    Replace Control button itself removed (double-click and the context
    menu already trigger the same replace), they've folded into the
    Library group instead, alongside Duplicate/Remove. Icon-only, checkable
    toolButtons -- their checked state (a solid accent fill; see
    controlme.qss) is what carries the on/off cue that a text label used to.
    """
    widget, _service, _settings = controlme_factory()

    row = laid_out(widget.tool_groups["replace"].container)

    # The two share a tight sub-row (replace_btns_row) rather than sitting
    # as direct members of the group -- see its own test below for the
    # spacing. They're still the exact same widgets everything else
    # (settings, the presenter call, the icon watcher) reads. The sub-row
    # lives in its own "Replace" chevron group, not inside Library.
    assert widget.replace_name_cb.parent() is widget.replace_btns_row
    assert widget.replace_color_cb.parent() is widget.replace_btns_row
    assert widget.replace_btns_row in row
    assert widget.replace_btns_row not in laid_out(
        widget.tool_groups["library"].container)
    assert widget.replace_name_cb.isCheckable()
    assert widget.replace_color_cb.isCheckable()
    assert widget.replace_color_cb.isChecked()
    assert not widget.replace_name_cb.text()
    assert not widget.replace_color_cb.text()

    # The group's own "Replace:" caption sits just ahead of the two.
    group = widget.tool_groups["replace"]
    assert group.label in row
    assert row.index(group.label) < row.index(widget.replace_btns_row)
    assert group.label.text() == "Replace:"

    # Distinct drawn icons, not the old near-identical PNG pair -- a blank
    # icon here would mean the drawing code silently produced nothing.
    assert not widget.replace_name_cb.icon().isNull()
    assert not widget.replace_color_cb.icon().isNull()
    assert (
        widget.replace_name_cb.icon().pixmap(16, 16).toImage()
        != widget.replace_color_cb.icon().pixmap(16, 16).toImage()
    )

    # The image grid no longer has a toolbar of its own: its only occupant,
    # the thumbnail-size slider, sits in the main toolbar row instead.
    assert not hasattr(widget.image_view, "toolbar_layout")


def test_replace_btns_sit_almost_flush_against_each_other(controlme_factory):
    """Replace name/color are butted together, not spaced like the rest.

    They read as one two-state control (what to overwrite when replacing),
    not two unrelated actions, so the gap between them should read as
    near-zero -- unlike the normal spacing Library gives its other
    members (Duplicate/Remove/Combine).
    """
    widget, _service, _settings = controlme_factory()

    layout = widget.replace_btns_row.layout()
    assert layout.spacing() <= 1
    margins = layout.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (0, 0, 0, 0)


def test_replace_ctrl_btn_removed_from_the_control_group(controlme_factory):
    """Replace Control has no dedicated toolbar button any more.

    Double-click and the context menu's "Replace Control" entry already
    trigger the same action (_replace_control_in_viewport), so the button
    was a third, redundant way to do it -- removed rather than kept
    alongside those two.
    """
    widget, _service, _settings = controlme_factory()

    assert not hasattr(widget, "replace_ctrl_btn")
    assert not hasattr(widget, "replace_options_btn")
    assert not hasattr(widget, "replace_cluster")


def test_create_btn_is_standalone_with_no_chevron_group(controlme_factory):
    """Create sits directly in the toolbar row now, not inside a group.

    Its old "Control" chevron group existed to fold Create and Replace
    Control away together; once Replace Control was removed (see the test
    above), that group held one button alone -- a chevron whose only job
    was collapsing something already smaller than the chevron itself, so
    it's gone rather than kept for one lonely button. Create keeps a
    text label ("Create" -- shortened from "Create from Selection" so
    the button shrinks to fit it instead of standing out as oversized
    beside the icon-only buttons around it; the full description lives
    in its tooltip) and ordinary (non-flat) QPushButton chrome, plus its
    own accent-bordered, more-rounded style (QPushButton#createSelectionBtn
    in controlme.qss) so it reads as its own distinct primary action,
    not just another icon-only toolButton blending into Library/Color's
    rows.
    """
    widget, _service, _settings = controlme_factory()

    assert "control" not in widget.tool_groups
    row = laid_out(widget.toolbar_scroll.widget())
    assert widget.create_ctrl_btn in row
    assert widget.create_ctrl_btn.text() == "Create"
    assert widget.create_ctrl_btn.objectName() == "createSelectionBtn"
    assert widget.create_ctrl_btn.property("toolButton") is not True
    assert widget.create_ctrl_btn.isFlat() is False


def test_replace_options_are_still_the_same_checkboxes(controlme_factory):
    """Moving them into the library toolbar must not fork the state.

    The replace call, QSettings and the icon watcher all keep reading
    these same two QCheckBox instances regardless of which layout they
    are parented into.
    """
    widget, _service, _settings = controlme_factory()

    widget.replace_name_cb.setChecked(True)
    widget.replace_color_cb.setChecked(False)

    assert widget.replace_name_cb.isChecked() is True
    assert widget.replace_color_cb.isChecked() is False


# ---------------------------------------------------------------------------
# Sub-shapes expand/collapse -- kept in sync between outliner and grid
# ---------------------------------------------------------------------------

def test_expanding_in_the_outliner_mirrors_to_the_grid(controlme_factory):
    """The whole point of syncing expand state between the two panels --
    a shape expanded from one must show expanded in the other too, not
    just the one that was actually clicked."""
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    widget._toggle_sub_shapes(widget.outliner, "combo")

    assert widget.outliner.is_expanded("combo")
    assert widget.image_view.is_expanded("combo")


def test_expanding_in_the_grid_mirrors_to_the_outliner(controlme_factory):
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))

    widget._toggle_sub_shapes(widget.image_view, "combo")

    assert widget.image_view.is_expanded("combo")
    assert widget.outliner.is_expanded("combo")


def test_collapsing_in_either_panel_mirrors_to_the_other(controlme_factory):
    shapes = _sample_shapes() + [_combined_shape()]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget._toggle_sub_shapes(widget.outliner, "combo")
    assert widget.image_view.is_expanded("combo")

    widget._toggle_sub_shapes(widget.image_view, "combo")  # now it's expanded -> collapse

    assert not widget.image_view.is_expanded("combo")
    assert not widget.outliner.is_expanded("combo")


def test_rotate_axes_combine_untick_and_survive_a_restart(controlme_factory):
    """Requested live: Rotate's X/Y/Z combine like Scale's and Move's, can
    all be unticked (greying the slider out), and come back after a restart."""
    settings = _FakeSettings()
    widget, _service, _settings = controlme_factory(settings=settings)
    assert widget._checked_rotate_axes() == "y"

    widget.rotate_axis_btns["z"].setChecked(True)
    assert widget._checked_rotate_axes() == "yz"
    widget.rotate_axis_btns["y"].setChecked(False)
    widget.rotate_axis_btns["z"].setChecked(False)
    assert widget._checked_rotate_axes() == ""
    assert not widget.rotate_slider.isEnabled()

    widget.rotate_axis_btns["x"].setChecked(True)
    widget.rotate_axis_btns["z"].setChecked(True)
    assert widget.rotate_slider.isEnabled()
    widget.rotate_center_cb.setChecked(True)
    widget._save_settings()
    widget.close()

    restored, _service2, _settings2 = controlme_factory(settings=settings)
    assert restored._checked_rotate_axes() == "xz"
    assert restored.rotate_center_cb.isChecked()


def test_rotate_manual_entry_applies_the_typed_angle(controlme_factory, monkeypatch):
    widget, _service, _settings = controlme_factory()
    calls = []
    monkeypatch.setattr(
        widget._presenter, "rotate_apply_manual",
        lambda degrees, axes, from_center: calls.append((degrees, axes, from_center)),
    )
    widget.rotate_axis_btns["y"].setChecked(False)
    widget.rotate_axis_btns["x"].setChecked(True)
    widget.rotate_spin.setValue(45.0)
    widget._rotate_apply_manual()

    assert calls == [(45.0, "x", True)]  # From center is on by default
    assert widget.rotate_spin.value() == 0.0  # field snaps back


def test_rotate_manual_entry_ignores_an_absurd_angle(controlme_factory, monkeypatch):
    widget, _service, _settings = controlme_factory()
    calls = []
    monkeypatch.setattr(
        widget._presenter, "rotate_apply_manual",
        lambda *a, **k: calls.append(a),
    )
    widget.rotate_spin.setValue(main_view.ROTATE_LIMITS[1] + 1)
    widget._rotate_apply_manual()

    assert calls == []


def test_control_settings_is_one_row_per_operation(controlme_factory):
    """Scale, Move and Rotate share one grid row each (the compact layout),
    and their options are icon toggles that keep the checkbox API the
    saved settings rely on."""
    widget, _service, settings = controlme_factory()
    grid = widget.fine_adjust_container.layout().itemAt(0).layout()
    assert isinstance(grid, main_view.QtWidgets.QGridLayout)
    rows = {
        name: grid.getItemPosition(grid.indexOf(slider))[0]
        for name, slider in (("scale", widget.scale_slider),
                             ("move", widget.move_slider),
                             ("rotate", widget.rotate_slider))
    }
    assert sorted(rows.values()) == [0, 1, 2]

    for toggle in (widget.scale_center_cb,
                   widget.rotate_center_cb):
        assert toggle.isCheckable()
        assert toggle.text() == ""  # icon only; the name is in the tooltip
        assert toggle.toolTip()

    widget.scale_center_cb.setChecked(True)
    widget._save_settings()
    assert settings.value("scale_from_center") == "true"


def test_docked_panel_has_no_fixed_500px_floor(controlme_factory, monkeypatch, qapp):
    """Reported live: docked in Maya the panel could be widened but never
    dragged back narrower than 500px -- the floating window's minimum size
    was applied to the docked widget too, and the workspaceControl honours
    it. Docked, only the layouts' own minimums apply."""
    floating, _service, _settings = controlme_factory()
    assert floating.minimumSize().width() == main_view.MIN_WIDTH

    host = main_view.QtWidgets.QWidget()
    monkeypatch.setattr(main_view.QtCore, "QSettings", lambda *a, **k: _FakeSettings())
    docked = main_view.ControlMe(parent=host, docked=True, service=_FakeShapeService())
    try:
        # No 500px floor of its own: only what the layouts need applies.
        assert docked.minimumSize().width() == 0
    finally:
        docked.close()


def test_control_settings_rows_stay_on_one_line_however_narrow(controlme_factory, qapp):
    """Requested live: a Control Settings row must never drop onto a second
    line when the panel narrows -- below the rows' width, the dock's scroll
    area clips the panel instead. Every widget of a row sits at one height."""
    widget, _service, _settings = controlme_factory()
    widget.show()
    rows = [
        (widget.size_down_btn, widget.size_up_btn, widget.match_size_btn),
        (widget.rot_x_neg_btn, widget.rot_x_btn, widget.rot_z_btn),
        tuple(widget.color_preset_btns),
        (widget.viewport_color_swatch, widget.viewport_color_reset_btn,
         widget.color_by_side_btn),
        (*widget.line_width_btns.values(), widget.line_width_reset_btn),
        (widget.copy_shape_btn, widget.mirror_btn, widget.mirror_axis_combo,
         widget.center_on_pivot_btn, widget.center_pivot_on_shape_btn),
    ]
    for width in (widget.minimumSizeHint().width(), 1200):
        widget.resize(width, 700)
        qapp.processEvents()
        for row in rows:
            tops = {
                w.mapTo(widget, main_view.QtCore.QPoint(0, 0)).y() + w.height() // 2
                for w in row
            }
            assert max(tops) - min(tops) <= 4

def test_tearing_down_the_docked_panel_mid_resize_does_not_raise(
    monkeypatch, qapp
):
    """Reported live with the first wrapping row (a Python QLayout): tearing
    the docked panel down left Qt calling heightForWidth through layout
    items it had already deleted. Close + reparent + resize must be clean."""
    import gc
    import sys

    monkeypatch.setattr(main_view.QtCore, "QSettings", lambda *a, **k: _FakeSettings())
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: errors.append(a[1]))
    host = main_view.QtWidgets.QWidget()
    layout = main_view.QtWidgets.QVBoxLayout(host)
    for _ in range(2):
        for child in host.findChildren(main_view.ControlMe):
            child.close()
            child.setParent(None)
            child.deleteLater()
        widget = main_view.ControlMe(parent=host, docked=True, service=_FakeShapeService())
        layout.addWidget(widget)
        host.show()
        for width in (400, 900, 500):
            host.resize(width, 700)
            qapp.processEvents()
        gc.collect()
        qapp.processEvents()
    host.close()
    assert errors == []


def test_docked_panel_scrolls_instead_of_stopping_at_its_minimum(monkeypatch, qapp):
    """Requested live: past the panel's own minimum width the dock should
    keep shrinking, clipping the panel and showing a horizontal scrollbar,
    instead of refusing to get any narrower. Above it, nothing changes."""
    monkeypatch.setattr(main_view.QtCore, "QSettings", lambda *a, **k: _FakeSettings())
    QtWidgets = main_view.QtWidgets
    host = QtWidgets.QWidget()
    layout = QtWidgets.QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    panel = main_view.ControlMe(parent=host, docked=True, service=_FakeShapeService())
    scroll = maya_integration.wrap_in_scroll_area(panel)
    layout.addWidget(scroll)
    host.show()
    try:
        qapp.processEvents()  # let the stylesheet polish the buttons first
        floor = panel.minimumSizeHint().width()
        assert host.minimumSizeHint().width() < floor  # the dock can go narrower

        host.resize(floor // 2, 700)
        qapp.processEvents()
        assert panel.width() >= floor  # clipped, not squeezed
        assert scroll.horizontalScrollBar().isVisible()

        host.resize(floor + 300, 700)
        qapp.processEvents()
        assert panel.width() == scroll.viewport().width()  # fills, as before
        assert not scroll.horizontalScrollBar().isVisible()
    finally:
        panel.close()
        host.close()


def test_edit_menu_names_the_library_step(controlme_factory):
    widget, service, _settings = controlme_factory()
    service.undo_label = lambda: "Join"
    service.redo_label = lambda: None
    widget._refresh_library_undo_actions()

    assert widget.menu_bar.undo_library_action.text() == "Undo Library: Join"
    assert widget.menu_bar.undo_library_action.isEnabled()
    assert widget.menu_bar.redo_library_action.text() == "Redo Library"
    assert not widget.menu_bar.redo_library_action.isEnabled()


def test_a_refused_library_undo_warns_instead_of_failing(
    controlme_factory, monkeypatch
):
    from control_me.model.shape_service import LibraryChangedElsewhere

    widget, _service, _settings = controlme_factory()
    warned = []
    monkeypatch.setattr(
        main_view.QtWidgets.QMessageBox, "warning",
        staticmethod(lambda *a, **k: warned.append(a)),
    )

    def refuse():
        raise LibraryChangedElsewhere("Rename")
    monkeypatch.setattr(widget._presenter, "undo_library", refuse)

    widget._undo_library()

    assert len(warned) == 1
    assert warned[0][1] == "Undo Library"
    assert "changed outside this window" in warned[0][2]


def test_closing_the_panel_logs_no_call_stack_at_info(controlme_factory, caplog):
    """Found by the architecture audit: every close wrote the whole Python
    call stack to the log at INFO, burying the lines that matter."""
    import logging

    widget, _service, _settings = controlme_factory()
    with caplog.at_level(logging.INFO, logger="controlme"):
        widget.close()

    closing = [r for r in caplog.records if "closeEvent" in r.getMessage()]
    assert closing
    assert not any("call stack" in r.getMessage().lower() for r in closing)


def test_there_is_a_single_colour_control_on_screen(controlme_factory):
    """Requested live: the toolbar's library Color group sat beside Control
    Settings' viewport Color and the two were constantly confused. Only the
    viewport one is left; library colour is reached from a shape's context
    menu, which still has Color... and Reset Color."""
    widget, _service, _settings = controlme_factory()
    assert "color" not in widget.tool_groups
    assert not hasattr(widget, "color_swatch")
    assert not hasattr(widget, "reset_color_btn")

    assert widget.outliner.color_action.text() == "Color..."
    assert widget.image_view.reset_color_action.text() == "Reset Color"
    assert "library" in widget.viewport_color_swatch.toolTip().lower()


def test_replace_icons_read_on_both_the_unchecked_and_checked_fill(controlme_factory):
    """Reported live: the Replace color icon was the panel's highlight blue,
    the very colour a checked toggle turns, so it all but vanished when
    switched on. The ring icon must keep clearly different pixels from
    the highlight fill, and the pencil must be drawn in light ink."""
    from control_me.styles.palette import HIGHLIGHT

    widget, _service, _settings = controlme_factory()
    highlight = main_view.QtGui.QColor(HIGHLIGHT)

    def opaque_colours(icon):
        image = icon.pixmap(24, 24).toImage()
        return [image.pixelColor(x, y) for x in range(24) for y in range(24)
                if image.pixelColor(x, y).alpha() > 200]

    def distance(a, b):
        return abs(a.red() - b.red()) + abs(a.green() - b.green()) + abs(a.blue() - b.blue())

    rings = opaque_colours(widget.replace_color_cb.icon())
    assert rings and all(distance(c, highlight) > 80 for c in rings)
    # All three ring colours are really there.
    assert any(c.red() > 200 and c.green() < 150 for c in rings)    # red
    assert any(c.green() > 170 and c.red() < 150 for c in rings)    # green
    assert any(c.blue() > 200 and c.red() < 150 for c in rings)     # blue

    pencil = opaque_colours(widget.replace_name_cb.icon())
    assert pencil and all(c.red() > 200 and c.green() > 200 for c in pencil)


def test_fine_adjust_is_folded_by_default_and_remembered(controlme_factory):
    """The Scale/Move/Rotate sliders live behind a chevron, folded at first,
    and the choice is persisted."""
    widget, _service, settings = controlme_factory()
    widget.show()
    assert not widget.fine_adjust_container.isVisible()

    widget.fine_adjust_btn.click()
    assert widget.fine_adjust_container.isVisible()
    assert widget.scale_slider.isVisible()
    assert settings.value("fine_adjust_expanded") == "true"

    widget.fine_adjust_btn.click()
    assert not widget.fine_adjust_container.isVisible()
    assert settings.value("fine_adjust_expanded") == "false"

    settings.setValue("fine_adjust_expanded", "true")
    reopened, _service, _settings = controlme_factory(settings=settings)
    reopened.show()
    assert reopened.fine_adjust_container.isVisible()


def test_quick_buttons_call_the_presenter(controlme_factory, monkeypatch):
    widget, _service, _settings = controlme_factory()
    calls = []
    presenter = widget._presenter
    monkeypatch.setattr(presenter, "scale_apply_manual",
                        lambda factor, **kw: calls.append(("scale", factor, kw)) or 1)
    monkeypatch.setattr(presenter, "rotate_cvs",
                        lambda ax, deg: calls.append(("rot", ax, deg)) or 1)
    monkeypatch.setattr(presenter, "set_viewport_color",
                        lambda rgb: calls.append(("color", tuple(rgb))) or 1)
    monkeypatch.setattr(presenter, "set_line_width",
                        lambda w: calls.append(("width", w)) or 1)
    monkeypatch.setattr(presenter, "set_viewport_color_by_side",
                        lambda tokens=None, colors=None, center=None: calls.append(("side", colors)) or 1)
    monkeypatch.setattr(presenter, "copy_shape_to_selected",
                        lambda: calls.append(("copy",)) or (1, 0))
    monkeypatch.setattr(presenter, "match_size_to_active",
                        lambda: calls.append(("match",)) or 1)

    widget.size_down_btn.click()
    widget.size_up_btn.click()
    widget.rot_y_btn.click()
    widget.rot_z_neg_btn.click()
    widget.color_preset_btns[0].click()
    widget.line_width_btns[3].click()
    widget.line_width_reset_btn.click()
    widget.color_by_side_btn.click()
    widget.copy_shape_btn.click()
    widget.match_size_btn.click()

    assert calls[0][:2] == ("scale", 0.8) and calls[0][2]["axes"] == "xyz"
    assert calls[1][:2] == ("scale", 1.25)
    assert calls[2:] == [
        ("rot", "y", 90), ("rot", "z", -90),
        ("color", main_view._COLOR_PRESETS[0][1]),
        ("width", 3), ("width", 0),
        ("side", widget.settings_dialog.side_colors()), ("copy",), ("match",),
    ]


def test_side_colors_are_saved_and_restored(controlme_factory):
    from control_me.config import DEFAULT_SIDE_COLORS
    widget, _service, settings = controlme_factory()
    dialog = widget.settings_dialog
    dialog.side_color_swatches["l"].set_color((0.1, 0.2, 0.3))
    dialog.side_color_swatches["l"].color_changed.emit((0.1, 0.2, 0.3))
    assert settings.value("side_color_l") == "0.1000,0.2000,0.3000"

    reopened, _service, _settings = controlme_factory(settings=settings)
    colors = reopened.settings_dialog.side_colors()
    assert colors["l"] == (0.1, 0.2, 0.3)
    assert colors["r"] == DEFAULT_SIDE_COLORS["r"]  # untouched default


def test_color_presets_can_be_edited_and_saved(controlme_factory, monkeypatch):
    widget, _service, settings = controlme_factory()
    first = widget.color_preset_btns[0]
    default = main_view._COLOR_PRESETS[0][1]
    assert tuple(first.property("rgb")) == default

    class _Dlg:
        Accepted = main_view.QtWidgets.QDialog.Accepted

        def __init__(self, initial_rgb, parent=None):
            assert tuple(initial_rgb) == default

        def exec_(self):
            return main_view.QtWidgets.QDialog.Accepted

        def result_rgb(self):
            return (0.1, 0.2, 0.3)

    import control_me.views.widgets as widgets_mod
    monkeypatch.setattr(widgets_mod, "_CompactColorDialog", _Dlg)
    first.customContextMenuRequested.emit(first.rect().center())
    assert tuple(first.property("rgb")) == (0.1, 0.2, 0.3)
    assert settings.value("color_presets").split(";")[0] == "0.1000,0.2000,0.3000"

    reopened, _service, _settings = controlme_factory(settings=settings)
    assert tuple(reopened.color_preset_btns[0].property("rgb")) == (0.1, 0.2, 0.3)
    assert tuple(reopened.color_preset_btns[1].property("rgb")) == main_view._COLOR_PRESETS[1][1]


def test_replace_control_is_greyed_out_without_a_maya_selection(controlme_factory, monkeypatch):
    widget, _service, _settings = controlme_factory()
    presenter = widget._presenter

    monkeypatch.setattr(presenter, "scene_selection_has_curves", lambda: False)
    widget._on_scene_selection_changed()
    assert not widget.outliner.replace_action.isEnabled()
    assert not widget.image_view.replace_action.isEnabled()
    assert not widget.rot_x_neg_btn.isEnabled()

    monkeypatch.setattr(presenter, "scene_selection_has_curves", lambda: True)
    widget._on_scene_selection_changed()
    assert widget.outliner.replace_action.isEnabled()
    assert widget.image_view.replace_action.isEnabled()
    assert widget.rot_x_neg_btn.isEnabled()


def test_maya_undo_redo_drops_the_reset_originals(controlme_factory, monkeypatch):
    widget, _service, _settings = controlme_factory()
    widget._presenter._cv_snapshots["ctl"] = {"shape": [[0, 0, 0]]}
    widget._on_scene_undo_redo()
    assert not widget._presenter.has_scale_snapshots


def test_every_reset_button_uses_the_accent_style(controlme_factory):
    widget, _service, _settings = controlme_factory()
    for btn in (widget.scale_reset_btn, widget.move_reset_btn,
                widget.rotate_reset_btn, widget.viewport_color_reset_btn,
                widget.line_width_reset_btn):
        assert btn.property("accentBtn") is True


def test_center_token_is_saved_and_restored(controlme_factory):
    widget, _service, settings = controlme_factory()
    widget.settings_dialog.mirror_center_token_edit.setText("C_")
    widget._save_settings()
    assert settings.value("mirror_center_token") == "C_"
    reopened, _service, _settings = controlme_factory(settings=settings)
    assert reopened.settings_dialog.mirror_center_token_edit.text() == "C_"


def test_combine_selects_the_new_combined_shape(controlme_factory):
    widget, _service, _settings = controlme_factory()
    widget.image_view.list_widget.item(0).setSelected(True)
    widget.image_view.list_widget.item(1).setSelected(True)

    widget._combine_selected_shapes()

    assert widget.image_view.selected_keys() == ["combined"]
    assert widget.outliner.selected_keys() == ["combined"]


def test_join_selects_the_new_joined_shape(controlme_factory):
    shapes = [
        {"name": "left", "label": "Left", "cv_data": json.dumps([[0, 0, 0], [1, 0, 0]]),
         "degree": 1, "color": None},
        {"name": "right", "label": "Right", "cv_data": json.dumps([[1, 0, 0], [2, 0, 0]]),
         "degree": 1, "color": None},
    ]
    widget, _service, _settings = controlme_factory(service=_FakeShapeService(shapes))
    widget.image_view.list_widget.item(0).setSelected(True)
    widget.image_view.list_widget.item(1).setSelected(True)

    widget._join_shapes(["left", "right"])

    assert widget.image_view.selected_keys() == ["Left_Right"]


def test_preview_view_becomes_the_thumbnail_and_reset_thumbnail_undoes_it(controlme_factory):
    widget, service, _settings = controlme_factory()
    widget.image_view.list_widget.setCurrentRow(0)
    key = widget.image_view.selected_key()
    assert not widget.image_view.has_custom_thumbnail(key)

    widget.outliner.preview.thumbnail_requested.emit(70.0, 20.0)

    assert service.shapes[key]["thumb_pitch"] == 70.0
    assert widget.image_view.has_custom_thumbnail(key)

    widget._update_reset_thumbnail_action(widget.image_view)
    assert widget.image_view.reset_thumbnail_action.isVisible()

    widget.image_view.reset_thumbnail_action.trigger()
    assert service.shapes[key]["thumb_pitch"] is None
    assert not widget.image_view.has_custom_thumbnail(key)
    widget._update_reset_thumbnail_action(widget.image_view)
    assert not widget.image_view.reset_thumbnail_action.isVisible()


def test_reset_thumbnail_is_hidden_for_a_shape_that_never_changed(controlme_factory):
    widget, _service, _settings = controlme_factory()
    widget.image_view.list_widget.setCurrentRow(0)
    widget._update_reset_thumbnail_action(widget.outliner)
    assert not widget.outliner.reset_thumbnail_action.isVisible()


def test_size_slider_is_pinned_to_the_right_end_of_the_toolbar_row(controlme_factory, qapp):
    widget, _service, _settings = controlme_factory()
    widget.show()
    widget.resize(900, 600)
    qapp.processEvents()

    assert laid_out(widget.size_cluster) == [
        widget.image_view.size_slider_small_icon,
        widget.image_view.size_slider,
        widget.image_view.size_slider_large_icon,
    ]
    cluster = widget.size_cluster.geometry()
    scroll = widget.toolbar_scroll.geometry()
    assert scroll.right() <= cluster.left()          # buttons on its left
    assert cluster.right() >= widget.width() - 12     # slider hard against the right edge


def test_toolbar_row_is_one_row_tall_with_no_empty_band(controlme_factory, qapp):
    """A tall panel must give its spare height to the splitter, not to the
    toolbar row (seen live: a big empty band above the buttons)."""
    widget, _service, _settings = controlme_factory()
    widget.show()
    widget.resize(900, 900)
    qapp.processEvents()
    assert widget.toolbar_scroll.height() <= main_view._TOOLBAR_ROW_HEIGHT + 10
    assert widget.size_cluster.height() <= main_view._TOOLBAR_ROW_HEIGHT
    assert widget.splitter.height() > 500


def test_toolbar_keeps_every_name_and_never_scrolls_by_itself(monkeypatch, qapp):
    """Requested live: no hiding of names. The row is as wide as its buttons
    need; once they meet the size slider the panel's own (dock) scroll area
    takes over, so nothing in the row is ever clipped or squeezed."""
    monkeypatch.setattr(main_view.QtCore, "QSettings", lambda *a, **k: _FakeSettings())
    QtWidgets = main_view.QtWidgets
    host = QtWidgets.QWidget()
    layout = QtWidgets.QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    panel = main_view.ControlMe(parent=host, docked=True, service=_FakeShapeService())
    scroll = maya_integration.wrap_in_scroll_area(panel)
    layout.addWidget(scroll)
    try:
        for group in panel.tool_groups.values():
            group.set_expanded(True)
        qapp.processEvents()
        host.show()
        host.resize(300, 700)  # narrower than the panel needs
        qapp.processEvents()
        qapp.processEvents()

        body = panel.toolbar_scroll.widget()
        assert panel.toolbar_scroll.width() >= body.minimumSizeHint().width()
        assert panel.toolbar_scroll.horizontalScrollBarPolicy() == (
            main_view.QtCore.Qt.ScrollBarAlwaysOff
        )
        assert scroll.horizontalScrollBar().isVisible()  # the big one scrolls
        assert panel.create_ctrl_btn.text() == "Create"
        assert panel.tool_groups["library"].label.isVisible()
        assert panel.tool_groups["replace"].label.isVisible()
    finally:
        panel.close()
        host.close()


def test_toolbar_min_width_follows_the_groups_opening(controlme_factory, qapp):
    widget, _service, _settings = controlme_factory()
    for group in widget.tool_groups.values():
        group.set_expanded(False)
    qapp.processEvents()
    closed = widget.toolbar_scroll.minimumWidth()
    for group in widget.tool_groups.values():
        group.set_expanded(True)
    qapp.processEvents()
    assert widget.toolbar_scroll.minimumWidth() > closed


def test_hiding_both_left_panels_hides_the_whole_column(controlme_factory, qapp):
    """Requested live: with Search bar and Shape preview both off, the left
    column stayed as an empty band; the grid should take the width."""
    widget, _service, _settings = controlme_factory()
    widget.show()
    widget.resize(900, 600)
    qapp.processEvents()
    grid_before = widget.right_pane.width()
    dlg = widget.settings_dialog

    dlg.show_search_cb.setChecked(False)
    qapp.processEvents()
    assert widget.outliner.isVisible()          # preview still on

    dlg.show_preview_cb.setChecked(False)
    qapp.processEvents()
    assert not widget.outliner.isVisible()
    assert widget.right_pane.width() > grid_before

    dlg.show_preview_cb.setChecked(True)
    qapp.processEvents()
    assert widget.outliner.isVisible()


# ---------------------------------------------------------------------------
# Import Database: merge or replace
# ---------------------------------------------------------------------------


def _import_with(widget, monkeypatch, mode, confirm=True):
    from control_me.model.shape_service import MergeDatabaseResult

    calls = []
    shown = []
    monkeypatch.setattr(main_view.ControlMe, "_confirm", lambda self, *a, **k: (
        calls.append(("confirm", k.get("destructive"))) or confirm))
    monkeypatch.setattr(main_view.QtWidgets.QFileDialog, "getOpenFileName",
                        lambda *a, **k: ("/tmp/other.db", ""))
    monkeypatch.setattr(main_view.ControlMe, "_ask_import_mode", lambda self: mode)
    monkeypatch.setattr(widget._presenter, "merge_database", lambda src: (
        calls.append(("merge", src))
        or MergeDatabaseResult(added=["square", "ring"], skipped=["arrow"])))
    monkeypatch.setattr(widget._presenter, "import_database",
                        lambda src: calls.append(("replace", src)))
    monkeypatch.setattr(main_view.QtWidgets.QMessageBox, "information",
                        lambda parent, title, text: shown.append(text))
    widget._import_db()
    return calls, shown


def test_import_database_can_merge_and_reports_what_it_added(controlme_factory, monkeypatch):
    """Requested: import only the shapes the library does not have yet."""
    widget, _service, _settings = controlme_factory()

    calls, shown = _import_with(widget, monkeypatch, "merge")

    assert calls == [("merge", "/tmp/other.db")]
    assert "Added 2 shape(s). Skipped 1:" in shown[0]


def test_import_database_can_still_replace_the_library(controlme_factory, monkeypatch):
    widget, _service, _settings = controlme_factory()

    calls, _shown = _import_with(widget, monkeypatch, "replace")

    assert calls == [("confirm", True), ("replace", "/tmp/other.db")]


def test_replace_needs_a_second_destructive_confirmation(controlme_factory, monkeypatch):
    """Review finding: Replace sat next to Merge with no warning of its own."""
    widget, _service, _settings = controlme_factory()

    calls, shown = _import_with(widget, monkeypatch, "replace", confirm=False)

    assert calls == [("confirm", True)] and shown == []


def test_cancelling_the_import_question_does_nothing(controlme_factory, monkeypatch):
    widget, _service, _settings = controlme_factory()

    calls, shown = _import_with(widget, monkeypatch, None)

    assert calls == [] and shown == []


def _answer_import_question(widget, monkeypatch, press):
    """Run the real Import Database question, pressing the button labelled
    *press* (None closes it without clicking anything)."""
    seen = {}

    def fake_exec(box):
        seen["buttons"] = [b.text() for b in box.buttons()]
        seen["default"] = box.defaultButton().text()
        seen["escape"] = box.escapeButton().text()
        if press:
            next(b for b in box.buttons() if b.text() == press).click()
        return 0

    monkeypatch.setattr(main_view.QtWidgets.QMessageBox, "exec_", fake_exec)
    return widget._ask_import_mode(), seen


@pytest.mark.parametrize("press, mode", [
    ("Merge", "merge"), ("Replace library", "replace"), ("Cancel", None), (None, None),
])
def test_the_import_question_maps_each_button_to_its_mode(
        controlme_factory, monkeypatch, press, mode):
    widget, _service, _settings = controlme_factory()

    answer, seen = _answer_import_question(widget, monkeypatch, press)

    assert answer == mode
    assert seen["default"] == "Merge" and seen["escape"] == "Cancel"


def test_the_panel_reinstalls_scene_watches_the_host_deleted(
    controlme_factory, monkeypatch
):
    """Seen live in Aztek: the panel's scriptJobs vanished while it stayed
    open, nothing in ControlMe killed them, and with no selection watch Rot
    90 and the Fine adjust bars stayed greyed out with a control selected.
    Coming into the panel with the mouse checks them and reinstalls."""
    ids = iter(range(100, 200))
    selection_watches: list[int] = []

    def install_selection_watch(*args, **kwargs):
        selection_watches.append(next(ids))
        return selection_watches[-1]

    monkeypatch.setattr(main_view, "install_selection_watch", install_selection_watch)
    monkeypatch.setattr(main_view, "install_undo_watch",
                        lambda *a, **k: [next(ids), next(ids)])
    removed: list[int] = []
    monkeypatch.setattr(main_view, "remove_selection_watch", removed.append)
    alive = {"value": True}
    monkeypatch.setattr(main_view, "watches_alive",
                        lambda job_ids: alive["value"], raising=False)
    widget, _, _ = controlme_factory()

    has_curves = {"value": False}
    monkeypatch.setattr(widget._presenter, "scene_selection_has_curves",
                        lambda: has_curves["value"])
    widget._on_scene_selection_changed()
    # A real QEnterEvent, as Qt sends: PySide6 6.8 refuses a bare QEvent.
    point = QtCore.QPointF(5, 5)
    enter = QtGui.QEnterEvent(point, point, point)

    QtWidgets.QApplication.sendEvent(widget, enter)
    assert selection_watches == [100]  # all there: left alone
    assert not widget.rot_x_btn.isEnabled()

    # The host deleted them; meanwhile a control got selected unnoticed.
    alive["value"] = False
    has_curves["value"] = True
    QtWidgets.QApplication.sendEvent(widget, enter)

    assert selection_watches == [100, 103]
    assert removed == [100, 101, 102]
    assert widget.rot_x_btn.isEnabled()
    assert widget.move_spin.isEnabled()
