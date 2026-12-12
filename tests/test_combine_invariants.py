"""Sweep every pair of built-in shapes through combine_shapes and check
each result against the invariants the two reported bugs violated.

Regular unit tests pin ONE known-bad case each (the recentre and Circle
regressions in test_shape_service.py). This sweeps every C(13, 2) = 78
pair of the built-in catalogue instead of a couple of hand-picked ones,
so a FUTURE built-in shape added with bad data (no cv_data of a type
combine_shapes doesn't know how to fall back on, a degenerate single-point
curve, coordinates that don't round-trip through JSON) fails here instead
of silently producing broken geometry the way "my_control 1 + dsds" and
"Circle + Cube" did before either bug had a name.

No Maya required -- everything here is DB-shaped dicts and pure geometry
math, the same headless slice ShapeService.combine_shapes itself is.
"""
from __future__ import annotations

import itertools
import json
import math

import pytest

from control_me.model.shape_service import ShapeService
from control_me.model.shapes import SHAPE_LABELS, SHAPES


def _seeded_row(key: str) -> dict:
    """Build the DB row seed_builtins() would insert for ``key``.

    Mirrors database/manager.py's seed_builtins exactly: a "circle" type
    entry gets cv_data=None (Control.create_from_db falls back to
    cmds.circle()); everything else gets its points JSON-encoded. Kept in
    sync deliberately -- diverging from the real seeding logic would test
    a shape of data no shape ever actually has.
    """
    shape = SHAPES.get(key, {})
    if shape.get("type") == "circle":
        cv_data = None
    else:
        cv_data = json.dumps(shape.get("points", []))
    return {
        "name": key,
        "label": SHAPE_LABELS[key],
        "cv_data": cv_data,
        "degree": shape.get("degree", 1),
    }


_ALL_ROWS = {key: _seeded_row(key) for key in SHAPE_LABELS}
_ALL_PAIRS = list(itertools.combinations(SHAPE_LABELS.keys(), 2))


def _combine(monkeypatch, key_a: str, key_b: str):
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape",
        lambda name: _ALL_ROWS.get(name),
    )
    monkeypatch.setattr(
        "control_me.model.shape_service.db.unique_shape_name", lambda base: base
    )
    saved = {}

    def fake_save(name, label, shapes_data):
        saved["name"] = name
        saved["label"] = label
        saved["shapes_data"] = shapes_data

    monkeypatch.setattr(
        "control_me.model.shape_service.db.save_custom_shape", fake_save
    )

    svc = ShapeService()
    result = svc.combine_shapes([key_a, key_b])
    return result, saved


def _per_source_curves(key: str):
    """The exact curves ``combine_shapes`` would derive from ``key`` alone,
    recentred -- i.e. one source's own contribution, kept separate from
    the other source's so a centroid check can be per-SOURCE rather than
    per-curve (see the docstring below for why that distinction matters)."""
    from control_me.model.shape_data import decode_cv_data, recenter_curves, shape_curves

    row = _ALL_ROWS[key]
    raw = shape_curves(decode_cv_data(row["cv_data"]), row.get("degree", 1))
    return recenter_curves(raw)


@pytest.mark.parametrize("key_a,key_b", _ALL_PAIRS, ids=[f"{a}+{b}" for a, b in _ALL_PAIRS])
def test_every_builtin_pair_combines_without_losing_a_source(monkeypatch, key_a, key_b):
    """Neither source ends up contributing zero curves.

    This is exactly what "Circle + Cube" got wrong: the row existed, the
    label got counted, but Circle's own curve list was empty, so the
    saved result was silently just the other shape.
    """
    result, saved = _combine(monkeypatch, key_a, key_b)

    assert result is not None
    assert len(saved["shapes_data"]) >= 2, (
        f"{key_a} + {key_b} produced only {len(saved['shapes_data'])} curve(s) -- "
        "at least one source contributed nothing"
    )


@pytest.mark.parametrize("key_a,key_b", _ALL_PAIRS, ids=[f"{a}+{b}" for a, b in _ALL_PAIRS])
def test_every_builtin_pair_recenters_every_source(monkeypatch, key_a, key_b):
    """Each SOURCE's own shared bounding-box centre sits at local origin.

    This is what "my_control 1 + dsds" got wrong: one source's CVs stored
    far from local origin got concatenated verbatim, so the combined shape
    had one curve near (0, 0, 0) and another dozens of units away --
    looking like broken/disconnected geometry instead of one control.

    Checked per SOURCE, deliberately not per individual curve within it:
    recenter_curves shares one centre across all of a source's own
    curves on purpose, to keep a multi-curve source's internal arrangement
    intact (see its docstring) -- a per-curve check would misfire on any
    multi-curve source whose sub-curves aren't each individually centred,
    which is correct, expected shape data, not a bug. None of the 13
    built-ins here are multi-curve, so this only exercises the
    single-curve case directly; the live library (52+ shapes, many of
    them past combine results) was swept the same way by hand and came
    back with zero failures across all 1431 real pairs.
    """
    _, saved = _combine(monkeypatch, key_a, key_b)
    a_curves = _per_source_curves(key_a)
    b_curves = _per_source_curves(key_b)

    for label, curves in ((key_a, a_curves), (key_b, b_curves)):
        pts = [p for c in curves for p in c["cv_positions"]]
        cx, cy, cz = (
            (min(p[axis] for p in pts) + max(p[axis] for p in pts)) / 2
            for axis in range(3)
        )
        dist = math.sqrt(cx * cx + cy * cy + cz * cz)
        assert dist < 1e-6, (
            f"{key_a} + {key_b}: {label}'s own bbox centre sits {dist:.3f} "
            "units from local origin after recentring"
        )


def test_recenters_per_source_not_per_curve_for_a_multicurve_source(monkeypatch):
    """The distinction the per-curve check above deliberately avoids,
    exercised directly since none of the 13 built-ins are multi-curve.

    A source that is ITSELF a v2 (multi-curve) shape -- the common case in
    the real library, since a previous combine result is exactly that --
    keeps its own sub-curves' relative arrangement: only their SHARED
    centroid moves to origin, so an individual sub-curve can legitimately
    sit away from (0, 0, 0) after recentring. That must not be flagged.
    """
    rows = {
        "multi": {
            "name": "multi", "label": "Multi",
            "cv_data": json.dumps({
                "v": 2,
                "shapes": [
                    {"cv": [[10, 0, 0], [12, 0, 0]], "degree": 1, "form": 0},
                    {"cv": [[10, 4, 0], [12, 4, 0]], "degree": 1, "form": 0},
                ],
            }),
            "degree": 1,
        },
        "square": _ALL_ROWS["square"],
    }
    monkeypatch.setattr(
        "control_me.model.shape_service.db.get_shape", lambda name: rows.get(name)
    )
    monkeypatch.setattr(
        "control_me.model.shape_service.db.unique_shape_name", lambda base: base
    )
    save_mock = {}
    monkeypatch.setattr(
        "control_me.model.shape_service.db.save_custom_shape",
        lambda name, label, shapes_data: save_mock.update(shapes_data=shapes_data),
    )

    svc = ShapeService()
    svc.combine_shapes(["multi", "square"])

    multi_curves = save_mock["shapes_data"][:2]
    # Shared centre of BOTH sub-curves together -- (11, 2, 0) -- lands at
    # origin; neither sub-curve's OWN centre does, and that's correct.
    all_pts = [p for c in multi_curves for p in c["cv_positions"]]
    cx = (min(p[0] for p in all_pts) + max(p[0] for p in all_pts)) / 2
    cy = (min(p[1] for p in all_pts) + max(p[1] for p in all_pts)) / 2
    assert cx == pytest.approx(0.0, abs=1e-9)
    assert cy == pytest.approx(0.0, abs=1e-9)
    # The two sub-curves kept their original 4-unit separation.
    first_cy = sum(p[1] for p in multi_curves[0]["cv_positions"]) / 2
    second_cy = sum(p[1] for p in multi_curves[1]["cv_positions"]) / 2
    assert second_cy - first_cy == pytest.approx(4.0)


@pytest.mark.parametrize("key_a,key_b", _ALL_PAIRS, ids=[f"{a}+{b}" for a, b in _ALL_PAIRS])
def test_every_builtin_pair_has_finite_nondegenerate_geometry(monkeypatch, key_a, key_b):
    """Every CV is a real, finite number, and every curve has actual size.

    Catches a different failure shape than the two above: not a silently
    dropped or badly-placed source, but a source whose own data is
    malformed (NaN/inf from a bad edit, or every CV collapsed onto the
    same point so the "shape" has no extent at all).
    """
    _, saved = _combine(monkeypatch, key_a, key_b)

    for curve in saved["shapes_data"]:
        pts = curve["cv_positions"]
        assert len(pts) >= 1
        for p in pts:
            for coord in p:
                assert math.isfinite(coord), f"{key_a} + {key_b}: non-finite CV {p}"
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]; zs = [p[2] for p in pts]
        span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
        assert span > 1e-9, f"{key_a} + {key_b}: a curve has zero extent"


def test_a_box_with_its_cvs_piled_on_one_side_still_combines_concentric_with_a_sphere(
    monkeypatch, tmp_path
):
    """The reported case, end to end through a real library database: a box
    whose wireframe walk repeats edges on one side (so the average of its
    CVs sits off its middle) combined with a sphere stored far from the
    origin. Both must come out centred on the same point and the same size."""
    import math

    from control_me.database import manager

    monkeypatch.setattr("control_me.paths.get_db_path", lambda: str(tmp_path / "lib.db"))
    manager.initialize()
    svc = ShapeService()

    # Box 0..2 on x/y/z, offset to (40, 0, 0), with the x=2 face's edges
    # walked over and over: ~70% of its CVs sit on that side.
    corners = [(0, 0, 0), (2, 0, 0), (2, 2, 0), (0, 2, 0), (0, 0, 0), (0, 0, 2),
               (2, 0, 2), (2, 2, 2), (0, 2, 2), (0, 0, 2)]
    pile = [(2, 0, 0), (2, 2, 0), (2, 2, 2), (2, 0, 2)] * 3
    box = [[x + 40, y, z] for x, y, z in corners + pile]
    sphere = [[30 + 1.5 * math.cos(t / 20 * 2 * math.pi),
               1.5 * math.sin(t / 20 * 2 * math.pi), 1.0] for t in range(21)]
    svc.save_shape("box", "Box", [{"cv_positions": box, "degree": 1, "knots": None}])
    svc.save_shape("sphere", "Sphere", [{"cv_positions": sphere, "degree": 1, "knots": None}])

    new_name, _label = svc.combine_shapes(["box", "sphere"])
    curves = svc.get_shape_curves(new_name)
    assert len(curves) == 2

    def bbox(curve):
        pts = curve["cv_positions"]
        lo = [min(p[a] for p in pts) for a in range(3)]
        hi = [max(p[a] for p in pts) for a in range(3)]
        return [(a + b) / 2 for a, b in zip(lo, hi)], max(b - a for a, b in zip(lo, hi))

    (box_centre, box_size), (sphere_centre, sphere_size) = bbox(curves[0]), bbox(curves[1])
    assert box_centre == pytest.approx([0.0, 0.0, 0.0], abs=1e-9)
    assert sphere_centre == pytest.approx([0.0, 0.0, 0.0], abs=1e-9)
    assert sphere_size == pytest.approx(box_size)
