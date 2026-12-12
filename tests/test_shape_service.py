from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from control_me.database import manager
from control_me.model.shape_data import JoinCurvesResult
from control_me.model.shape_service import ShapeService


@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    """Most tests here mock the db calls they assert on, but any call they
    leave unmocked must reach a throwaway database, not the user's own."""
    monkeypatch.setattr("control_me.paths.get_db_path", lambda: str(tmp_path / "lib.db"))
    manager.initialize()


def test_list_shapes_filters_by_label(monkeypatch):
    shapes = [
        {"name": "circle", "label": "Circle"},
        {"name": "arrow", "label": "Arrow"},
        {"name": "cross", "label": "Cross"},
    ]
    monkeypatch.setattr("control_me.model.shape_service.db.get_all_shapes", lambda: shapes)

    svc = ShapeService()

    assert [shape["name"] for shape in svc.list_shapes("arr")] == ["arrow"]
    assert svc.list_shapes("") == shapes


def test_save_shape_updates_color_when_present(monkeypatch):
    save_mock = MagicMock()
    color_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)
    monkeypatch.setattr("control_me.model.shape_service.db.update_shape_color", color_mock)

    svc = ShapeService()
    svc.save_shape(
        name="custom",
        label="Custom",
        shapes_data=[
            {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}
        ],
        color=(0.2, 0.4, 0.6),
    )

    save_mock.assert_called_once_with(
        name="custom",
        label="Custom",
        shapes_data=[
            {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}
        ],
    )
    color_mock.assert_called_once_with("custom", (0.2, 0.4, 0.6))


def test_duplicate_rename_and_delete_proxy_db_calls(monkeypatch):
    duplicate_mock = MagicMock(return_value="circle1")
    rename_mock = MagicMock(return_value="circle_prime")
    delete_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.duplicate_shape", duplicate_mock)
    monkeypatch.setattr("control_me.model.shape_service.db.rename_shape", rename_mock)
    monkeypatch.setattr("control_me.model.shape_service.db.delete_shape", delete_mock)

    svc = ShapeService()

    assert svc.duplicate_shape("circle") == "circle1"
    assert svc.rename_shape("circle", "Circle Prime") == "circle_prime"
    svc.delete_shape("circle_prime")

    duplicate_mock.assert_called_once_with("circle")
    rename_mock.assert_called_once_with("circle", "Circle Prime")
    delete_mock.assert_called_once_with("circle_prime")


def test_update_preview_rotation_proxies_db_call(monkeypatch):
    rotation_mock = MagicMock()
    monkeypatch.setattr(
        "control_me.model.shape_service.db.update_preview_rotation", rotation_mock
    )

    svc = ShapeService()
    svc.update_preview_rotation("circle", 12.5, -40.0)

    rotation_mock.assert_called_once_with("circle", 12.5, -40.0)


def test_export_shapes_writes_existing_rows_only(tmp_path, monkeypatch):
    shapes = {
        "circle": {"name": "circle", "label": "Circle"},
        "arrow": {"name": "arrow", "label": "Arrow"},
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )

    path = tmp_path / "shapes.json"
    svc = ShapeService()
    svc.export_shapes(str(path), ["circle", "missing", "arrow"])

    exported = json.loads(path.read_text())
    assert [shape["name"] for shape in exported] == ["circle", "arrow"]


def test_import_shapes_saves_valid_rows_and_skips_invalid(tmp_path, monkeypatch):
    payload = [
        {
            "name": "circle",
            "label": "Circle",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0], [0, 1, 0]]),
            "degree": 1,
            "knots": None,
            "color": json.dumps([0.1, 0.2, 0.3]),
        },
        {
            "label": "Broken",
            "cv_data": "not-json",
        },
    ]
    path = tmp_path / "import.json"
    path.write_text(json.dumps(payload))

    save_mock = MagicMock()
    color_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)
    monkeypatch.setattr("control_me.model.shape_service.db.update_shape_color", color_mock)

    svc = ShapeService()
    imported = svc.import_shapes(str(path))

    assert imported.imported == ["circle"]
    assert [name for name, _ in imported.skipped] == ["#1"]
    save_mock.assert_called_once_with(
        name="circle",
        label="Circle",
        shapes_data=[
            {
                "cv_positions": [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
                "degree": 1,
                "knots": None,
                "form": 0,
            }
        ],
    )
    color_mock.assert_called_once_with("circle", (0.1, 0.2, 0.3))


def test_import_shapes_preserves_a_single_curves_own_knot_vector(tmp_path, monkeypatch):
    """A captured curve's real, non-default knot vector lives in its own
    top-level DB column, not inside cv_data -- import must not silently
    drop it back to an auto-generated one."""
    payload = [{
        "name": "weird",
        "label": "Weird",
        "cv_data": json.dumps([[0, 0, 0], [1, 0, 0], [2, 1, 0], [3, 0, 0]]),
        "degree": 3,
        "knots": json.dumps([0, 0, 0, 1, 2, 2, 2]),
    }]
    path = tmp_path / "import.json"
    path.write_text(json.dumps(payload))

    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()
    svc.import_shapes(str(path))

    assert save_mock.call_args.kwargs["shapes_data"][0]["knots"] == [0, 0, 0, 1, 2, 2, 2]


def test_import_shapes_reconstructs_a_multi_curve_v2_shape(tmp_path, monkeypatch):
    """Reported live worry: does the exported JSON actually hold every
    curve of a Combine/Join result? A v2 (multi-curve) shape used to
    import as ONE EMPTY curve -- the old parser only ever handled a bare
    list, silently dropping every CV for any dict-shaped cv_data."""
    v2_payload = json.dumps({
        "v": 2,
        "shapes": [
            {"cv": [[0, 0, 0], [1, 0, 0]], "degree": 1, "color": [1.0, 0.0, 0.0]},
            {"cv": [[0, 0, 1], [1, 0, 1]], "degree": 1, "name": "Second"},
        ],
    })
    payload = [{
        "name": "combo",
        "label": "Combo",
        "cv_data": v2_payload,
        "degree": 1,
    }]
    path = tmp_path / "import.json"
    path.write_text(json.dumps(payload))

    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()
    imported = svc.import_shapes(str(path))

    assert imported.imported == ["combo"]
    shapes_data = save_mock.call_args.kwargs["shapes_data"]
    assert len(shapes_data) == 2
    assert shapes_data[0]["cv_positions"] == [[0, 0, 0], [1, 0, 0]]
    assert shapes_data[0]["color"] == (1.0, 0.0, 0.0)
    assert shapes_data[1]["cv_positions"] == [[0, 0, 1], [1, 0, 1]]
    assert shapes_data[1]["name"] == "Second"


# ---------------------------------------------------------------------------
# combine_shapes
# ---------------------------------------------------------------------------

def test_combine_shapes_merges_curves_from_every_source(monkeypatch):
    shapes = {
        "circle": {
            "name": "circle", "label": "Circle",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0]]), "degree": 1,
        },
        "square": {
            "name": "square", "label": "Square",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]),
            "degree": 1,
        },
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )
    monkeypatch.setattr(
        "control_me.model.shape_service.db.unique_shape_name", lambda base: base
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()
    result = svc.combine_shapes(["circle", "square"])

    assert result == ("Circle_Square", "Circle + Square")
    save_mock.assert_called_once()
    kwargs = save_mock.call_args.kwargs
    assert kwargs["name"] == "Circle_Square"
    assert kwargs["label"] == "Circle + Square"
    # One curve per source shape -- neither is itself already multi-curve.
    assert len(kwargs["shapes_data"]) == 2
    # Each source is recentred on its OWN centroid -- circle's (0.5, 0, 0)
    # and square's (0.5, 0.5, 0) -- which is a no-op on their internal
    # shape, only a translation. The case where recentring undoes a much
    # bigger, bug-triggering offset is
    # test_combine_shapes_recenters_an_off_origin_source below.
    assert kwargs["shapes_data"][0]["cv_positions"] == [[-0.5, 0.0, 0.0], [0.5, 0.0, 0.0]]
    assert kwargs["shapes_data"][1]["cv_positions"] == [
        [-0.5, -0.5, 0.0], [0.5, -0.5, 0.0], [0.5, 0.5, 0.0], [-0.5, 0.5, 0.0]
    ]


def test_combine_shapes_keeps_each_sources_own_color(monkeypatch):
    """Regression test: combining a red shape with a yellow one used to
    save the result with no color at all -- color lived only at the
    whole-shape level, with no way for two differently-colored sources to
    both survive into one combined shape. Each source's curve(s) now carry
    that source's own color into the result, and a source with no color
    of its own contributes curves with none either (falls back to the
    default render color, same as an uncolored shape always has).
    """
    shapes = {
        "circle": {
            "name": "circle", "label": "Circle",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0]]), "degree": 1,
            "color": json.dumps([1.0, 0.0, 0.0]),
        },
        "square": {
            "name": "square", "label": "Square",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]),
            "degree": 1,
            "color": json.dumps([1.0, 1.0, 0.0]),
        },
        "triangle": {
            "name": "triangle", "label": "Triangle",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0], [0, 1, 0]]),
            "degree": 1,
            "color": None,
        },
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )
    monkeypatch.setattr(
        "control_me.model.shape_service.db.unique_shape_name", lambda base: base
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()
    svc.combine_shapes(["circle", "square", "triangle"])

    shapes_data = save_mock.call_args.kwargs["shapes_data"]
    assert shapes_data[0]["color"] == (1.0, 0.0, 0.0)
    assert shapes_data[1]["color"] == (1.0, 1.0, 0.0)
    assert shapes_data[2].get("color") is None


def test_combine_shapes_recenters_an_off_origin_source(monkeypatch):
    """Regression test for the reported bug: combining a normal shape with
    one whose CVs are stored far from its own local origin used to place
    a curve near (0, 0, 0) beside another dozens of units away, reading as
    broken/disconnected geometry rather than one merged control.

    A library shape's CVs are captured exactly as they sat in the scene at
    creation time (``create_control_from_curves`` has no recentring step),
    so nothing guarantees they are anywhere near local origin -- every
    other path that places a shape into a scene compensates for this
    (``drop_controls_at_origin`` explicitly recentres; ``Control.
    create_from_db`` puts the pivot on the geometry via ``centerPivots``).
    Combine is the one path that concatenates raw CV data with no such
    step, which is what this pins.
    """
    shapes = {
        "normal": {
            "name": "normal", "label": "Normal",
            "cv_data": json.dumps([[-0.5, 0.0, -1.0], [-0.3, 0.0, 0.1]]),
            "degree": 1,
        },
        "far": {
            # Mirrors the real "dsds" shape that triggered this: CVs
            # sitting ~130 units from local origin, verbatim.
            "name": "far", "label": "Far",
            "cv_data": json.dumps([[15.0, 130.0, 5.0], [20.0, 136.0, 5.0]]),
            "degree": 1,
        },
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )
    monkeypatch.setattr(
        "control_me.model.shape_service.db.unique_shape_name", lambda base: base
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()
    svc.combine_shapes(["normal", "far"])

    far_curve = save_mock.call_args.kwargs["shapes_data"][1]
    pts = far_curve["cv_positions"]
    centroid = [sum(p[i] for p in pts) / len(pts) for i in range(3)]
    # Recentred: this source's own centroid must land on local origin,
    # not ~130 units away from the other source's curve.
    assert centroid == pytest.approx([0.0, 0.0, 0.0], abs=1e-9)
    # It also gets isotropically scaled to match "normal"'s bounding size
    # (see test_combine_shapes_normalizes_size_to_the_first_source), so the
    # absolute span shrinks -- but the X:Y proportion of its own shape must
    # survive untouched, since a uniform scale doesn't distort it.
    assert (pts[1][0] - pts[0][0]) / (pts[1][1] - pts[0][1]) == pytest.approx(5.0 / 6.0)


def test_combine_shapes_normalizes_size_to_the_first_source(monkeypatch):
    """Regression test: combining shapes of different absolute size used to
    concatenate their raw CVs untouched, so one half of the merged control
    read as visibly bigger/smaller than the other even though each shape
    looks fine used on its own -- a library shape's CVs carry whatever scale
    the source scene control happened to have at capture time, with nothing
    normalizing that anywhere. combine_shapes now scales every source after
    the first to match the first source's bounding-box size.
    """
    shapes = {
        "small": {
            "name": "small", "label": "Small",
            "cv_data": json.dumps([[-0.5, 0.0, 0.0], [0.5, 0.0, 0.0]]),
            "degree": 1,
        },
        "big": {
            # Same shape, 10x the size.
            "name": "big", "label": "Big",
            "cv_data": json.dumps([[-5.0, 0.0, 0.0], [5.0, 0.0, 0.0]]),
            "degree": 1,
        },
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )
    monkeypatch.setattr(
        "control_me.model.shape_service.db.unique_shape_name", lambda base: base
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()
    svc.combine_shapes(["small", "big"])

    small_curve, big_curve = save_mock.call_args.kwargs["shapes_data"]
    small_span = max(p[0] for p in small_curve["cv_positions"]) - min(
        p[0] for p in small_curve["cv_positions"]
    )
    big_span = max(p[0] for p in big_curve["cv_positions"]) - min(
        p[0] for p in big_curve["cv_positions"]
    )
    # "big" is scaled down to match "small" (the first source), so both
    # curves end up the same size instead of one being 10x the other.
    assert big_span == pytest.approx(small_span)


def test_combine_shapes_flattens_an_already_multi_curve_source(monkeypatch):
    """Combining a 2-curve shape with a 1-curve shape yields 3 curves, not
    a nested shape-of-shapes."""
    shapes = {
        "double": {
            "name": "double", "label": "Double",
            "cv_data": json.dumps({
                "v": 2,
                "shapes": [
                    {"cv": [[0, 0, 0], [1, 0, 0]], "degree": 1, "form": 0},
                    {"cv": [[0, 1, 0], [1, 1, 0]], "degree": 1, "form": 0},
                ],
            }),
            "degree": 1,
        },
        "circle": {
            "name": "circle", "label": "Circle",
            "cv_data": json.dumps([[2, 0, 0], [3, 0, 0]]), "degree": 1,
        },
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )
    monkeypatch.setattr(
        "control_me.model.shape_service.db.unique_shape_name", lambda base: base
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()
    svc.combine_shapes(["double", "circle"])

    assert len(save_mock.call_args.kwargs["shapes_data"]) == 3


def test_combine_shapes_includes_a_circle_source(monkeypatch):
    """Regression test for the reported bug: combining "Circle" with any
    other shape used to silently drop the circle entirely.

    "Circle" is the one built-in with no persisted cv_data -- it is built
    via cmds.circle() at creation time instead, for a mathematically exact
    round curve. combine_shapes reads cv_data directly, so it contributed
    zero curves for Circle: a "Circle + Cube" result saved to the DB as
    just a cube, mislabeled.
    """
    shapes = {
        "circle": {
            "name": "circle", "label": "Circle", "cv_data": None, "degree": 3,
        },
        "cube": {
            "name": "cube", "label": "Cube",
            "cv_data": json.dumps([[-1, -1, -1], [1, -1, -1], [1, 1, 1]]),
            "degree": 1,
        },
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )
    monkeypatch.setattr(
        "control_me.model.shape_service.db.unique_shape_name", lambda base: base
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()
    result = svc.combine_shapes(["circle", "cube"])

    assert result == ("Circle_Cube", "Circle + Cube")
    shapes_data = save_mock.call_args.kwargs["shapes_data"]
    # Both sources present -- the circle is no longer silently missing.
    assert len(shapes_data) == 2
    circle_curve = shapes_data[0]
    assert circle_curve["form"] == 2  # periodic, not a linear approximation
    assert len(circle_curve["cv_positions"]) == 11


def test_reorder_shapes_delegates_to_db(monkeypatch):
    reorder_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.reorder_shapes", reorder_mock)

    svc = ShapeService()
    svc.reorder_shapes(["b", "a", "c"])

    reorder_mock.assert_called_once_with(["b", "a", "c"])


def test_combine_shapes_returns_none_with_fewer_than_two_real_shapes(monkeypatch):
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape",
        lambda name: {"name": "circle", "label": "Circle", "cv_data": "[]", "degree": 1}
        if name == "circle" else None,
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()

    assert svc.combine_shapes(["circle", "missing"]) is None
    save_mock.assert_not_called()


# ---------------------------------------------------------------------------
# join_shapes
# ---------------------------------------------------------------------------

def test_join_shapes_welds_two_single_curve_sources(monkeypatch):
    shapes = {
        "left": {
            "name": "left", "label": "Left",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0]]), "degree": 1,
        },
        "right": {
            "name": "right", "label": "Right",
            "cv_data": json.dumps([[1, 0, 0], [2, 0, 0]]), "degree": 1,
        },
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )
    monkeypatch.setattr(
        "control_me.model.shape_service.db.unique_shape_name", lambda base: base
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()
    result = svc.join_shapes(["left", "right"])

    assert result == ("Left_Right", "Left + Right")
    save_mock.assert_called_once()
    kwargs = save_mock.call_args.kwargs
    assert kwargs["name"] == "Left_Right"
    assert len(kwargs["shapes_data"]) == 1
    assert kwargs["shapes_data"][0]["cv_positions"] == [[0, 0, 0], [1, 0, 0], [2, 0, 0]]


def test_join_shapes_returns_none_with_fewer_than_two_real_shapes(monkeypatch):
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape",
        lambda name: {"name": "left", "label": "Left", "cv_data": "[]", "degree": 1}
        if name == "left" else None,
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()

    assert svc.join_shapes(["left", "missing"]) is None
    save_mock.assert_not_called()


def test_join_shapes_uses_every_curve_of_a_combined_source(monkeypatch):
    """A multi-curve source contributes all its curves; the sources
    themselves are never rewritten -- the result is a new shape."""
    shapes = {
        "combo": {
            "name": "combo", "label": "Combo",
            "cv_data": json.dumps({
                "v": 2,
                "shapes": [
                    {"cv": [[0, 0, 0], [1, 0, 0]], "degree": 1},
                    {"cv": [[1, 0, 0], [1, 1, 0]], "degree": 1},
                ],
            }),
            "degree": 1,
        },
        "right": {
            "name": "right", "label": "Right",
            "cv_data": json.dumps([[1, 0, 0], [2, 0, 0]]), "degree": 1,
        },
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )
    monkeypatch.setattr(
        "control_me.model.shape_service.db.unique_shape_name", lambda base: base
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()
    result = svc.join_shapes(["combo", "right"])

    assert result == ("Combo_Right", "Combo + Right")
    (curve,) = save_mock.call_args.kwargs["shapes_data"]
    assert len(curve["cv_positions"]) == 5  # 3 segments + one retraced


def test_join_shapes_on_one_combined_shape_creates_a_joined_copy(monkeypatch):
    shapes = {
        "sphere": {
            "name": "sphere", "label": "Sphere",
            "cv_data": json.dumps({
                "v": 2,
                "shapes": [
                    {"cv": [[0, 0, 0], [1, 0, 0]], "degree": 1},
                    {"cv": [[1, 0, 0], [1, 1, 0]], "degree": 1},
                    {"cv": [[1, 1, 0], [0, 0, 0]], "degree": 1},
                ],
            }),
            "degree": 1,
        },
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )
    monkeypatch.setattr(
        "control_me.model.shape_service.db.unique_shape_name", lambda base: base
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    result = ShapeService().join_shapes(["sphere"])

    assert result == ("Sphere_joined", "Sphere joined")
    save_mock.assert_called_once()


def test_join_shapes_on_one_single_curve_shape_does_nothing(monkeypatch):
    shapes = {"one": {"name": "one", "label": "One",
                      "cv_data": json.dumps([[0, 0, 0], [1, 0, 0]]), "degree": 1}}
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    assert ShapeService().join_shapes(["one"]) is None
    save_mock.assert_not_called()


def test_join_shapes_surfaces_a_geometry_error_as_a_message(monkeypatch):
    shapes = {
        "left": {
            "name": "left", "label": "Left",
            "cv_data": json.dumps([[0, 0, 0], [1, 0, 0]]), "degree": 1,
        },
        "far": {
            "name": "far", "label": "Far",
            "cv_data": json.dumps([[50, 50, 50], [51, 51, 51]]), "degree": 1,
        },
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: shapes.get(name)
    )
    save_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.save_custom_shape", save_mock)

    svc = ShapeService()
    result = svc.join_shapes(["left", "far"])

    assert isinstance(result, JoinCurvesResult)
    assert "connected" in result.error.lower()
    assert result.suggested_tolerance is not None
    save_mock.assert_not_called()


def test_get_shape_curves_returns_normalized_curves(monkeypatch):
    shape = {
        "cv_data": json.dumps({
            "v": 2,
            "shapes": [
                {"cv": [[0, 0, 0], [1, 0, 0]], "degree": 1},
                {"cv": [[0, 1, 0], [1, 1, 0]], "degree": 1, "color": [1.0, 0.0, 0.0]},
            ],
        }),
        "degree": 1,
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape",
        lambda name: shape if name == "combo" else None,
    )

    svc = ShapeService()
    curves = svc.get_shape_curves("combo")

    assert len(curves) == 2
    assert curves[1]["color"] == (1.0, 0.0, 0.0)


def test_get_shape_curves_returns_empty_for_unknown_shape(monkeypatch):
    monkeypatch.setattr("control_me.model.shape_service.db.get_shape", lambda name: None)

    svc = ShapeService()

    assert svc.get_shape_curves("missing") == []


def test_curve_rename_and_color_proxy_db_calls(monkeypatch):
    name_mock = MagicMock()
    color_mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.update_curve_name", name_mock)
    monkeypatch.setattr("control_me.model.shape_service.db.update_curve_color", color_mock)

    svc = ShapeService()
    svc.rename_curve("combo", 0, "Left Part")
    svc.set_curve_color("combo", 0, (0.0, 1.0, 0.0))
    svc.reset_curve_color("combo", 1)

    name_mock.assert_called_once_with("combo", 0, "Left Part")
    color_mock.assert_any_call("combo", 0, (0.0, 1.0, 0.0))
    color_mock.assert_any_call("combo", 1, None)


def test_thumbnail_rotation_and_reset_proxy_the_db_call(monkeypatch):
    mock = MagicMock()
    monkeypatch.setattr("control_me.model.shape_service.db.update_thumbnail_rotation", mock)

    svc = ShapeService()
    svc.set_thumbnail_rotation("circle", 60.0, -30.0)
    svc.reset_thumbnail("circle")

    assert mock.call_args_list[0].args == ("circle", 60.0, -30.0)
    assert mock.call_args_list[1].args == ("circle", None, None)
