"""Tests for shape_data.py -- no Maya required."""
from __future__ import annotations

import json

import pytest

from control_me.model.shape_data import (
    _DEFAULT_CIRCLE_CURVE,
    encode_cv_data,
    join_curves,
    multi_curve_payload,
    recenter_curves,
    shape_curves,
)


def _curve(cv_positions, degree=1, form=0, color=None):
    curve = {"cv_positions": cv_positions, "degree": degree, "form": form}
    if color:
        curve["color"] = color
    return curve


# ---------------------------------------------------------------------------
# shape_curves
# ---------------------------------------------------------------------------

def test_bare_list_becomes_one_open_curve():
    result = shape_curves([[0, 0, 0], [1, 0, 0]], degree=1)
    assert result == [{
        "cv_positions": [[0, 0, 0], [1, 0, 0]],
        "degree": 1,
        "knots": None,
        "form": 0,
    }]


def test_v1_wrapper_carries_its_form_flag():
    result = shape_curves({"v": 1, "cv": [[0, 0, 0], [1, 1, 0]], "form": 1}, degree=1)
    assert result == [{
        "cv_positions": [[0, 0, 0], [1, 1, 0]],
        "degree": 1,
        "knots": None,
        "form": 1,
    }]


def test_v2_wrapper_flattens_to_one_dict_per_sub_curve():
    result = shape_curves({
        "v": 2,
        "shapes": [
            {"cv": [[0, 0, 0]], "degree": 1, "form": 0},
            {"cv": [[1, 0, 0]], "degree": 3, "form": 2, "knots": [1, 2, 3]},
        ],
    })
    assert len(result) == 2
    assert result[1] == {
        "cv_positions": [[1, 0, 0]], "degree": 3, "knots": [1, 2, 3], "form": 2,
        "color": None, "name": None,
    }


def test_none_returns_the_default_circle_not_nothing():
    """Regression test: ``cv_data is None`` means "the built-in circle" --
    the same meaning ``Control.create_from_db``'s ``cv_raw is None`` branch
    already gives it (falls back to ``cmds.circle()``) -- not "no geometry".

    ``combine_shapes`` used to read this as an empty curve list, so
    combining "Circle" with anything silently dropped the circle: a
    "Circle + Cube" result that was actually just the cube.
    """
    result = shape_curves(None)

    assert result == [_DEFAULT_CIRCLE_CURVE]
    # Periodic, matching a real circle -- not an open/linear approximation.
    assert result[0]["form"] == 2
    assert result[0]["degree"] == 3
    assert len(result[0]["cv_positions"]) == 11
    assert len(result[0]["knots"]) == 13


def test_default_circle_curve_is_not_mutated_by_callers():
    """Each call must return its own list/dict -- ``recenter_curves`` (the
    one real caller, via ``combine_shapes``) builds new dicts rather than
    mutating in place, but this guards the contract regardless of caller."""
    first = shape_curves(None)
    first[0]["form"] = 999

    second = shape_curves(None)

    assert second[0]["form"] == 2


# ---------------------------------------------------------------------------
# recenter_curves
# ---------------------------------------------------------------------------

def test_recenter_shifts_the_shared_bbox_centre_to_origin():
    curves = [{"cv_positions": [[10, 0, 0], [12, 0, 0]], "degree": 1}]

    result = recenter_curves(curves)

    assert result == [{"cv_positions": [[-1.0, 0.0, 0.0], [1.0, 0.0, 0.0]], "degree": 1}]


def test_recenter_keeps_multiple_curves_in_the_same_source_aligned():
    """Two sub-curves of ONE source share a single centre, so recentring
    translates them together rather than each to its own local origin --
    that would tear apart a multi-curve control's internal arrangement."""
    curves = [
        {"cv_positions": [[10, 0, 0]], "degree": 1},
        {"cv_positions": [[12, 0, 0]], "degree": 1},
    ]

    result = recenter_curves(curves)

    # Shared centre is (11, 0, 0) -- both curves shift by the same amount,
    # preserving the original 2-unit gap between them.
    assert result[0]["cv_positions"] == [[-1.0, 0.0, 0.0]]
    assert result[1]["cv_positions"] == [[1.0, 0.0, 0.0]]


def test_recenter_uses_the_bbox_centre_not_the_average_of_the_cvs():
    """Reported live (a sphere "desfasada a la derecha" beside a box): a
    wireframe walked as one curve repeats the edges it bridges, so its CVs
    pile up on one side. The average of the CVs follows the pile; the
    visible middle -- the bounding box's -- does not."""
    # A 0..1 box edge-walk with the x=1 face's corners repeated three
    # extra times: average x is ~0.7, but the box spans 0..1.
    points = [[0, 0, 0], [0, 1, 0], [1, 0, 0], [1, 1, 0], [1, 0, 0], [1, 1, 0],
              [1, 0, 0], [1, 1, 0], [1, 0, 0], [1, 1, 0]]
    result = recenter_curves([{"cv_positions": points, "degree": 1}])

    xs = [p[0] for p in result[0]["cv_positions"]]
    ys = [p[1] for p in result[0]["cv_positions"]]
    assert (min(xs), max(xs)) == (-0.5, 0.5)
    assert (min(ys), max(ys)) == (-0.5, 0.5)


def test_recenter_of_empty_curves_is_a_no_op():
    assert recenter_curves([]) == []


def test_recenter_does_not_mutate_the_input():
    curves = [{"cv_positions": [[10, 0, 0]], "degree": 1}]

    recenter_curves(curves)

    assert curves[0]["cv_positions"] == [[10, 0, 0]]


# ---------------------------------------------------------------------------
# join_curves
# ---------------------------------------------------------------------------

def test_join_two_touching_curves_merges_the_seam_into_one_cv():
    a = _curve([[0, 0, 0], [1, 0, 0]])
    b = _curve([[1, 0, 0], [2, 0, 0]])

    result = join_curves([a, b])

    assert result.ok
    assert result.curve["cv_positions"] == [[0, 0, 0], [1, 0, 0], [2, 0, 0]]
    assert result.curve["degree"] == 1
    assert result.curve["form"] == 0


def test_join_reorders_and_reorients_curves_given_out_of_order():
    a = _curve([[0, 0, 0], [1, 0, 0]])
    b = _curve([[1, 0, 0], [2, 0, 0]])
    c = _curve([[3, 0, 0], [2, 0, 0]])  # reversed relative to the chain

    result = join_curves([c, a, b])

    assert result.ok
    # Either direction along the chain is an equally correct join -- which
    # of the two loose ends the walk happens to start from isn't defined.
    expected = [[0, 0, 0], [1, 0, 0], [2, 0, 0], [3, 0, 0]]
    assert result.curve["cv_positions"] in (expected, list(reversed(expected)))


def test_join_a_single_curve_is_an_error():
    result = join_curves([_curve([[0, 0, 0], [1, 0, 0]])])

    assert not result.ok
    assert "at least two" in result.error.lower()


def test_join_curves_that_dont_touch_is_an_error():
    a = _curve([[0, 0, 0], [1, 0, 0]])
    b = _curve([[10, 0, 0], [11, 0, 0]])

    result = join_curves([a, b])

    assert not result.ok
    assert "connected" in result.error.lower()


def test_join_curves_that_dont_touch_names_the_isolated_curve_and_its_gap():
    """Reported live: the error should say WHY, not just "not
    connected" -- a curve genuinely isolated from every other endpoint
    now gets its own nearest-gap distance in the message."""
    a = _curve([[0, 0, 0], [1, 0, 0]])
    b = _curve([[10, 0, 0], [11, 0, 0]])

    result = join_curves([a, b])

    assert "curve 0 is 9 units" in result.error
    assert "curve 1 is 9 units" in result.error


def test_join_default_tolerance_bridges_a_real_small_capture_gap():
    """Reported live ("my_control16" in Maya, 3 curves selected, only 2
    should have joined but none did): a fixed 1e-3 absolute tolerance
    rejected two curves actually meant to touch, sitting 0.066 units
    apart -- ~5% of the shape's own ~1.235 bounding size, nothing on a
    real capture. The default is now relative to the curves' own
    bounding size instead of a fixed number, specifically so this join
    succeeds without the caller passing a custom tolerance."""
    left = _curve([
        [0.0569, 147.266, -1.7831],
        [-0.3769, 147.577, -2.4722],
    ])
    right = _curve([
        [-0.0079, 147.254, -1.7813],  # 0.066 units from left's first CV
        [-0.4106, 147.219, -1.7205],
    ])

    result = join_curves([left, right])

    assert result.ok


def test_join_default_tolerance_still_rejects_a_genuinely_separate_piece():
    """Same real shape as the test above, plus its actual third curve --
    genuinely ~0.49 units away (~40% of the shape's size), comfortably
    outside the relative default tolerance that bridges the 5%, real
    gap between the other two."""
    left = _curve([
        [0.0569, 147.266, -1.7831],
        [-0.3769, 147.577, -2.4722],
    ])
    right = _curve([
        [-0.0079, 147.254, -1.7813],
        [-0.4106, 147.219, -1.7205],
    ])
    far = _curve([
        [0.8244, 147.731, -2.58],
        [0.0765, 147.754, -2.5284],
    ])

    result = join_curves([left, right, far])

    assert not result.ok
    assert "curve 2" in result.error


def test_join_three_linear_curves_meeting_at_one_point_walks_the_branch():
    """A Y-junction can't be one end-to-end chain, but linear curves fall
    back to an Euler walk: one curve that visits every segment, retracing
    one of them -- invisible on a degree-1 curve, silhouette unchanged."""
    a = _curve([[0, 0, 0], [1, 0, 0]])
    b = _curve([[1, 0, 0], [2, 0, 0]])
    branch = _curve([[1, 0, 0], [1, 1, 0]])

    result = join_curves([a, b, branch])

    assert result.ok
    pts = [tuple(p) for p in result.curve["cv_positions"]]
    steps = {frozenset(s) for s in zip(pts, pts[1:])}
    assert steps == {
        frozenset({(0, 0, 0), (1, 0, 0)}),
        frozenset({(1, 0, 0), (2, 0, 0)}),
        frozenset({(1, 0, 0), (1, 1, 0)}),
    }


def test_join_three_cubic_curves_meeting_at_one_point_is_still_a_branch_error():
    """Re-walking a cubic curve would distort it, so no Euler fallback."""
    a = _curve([[0, 0, 0], [0.3, 0, 0], [0.6, 0, 0], [1, 0, 0]], degree=3)
    b = _curve([[1, 0, 0], [1.3, 0, 0], [1.6, 0, 0], [2, 0, 0]], degree=3)
    branch = _curve([[1, 0, 0], [1, 0.3, 0], [1, 0.6, 0], [1, 1, 0]], degree=3)

    result = join_curves([a, b, branch])

    assert not result.ok
    assert "branch" in result.error.lower()


def test_join_linear_curves_does_not_weld_close_but_separate_vertices():
    """The Euler fallback welds no wider than half the shortest segment, so
    a dense wireframe keeps every vertex (the chain's 10%-of-size default
    would fuse these two 0.05-apart vertices)."""
    star = [
        _curve([[0, 0, 0], [0.05, 0, 0]]),
        _curve([[0, 0, 0], [0, 1, 0]]),
        _curve([[0, 0, 0], [0, 0, 1]]),
        _curve([[0.05, 0, 0], [1, 0, 0]]),
    ]

    result = join_curves(star)

    assert result.ok
    assert [0.05, 0, 0] in result.curve["cv_positions"]


def test_join_a_closed_linear_curve_walks_it_into_the_result():
    a = _curve([[0, 0, 0], [1, 0, 0]])
    closed = _curve([[1, 0, 0], [2, 0, 0], [2, 1, 0]], form=1)

    result = join_curves([a, closed])

    assert result.ok
    assert len(result.curve["cv_positions"]) == 5  # 4 segments, none retraced


def test_join_a_closed_cubic_curve_is_an_error():
    a = _curve([[0, 0, 0], [0.3, 0, 0], [0.6, 0, 0], [1, 0, 0]], degree=3)
    closed = _curve([[1, 0, 0], [2, 0, 0], [2, 1, 0], [1, 1, 0]], degree=3, form=2)

    result = join_curves([a, closed])

    assert not result.ok
    assert "closed" in result.error.lower()


def test_join_curves_of_different_degree_is_an_error():
    a = _curve([[0, 0, 0], [1, 0, 0]], degree=1)
    b = _curve([[1, 0, 0], [2, 0, 0]], degree=3)

    result = join_curves([a, b])

    assert not result.ok
    assert "degree" in result.error.lower()


def test_join_a_closed_loop_of_open_linear_curves_becomes_one_closed_polyline():
    """Three open curves chaining back around have no loose end for the
    chain join; the linear fallback walks the loop and ends where it began."""
    a = _curve([[0, 0, 0], [1, 0, 0]])
    b = _curve([[1, 0, 0], [1, 1, 0]])
    c = _curve([[1, 1, 0], [0, 0, 0]])

    result = join_curves([a, b, c])

    assert result.ok
    pts = result.curve["cv_positions"]
    assert len(pts) == 4 and pts[0] == pts[-1]


def test_join_keeps_the_shared_color_when_every_curve_matches():
    a = _curve([[0, 0, 0], [1, 0, 0]], color=(1.0, 0.0, 0.0))
    b = _curve([[1, 0, 0], [2, 0, 0]], color=(1.0, 0.0, 0.0))

    result = join_curves([a, b])

    assert result.ok
    assert result.curve["color"] == (1.0, 0.0, 0.0)


def test_join_drops_color_when_curves_disagree():
    a = _curve([[0, 0, 0], [1, 0, 0]], color=(1.0, 0.0, 0.0))
    b = _curve([[1, 0, 0], [2, 0, 0]], color=(0.0, 1.0, 0.0))

    result = join_curves([a, b])

    assert result.ok
    assert result.curve["color"] is None


# ---------------------------------------------------------------------------
# encode_cv_data / multi_curve_payload
# ---------------------------------------------------------------------------

# Exact JSON the old hand-written encoders (database.manager.save_custom_shape
# and ImageView's curve placeholders) produced -- stored rows must not change.
@pytest.mark.parametrize("curves,expected", [
    ([_curve([(0, 0, 0), (1, 0, 0)])],
     "[[0, 0, 0], [1, 0, 0]]"),
    ([_curve([(0, 0, 0), (1, 0, 0), (0, 1, 0)], form=1)],
     '{"v": 1, "cv": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "form": 1}'),
    ([_curve([(0, 0, 0), (1, 0, 0)], degree=1),
      dict(_curve([(2, 0, 0), (3, 0, 0)], degree=3, form=2, color=(1, 0, 0)),
           knots=[0, 1], name="tip")],
     '{"v": 2, "shapes": ['
     '{"cv": [[0, 0, 0], [1, 0, 0]], "degree": 1, "knots": null, "form": 0}, '
     '{"cv": [[2, 0, 0], [3, 0, 0]], "degree": 3, "knots": [0, 1], "form": 2, '
     '"color": [1, 0, 0], "name": "tip"}]}'),
])
def test_encode_matches_the_stored_format(curves, expected):
    assert encode_cv_data(curves) == expected


@pytest.mark.parametrize("curves", [
    [_curve([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]])],
    [_curve([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], form=1)],
    [_curve([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]]),
     _curve([[2.0, 0.0, 0.0], [3.0, 0.0, 0.0]], degree=3, form=2, color=(0.5, 0.5, 1.0))],
])
def test_shape_curves_reads_back_what_encode_writes(curves):
    decoded = shape_curves(json.loads(encode_cv_data(curves)), degree=1)
    assert [c["cv_positions"] for c in decoded] == [c["cv_positions"] for c in curves]
    assert [c["form"] for c in decoded] == [c.get("form", 0) for c in curves]
    assert [c.get("color") for c in decoded] == [
        tuple(c["color"]) if c.get("color") else None for c in curves
    ]


def test_multi_curve_payload_only_returns_v2():
    v2 = encode_cv_data([_curve([(0, 0, 0)]), _curve([(1, 0, 0)])])
    assert multi_curve_payload(v2)["v"] == 2
    assert multi_curve_payload(encode_cv_data([_curve([(0, 0, 0)])])) is None
    assert multi_curve_payload(None) is None
    assert multi_curve_payload("not json") is None


# ---------------------------------------------------------------------------
# same_topology -- the one rule Mirror, Copy Shape and snapshots share
# ---------------------------------------------------------------------------

def _topo_curve(degree=3, form=0, cvs=8, knots="default"):
    if knots == "default":
        knots = [float(k) for k in range(cvs + degree - 1)]
    return {"degree": degree, "form": form, "cv_positions": [(0, 0, 0)] * cvs,
            "knots": knots}


def test_same_topology_accepts_identical_curves():
    from control_me.model.shape_data import same_topology

    assert same_topology([_topo_curve(), _topo_curve(degree=1, cvs=4)],
                         [_topo_curve(), _topo_curve(degree=1, cvs=4)])


@pytest.mark.parametrize("other", [
    _topo_curve(degree=1),                                   # same CV count, linear
    _topo_curve(form=2),                                     # periodic vs open
    _topo_curve(cvs=9),
    _topo_curve(knots=[0, 0, 0, 1, 2, 3, 4, 5, 5, 5]),       # non-uniform knots
])
def test_same_topology_rejects_any_difference_in_the_topo_curve(other):
    """Mirror compared CV counts only: a linear curve with as many CVs as a
    cubic one passed, and the mirrored control kept the wrong degree."""
    from control_me.model.shape_data import same_topology

    assert not same_topology([_topo_curve()], [other])


def test_same_topology_rejects_a_different_number_of_curves():
    from control_me.model.shape_data import same_topology

    assert not same_topology([_topo_curve()], [_topo_curve(), _topo_curve()])


def test_same_topology_tolerates_float_noise_in_knots():
    from control_me.model.shape_data import same_topology

    noisy = _topo_curve(knots=[k + 1e-9 for k in _topo_curve()["knots"]])
    assert same_topology([_topo_curve()], [noisy])


def test_same_topology_compares_knots_only_when_both_sides_have_them():
    """A cmds fallback read (no OpenMaya) has no real knot vector."""
    from control_me.model.shape_data import same_topology

    assert same_topology([_topo_curve()], [_topo_curve(knots=None)])
