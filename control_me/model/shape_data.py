"""Helpers for encoding and decoding shape data stored in the database.

Removes repeated json.loads / json.dumps calls scattered across views
and operations code.
"""
from __future__ import annotations

import json
from dataclasses import dataclass


def shape_labels(shapes: list[dict]) -> dict[str, str]:
    """Return an ordered ``{name: label}`` dict for shape records."""
    return {s["name"]: s["label"] for s in shapes}


def decode_color(raw) -> tuple[float, float, float] | None:
    """Decode a DB color value to an (r, g, b) float tuple or None.

    Handles JSON strings, already-decoded lists/tuples, and None.
    """
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)):
        return tuple(raw)
    return tuple(json.loads(raw))


def encode_color(rgb: tuple) -> str:
    """Encode an (r, g, b) float tuple to a JSON string for DB storage."""
    return json.dumps(list(rgb))


# The one built-in with no persisted cv_data: "Circle" is deliberately
# built via cmds.circle() at creation time instead (Control.create_from_db's
# ``cv_raw is None`` branch), for a mathematically exact round curve rather
# than a small linear-CV approximation like Square/Cube get. Every OTHER
# consumer of a shape's data goes through that circle-creation fallback --
# combine_shapes is the one that reads cv_data directly, so it silently
# contributed nothing for Circle: "Circle + Cube" saved as just a cube.
#
# This is the captured object-space output of that exact cmds.circle() call
# (radius 1, normal (0,1,0)) via Control.get_all_shapes_data() -- 11 CVs and
# 13 knots, not the 8 CVs cmds.ls('.cv[*]') shows, because a periodic curve's
# OpenMaya representation wraps the first `degree` CVs onto the end and its
# knot vector is sized to match. Verified by feeding it straight back through
# Control.create_from_db and comparing to a live circle: identical arc length
# (6.279381...) and bounding box. A knot vector NOT captured this way (e.g.
# a naive 0..n-1 sequence for the 8 distinct points) fails outright --
# cmds.curve(periodic=True, ...) is strict about the wrapped CV/knot pairing.
_DEFAULT_CIRCLE_CURVE = {
    "cv_positions": [
        (0.7836116249, 0.0, -0.7836116249),
        (0.0, 0.0, -1.1081941876),
        (-0.7836116249, 0.0, -0.7836116249),
        (-1.1081941876, 0.0, 0.0),
        (-0.7836116249, 0.0, 0.7836116249),
        (0.0, 0.0, 1.1081941876),
        (0.7836116249, 0.0, 0.7836116249),
        (1.1081941876, 0.0, 0.0),
        (0.7836116249, 0.0, -0.7836116249),
        (0.0, 0.0, -1.1081941876),
        (-0.7836116249, 0.0, -0.7836116249),
    ],
    "degree": 3,
    "knots": [-2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0],
    "form": 2,
}


def decode_cv_data(raw) -> list | dict | None:
    """Decode cv_data from a DB raw value to a Python object.

    Handles:
      - None            → None
      - list / dict     → returned as-is (already decoded)
      - JSON string     → parsed and returned
    """
    if raw is None:
        return None
    if isinstance(raw, (list, dict)):
        return raw
    return json.loads(raw)


def encode_cv_data(curves: list[dict]) -> str:
    """Encode ``shape_curves``-style curve dicts as stored ``cv_data`` JSON.

    The inverse of ``shape_curves``, and the only writer of the format: one
    open curve is a bare CV list, one closed/periodic curve the
    ``{"v": 1, ...}`` wrapper, and several curves ``{"v": 2, "shapes": ...}``.
    A single curve's degree and knots live in the row's own columns, so only
    the v2 form stores them per curve.
    """
    if len(curves) == 1:
        first = curves[0]
        cv_pts = [list(pt) for pt in first["cv_positions"]]
        form = first.get("form", 0)
        if form:
            return json.dumps({"v": 1, "cv": cv_pts, "form": form})
        return json.dumps(cv_pts)
    return json.dumps({
        "v": 2,
        "shapes": [
            {
                "cv":     [list(pt) for pt in s["cv_positions"]],
                "degree": s.get("degree", 1),
                "knots":  s.get("knots"),
                "form":   s.get("form", 0),
                # Omitted entirely rather than written as null when
                # absent, so an old shape's JSON (saved before this
                # key existed) and a curve with no override look
                # identical -- shape_curves() reads either as None.
                **({"color": list(s["color"])} if s.get("color") else {}),
                **({"name": s["name"]} if s.get("name") else {}),
            }
            for s in curves
        ],
    })


def multi_curve_payload(raw) -> dict | None:
    """The decoded ``{"v": 2, "shapes": [...]}`` dict of a multi-curve
    shape, for editing its curves in place; ``None`` for any single-curve
    form or unreadable data."""
    try:
        data = decode_cv_data(raw)
    except (TypeError, ValueError):
        return None
    if isinstance(data, dict) and data.get("v") == 2:
        return data
    return None


def recenter_curves(curves: list[dict]) -> list[dict]:
    """Return copies of ``curves`` shifted so the centre of their SHARED
    bounding box sits at local origin, preserving every curve's position
    relative to the others.

    The BOUNDING-BOX centre, not the average of the CVs. The average counts
    every CV equally, so a shape whose CVs are unevenly spread -- a mesh
    wireframe walked as one curve repeats the edges it has to bridge, and
    which ones depends on the order Maya hands the edges over -- gets an
    "average" that can sit well off its visible middle (measured on a
    polyCube: up to 17% of its size). Combine then left that source
    off-centre against the others, which read as a shape drifting to one
    side (reported live: a sphere "un poco desfasada a la derecha" beside
    a box). The bounding-box centre is what ``drop_controls_at_origin`` and
    ``centerPivots`` already use, so a source recentred on it lines up with
    how the finished control will be centred.

    A library shape's CVs are stored exactly as captured -- ``create_control_
    from_curves`` copies a scene curve's object-space CVs verbatim, with no
    guarantee its own transform origin was anywhere near the geometry (a
    control living high up in a rig, e.g., commonly is not). Every path that
    puts a shape back into a scene compensates for this at that point:
    ``drop_controls_at_origin`` explicitly re-centers on drop, and
    ``Control.create_from_db`` + ``centerPivots=True`` puts the PIVOT on the
    geometry regardless of where the CVs sit relative to local (0, 0, 0). A
    shape used on its own always looks right because of that compensation.

    ``combine_shapes`` is the one caller that concatenates several sources'
    raw CV data into a single new shape with no such step afterward -- so a
    combine of a normal shape with one of these off-origin ones juxtaposed
    a curve near (0, 0, 0) against another ~130 units away, looking like
    broken/disconnected geometry rather than a merged control. Call this on
    each SOURCE's own curves before concatenating, so every source
    contributes centred at its own origin the same way it would look if
    dropped alone -- multi-curve sources keep their internal arrangement,
    since the centre is shared across all of that source's curves.
    """
    all_points = [p for c in curves for p in c["cv_positions"]]
    if not all_points:
        return curves
    cx, cy, cz = (
        (min(p[axis] for p in all_points) + max(p[axis] for p in all_points)) / 2
        for axis in range(3)
    )

    return [
        {
            **c,
            "cv_positions": [
                [p[0] - cx, p[1] - cy, p[2] - cz] for p in c["cv_positions"]
            ],
        }
        for c in curves
    ]


def bounding_size(curves: list[dict]) -> float:
    """Return the largest single-axis span (X, Y, or Z) across ``curves``.

    Used as the "size" of a shape for combine's cross-source normalization
    below -- simpler and more predictable than a bounding-sphere radius,
    since it matches what a user visually reads as "how big is this thing".
    """
    all_points = [p for c in curves for p in c["cv_positions"]]
    if not all_points:
        return 0.0
    spans = [
        max(p[axis] for p in all_points) - min(p[axis] for p in all_points)
        for axis in range(3)
    ]
    return max(spans)


def scale_curves(curves: list[dict], factor: float) -> list[dict]:
    """Return copies of ``curves`` with every CV scaled by ``factor`` about
    local origin. Callers recenter first so this keeps the shared centroid
    fixed at (0, 0, 0) instead of dragging it off-center.
    """
    return [
        {
            **c,
            "cv_positions": [
                [p[0] * factor, p[1] * factor, p[2] * factor]
                for p in c["cv_positions"]
            ],
        }
        for c in curves
    ]


def curve_count(cv_data, degree: int = 1) -> int:
    """How many curves a shape's stored ``cv_data`` represents.

    Accepts either form ``decode_cv_data`` does (a raw JSON string, or an
    already-decoded list/dict) -- a thin wrapper over ``shape_curves`` for
    callers that only need the count, e.g. main_view.py deciding which
    library rows get the Sub-shapes arrow over a whole library's already-
    fetched shape dicts, with no extra DB round trip per shape.
    """
    return len(shape_curves(decode_cv_data(cv_data), degree))


def shape_curves(cv_data, degree: int = 1) -> list[dict]:
    """Normalize any stored cv_data shape into a flat list of curve dicts.

    A shape is stored in one of three forms — a bare list of CVs (the
    original single-curve format), a ``{"v": 1, ...}`` wrapper that adds a
    closed/periodic flag, or a ``{"v": 2, "shapes": [...]}`` wrapper for
    several curves in one control. This collapses all three into the
    ``[{"cv_positions", "degree", "knots", "form"}, ...]`` shape that
    ``save_custom_shape``'s ``shapes_data`` parameter expects — the same
    per-curve dict ``Control.create_from_db`` builds Maya curves from.
    Curves from a v2 source also carry an optional ``"color"`` (an
    (r, g, b) tuple, or None) when that individual curve has its own
    override, and an optional ``"name"`` (or None) when it's been named
    through the Sub-shapes context menu -- every other source format
    returns dicts with no "color"/"name" keys at all, so callers read them
    with ``.get(...)``.

    Used to combine two or more library shapes into one: decode each
    source with this, concatenate the resulting lists, and save that as a
    new multi-curve (v2) shape.

    ``cv_data is None`` means "the default circle" (see
    ``_DEFAULT_CIRCLE_CURVE``) rather than "no geometry" -- that is the
    established meaning everywhere else a shape's data is read, and
    returning an empty list here instead used to make Combine silently
    drop the circle from its result.
    """
    if cv_data is None:
        return [dict(_DEFAULT_CIRCLE_CURVE)]
    if isinstance(cv_data, dict) and cv_data.get("v") == 2:
        return [
            {
                "cv_positions": s["cv"],
                "degree": s.get("degree", degree),
                "knots": s.get("knots"),
                "form": s.get("form", 0),
                # Per-curve color override -- set only on curves that
                # carry their own (see combine_shapes in shape_service.py,
                # the one writer of this). Absent/None elsewhere; every
                # reader treats it as "use the shape's own overall color".
                "color": tuple(s["color"]) if s.get("color") else None,
                # Per-curve display name, e.g. from the Sub-shapes context
                # menu (main_view.py). Absent/None on any curve nobody has
                # named yet -- callers fall back to "Shape N" for display.
                "name": s.get("name"),
            }
            for s in cv_data["shapes"]
        ]
    if isinstance(cv_data, dict) and cv_data.get("v") == 1:
        return [{
            "cv_positions": cv_data["cv"],
            "degree": degree,
            "knots": None,
            "form": cv_data.get("form", 0),
        }]
    # Bare list -- the original single-curve format. cv_data is None was
    # already handled above, so this is the only shape left.
    return [{
        "cv_positions": cv_data,
        "degree": degree,
        "knots": None,
        "form": 0,
    }]


@dataclass
class JoinCurvesResult:
    """Result of ``join_curves`` -- either the merged curve, or a
    user-facing reason it couldn't be built. Follows the same ok/error
    convention as ``control_creation.py``'s ``ControlCreationResult``
    rather than raising, since every caller needs to show ``error`` in a
    QMessageBox, not handle an exception."""

    ok: bool
    curve: dict | None = None
    error: str | None = None
    # Set only when the failure was specifically "some curves are too far
    # apart to count as touching" -- the smallest tolerance that would
    # actually bridge every disconnected curve found, with a small margin
    # so the retry doesn't land exactly on the boundary. Lets a caller
    # offer "retry allowing gaps up to X" as one contextual choice for
    # THIS join attempt, rather than a standing setting that would
    # silently loosen every future join too. None for every other failure
    # (branch point, degree mismatch, closed curve) -- a bigger tolerance
    # wouldn't fix any of those.
    suggested_tolerance: float | None = None


def _endpoints(curve: dict) -> tuple[list, list]:
    pts = curve["cv_positions"]
    return pts[0], pts[-1]


def _distance(a, b) -> float:
    return sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5


def join_curves(curves: list[dict], tolerance: float | None = None) -> JoinCurvesResult:
    """Merge 2+ curves that touch into one continuous curve.

    Linear curves go through an Euler-trail walk
    (``edge_paths.merge_linear_polylines``) that also handles branches,
    closed loops and whole wireframes -- e.g. a sphere captured as one curve
    per edge.  Connecting stretches may be traced twice, which is invisible
    on a degree-1 curve, so the silhouette is unchanged.  Any other case,
    and any linear set that doesn't come out as ONE curve, goes through the
    end-to-end chain join (``_join_chain``), which also produces the
    user-facing error (with its retry tolerance).  Cubic curves never take
    the Euler path: re-walking them would distort the shape.
    """
    if len(curves) >= 2 and all(curve.get("degree", 1) == 1 for curve in curves):
        joined = _join_linear(curves, tolerance)
        if joined is not None:
            return joined
    return _join_chain(curves, tolerance)


def _join_linear(curves: list[dict], tolerance: float | None) -> JoinCurvesResult | None:
    """Euler-walk linear curves into one; None when they form 2+ pieces."""
    from control_me.model.edge_paths import merge_linear_polylines

    if tolerance is None:
        tolerance = max(1e-4, bounding_size(curves) * 0.1)
    polylines = []
    for curve in curves:
        cvs = [tuple(p) for p in curve["cv_positions"]]
        if curve.get("form") and cvs[0] != cvs[-1]:
            cvs.append(cvs[0])  # closed/periodic: walk back to the start
        polylines.append(cvs)
    # Weld no wider than half the shortest segment: the chain's 10%-of-size
    # default would fuse neighbouring vertices of a dense wireframe (a
    # sphere's pole) and collapse real edges, deforming the shape.
    shortest = min(
        (_distance(a, b) for line in polylines for a, b in zip(line, line[1:]) if a != b),
        default=tolerance,
    )
    paths = merge_linear_polylines(polylines, min(tolerance, shortest * 0.5))
    if len(paths) != 1:
        return None
    path = paths[0]
    # Deterministic direction: start from the first curve's first CV when
    # the walk ends there instead.
    if _distance(path[-1], polylines[0][0]) < _distance(path[0], polylines[0][0]):
        path.reverse()

    colors = {tuple(curve["color"]) if curve.get("color") else None for curve in curves}
    return JoinCurvesResult(
        ok=True,
        curve={
            "cv_positions": [list(p) for p in path],
            "degree": 1,
            "knots": None,
            "form": 0,
            "color": colors.pop() if len(colors) == 1 else None,
            "name": None,
        },
    )


def _join_chain(curves: list[dict], tolerance: float | None = None) -> JoinCurvesResult:
    """Merge 2+ open curves that touch end-to-end into one continuous
    curve, requested live for tidying up rig control icons captured as
    several separate curve pieces ("tengo varias shapes sueltas... que
    las junte en una sola curva").

    Deliberately narrow, not a general NURBS-attach: every curve must
    share the same degree (no re-parameterizing), none may be closed or
    periodic (an open chain has exactly two loose ends; a closed curve
    has none to attach), and the pieces must form a single unbranched
    chain -- three or more curve-ends meeting at the same point can't be
    represented by one 1-D curve at all, so that's reported as an error
    rather than silently picking two of the three at random. Two pieces
    that don't touch anywhere are reported as not connected rather than
    silently joined with a straight jump between them.

    The seam between two joined curves keeps only ONE of the two
    (near-)coincident endpoint CVs -- the earlier curve's -- rather than
    both, since attaching is meant to erase the seam, not leave a
    zero-length segment sitting on it.

    ``tolerance`` defaults to a FRACTION of the curves' own combined
    bounding size, not a fixed absolute number -- a real Maya capture's
    "touching" endpoints are essentially never exactly coincident, and
    how far apart is still "the same point" scales with the shape
    (a 0.001-unit gap is nothing on a 100-unit control, everything on
    a 0.01-unit one). Confirmed live on a real 3-curve shape: the two
    pieces actually meant to join sat 0.066 apart (~5% of that shape's
    ~1.235 bounding size) while a genuinely separate third piece sat
    0.49+ away (~40%) -- comfortably on opposite sides of the 10% used
    here, which is why a fixed 1e-3 rejected the real join outright.
    """
    if tolerance is None:
        tolerance = max(1e-4, bounding_size(curves) * 0.1)
    if len(curves) < 2:
        return JoinCurvesResult(ok=False, error="Select at least two curves to join.")
    for curve in curves:
        if curve.get("form"):
            return JoinCurvesResult(
                ok=False,
                error="Can't join a closed curve -- only open curves can be attached end-to-end.",
            )
    degrees = {curve.get("degree", 1) for curve in curves}
    if len(degrees) > 1:
        return JoinCurvesResult(
            ok=False, error="Selected curves must all share the same degree to join."
        )
    degree = degrees.pop()

    n = len(curves)
    # Per-ENDPOINT adjacency first, not per-curve: a Y-junction (three
    # curves meeting at one shared point) still gives every curve only
    # two curve-level neighbors overall -- same count a plain 3-piece
    # chain has -- so counting neighbors per curve can't tell them apart.
    # What's actually invalid is a single endpoint touched by more than
    # one OTHER curve's endpoint, regardless of how many neighbors the
    # curve has in total.
    touching: list[list[set]] = [[set(), set()] for _ in range(n)]
    for i in range(n):
        for e, pi in enumerate(_endpoints(curves[i])):
            for j in range(n):
                if j == i:
                    continue
                if any(_distance(pi, pj) <= tolerance for pj in _endpoints(curves[j])):
                    touching[i][e].add(j)

    if any(len(touches) > 1 for ends in touching for touches in ends):
        return JoinCurvesResult(
            ok=False,
            error="These curves branch at one point -- can't join more than two ends at the same spot.",
        )

    def _not_connected_error() -> JoinCurvesResult:
        # Named with each disconnected curve's actual nearest gap (not
        # just "not connected") so a real near-miss -- a curve a hair
        # past ``tolerance`` -- is diagnosable instead of a dead end:
        # requested live ("entiendo que hay una pequena separacion,
        # podemos ver porque"). A curve that DOES have a neighbor but
        # still isn't reachable (e.g. two separate 2-curve pairs) has
        # nothing more specific to report than the plain message.
        isolated = [i for i, neighbors in enumerate(links) if not neighbors]
        if not isolated:
            return JoinCurvesResult(
                ok=False,
                error="These curves aren't all connected end-to-end into a single chain.",
            )

        def _nearest_gap(i: int) -> float:
            return min(
                _distance(pi, pj)
                for pi in _endpoints(curves[i])
                for j in range(n) if j != i
                for pj in _endpoints(curves[j])
            )

        gaps = {i: _nearest_gap(i) for i in isolated}
        detail = "; ".join(
            f"curve {i} is {gaps[i]:.4g} units from its nearest "
            f"endpoint (tolerance is {tolerance:.4g})"
            for i in isolated
        )
        # The largest gap sets the floor: a tolerance has to cover every
        # isolated curve at once, not just the closest one. +5% so the
        # retry doesn't land exactly on the measured distance, which
        # floating-point rounding could still reject.
        suggested = max(gaps.values()) * 1.05
        return JoinCurvesResult(
            ok=False,
            error=(
                "These curves aren't all connected end-to-end into a "
                f"single chain -- {detail}."
            ),
            suggested_tolerance=suggested,
        )

    links = [touching[i][0] | touching[i][1] for i in range(n)]
    chain_ends = [i for i, neighbors in enumerate(links) if len(neighbors) <= 1]
    if len(chain_ends) != 2:
        # 0 ends means every curve has exactly 2 neighbors -- a closed
        # loop of open curves, not something an open curve can represent.
        # Anything else with the wrong count means some curves sit apart
        # from the rest, unconnected to the chain.
        return _not_connected_error()

    order = [chain_ends[0]]
    prev, current = None, chain_ends[0]
    while len(order) < n:
        nexts = [i for i in links[current] if i != prev]
        if not nexts or nexts[0] in order:
            return _not_connected_error()
        prev, current = current, nexts[0]
        order.append(current)

    merged: list = []
    seam: list | None = None
    for position, curve_i in enumerate(order):
        pts = list(curves[curve_i]["cv_positions"])
        if position == 0:
            if n > 1:
                next_curve = curves[order[1]]
                if not any(
                    _distance(pts[-1], p) <= tolerance for p in _endpoints(next_curve)
                ):
                    pts.reverse()
        else:
            if _distance(pts[0], seam) > tolerance:
                pts.reverse()
            pts = pts[1:]  # drop the CV that duplicates the previous seam
        merged.extend(pts)
        seam = merged[-1]

    colors = {tuple(curve["color"]) if curve.get("color") else None for curve in curves}
    color = colors.pop() if len(colors) == 1 else None

    return JoinCurvesResult(
        ok=True,
        curve={
            "cv_positions": merged,
            "degree": degree,
            "knots": None,
            "form": 0,
            "color": color,
            "name": None,
        },
    )


def same_topology(a: list[dict], b: list[dict], tolerance: float = 1e-6) -> bool:
    """Whether two lists of curve dicts describe the same curve structure.

    Curve by curve: degree, form, CV count and knot vector must all match --
    only the CV *positions* may differ. This is the test for "the CVs can
    just be moved", shared by Mirror, Copy Shape and snapshot loads. CV
    count alone is not enough: a linear and a cubic curve can have the same
    number of CVs and still be different curves.

    Knots are compared only when both sides carry them (a ``cmds`` fallback
    read has none), within *tolerance* to absorb float noise.
    """
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if (x.get("degree"), x.get("form")) != (y.get("degree"), y.get("form")):
            return False
        if len(x.get("cv_positions") or []) != len(y.get("cv_positions") or []):
            return False
        kx, ky = x.get("knots"), y.get("knots")
        if kx is not None and ky is not None:
            if len(kx) != len(ky) or any(abs(p - q) > tolerance for p, q in zip(kx, ky)):
                return False
    return True
