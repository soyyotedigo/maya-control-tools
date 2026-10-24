"""Per-control CV rotate/scale/move, CV snapshot/reset, and the drag sessions."""
from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

import maya.cmds as cmds

from control_me.logging_config import log
from control_me.maya.control import list_curve_shapes
from control_me.maya.operations._selection import selected_transforms
from control_me.maya.operations.undo import (
    close_undo_chunk,
    open_undo_chunk,
    undo_chunk,
)


def _skip_seen(shapes: List[str], seen: "set[str] | None") -> List[str]:
    """``shapes`` minus any instanced shape already in ``seen``.

    An instanced shape (one shape under several transforms) is listed once
    per parent, under a different DAG path each time, but its CVs exist only
    once. Ops that loop over the selection pass one shared ``seen`` set so
    such a shape is transformed once per call, not once per selected parent
    -- first selected parent wins. Only instanced shapes pay the UUID lookup.
    """
    if seen is None:
        return shapes
    unique: List[str] = []
    for sh in shapes:
        if len(cmds.listRelatives(sh, allParents=True) or []) > 1:
            key = (cmds.ls(sh, uuid=True) or [sh])[0]
            if key in seen:
                continue
            seen.add(key)
        unique.append(sh)
    return unique


def rotate_control_cvs(node: str, axis: str, degrees: float = 90.0,
                       *, seen: "set[str] | None" = None) -> None:
    """Rotate a control's curve CVs in its own object space.

    Moves only the CV points — the transform node, pivot, constraints, and
    connections are untouched.  Call repeatedly to cycle through orientations.

    Args:
        node:    Maya transform node name.
        axis:    Rotation axis: ``'x'``, ``'y'``, or ``'z'``.
        degrees: Amount to rotate (default 90°).
    """
    rx = degrees if axis == "x" else 0.0
    ry = degrees if axis == "y" else 0.0
    rz = degrees if axis == "z" else 0.0

    shapes = list_curve_shapes(cmds, node)
    if not shapes:
        log.warning("rotate_control_cvs: no nurbsCurve shapes on %r", node)
        return
    shapes = _skip_seen(shapes, seen)

    for sh in shapes:
        cvs = cmds.ls(f"{sh}.cv[*]", flatten=True) or []
        if cvs:
            cmds.rotate(rx, ry, rz, cvs, objectSpace=True, relative=True)

    log.debug("rotate_control_cvs: %r rotated %.0f° on %s", node, degrees, axis.upper())


def scale_control_cvs(node: str, factor: float, axes: str = "xyz",
                      from_center: bool = False,
                      *, seen: "set[str] | None" = None) -> None:
    """Scale a control's curve CVs in its own object space.

    Like ``rotate_control_cvs``, this moves only the CV points — the
    transform's scale stays at 1,1,1 and pivot/connections are untouched.

    Args:
        node:   Maya transform node name.
        factor: Scale multiplier (1.0 = no change).
        axes:   Which object-space axes to scale, as a string containing any
                of ``'x'`` / ``'y'`` / ``'z'`` (default ``"xyz"`` = uniform).
                Axes not listed are left at 1.0.
        from_center: When False (default) the CVs scale about the transform
                pivot. When True they scale about the control's own centroid
                (mean of every CV across its shapes), so the shape grows or
                shrinks in place even if the pivot sits off-shape.
    """
    sx = factor if "x" in axes else 1.0
    sy = factor if "y" in axes else 1.0
    sz = factor if "z" in axes else 1.0

    shapes = list_curve_shapes(cmds, node)
    if not shapes:
        log.warning("scale_control_cvs: no nurbsCurve shapes on %r", node)
        return
    shapes = _skip_seen(shapes, seen)

    if from_center:
        _scale_shapes_about_centroid(shapes, (sx, sy, sz))
    else:
        for sh in shapes:
            cvs = cmds.ls(f"{sh}.cv[*]", flatten=True) or []
            if cvs:
                cmds.scale(sx, sy, sz, cvs, objectSpace=True, relative=True)

    log.debug("scale_control_cvs: %r scaled by %.4f on %s (center=%s)",
              node, factor, (axes or "none").upper(), from_center)


def _read_cvs(shape: str, world_space: bool = False
               ) -> List[Tuple[float, float, float]]:
    """Every CV position of ``shape`` in one ``xform`` query.

    Same count and order as ``ls(shape.cv[*], flatten=True)`` -- a periodic
    curve's overlapping CVs are left out, unlike ``MFnNurbsCurve.cvPositions``.
    Measured in Maya 2026 on a 200-CV curve: 0.45 ms, against 6.9 ms for one
    query per CV.
    """
    space = {"worldSpace": True} if world_space else {"objectSpace": True}
    flat = cmds.xform(f"{shape}.cv[*]", query=True, translation=True,
                      **space) or []
    return [(flat[i], flat[i + 1], flat[i + 2]) for i in range(0, len(flat) - 2, 3)]


def _write_cvs(shape: str, positions: Sequence[Sequence[float]]) -> None:
    """Set every CV of ``shape`` to ``positions`` (object space) in one
    undoable ``setAttr`` -- 6.3 ms against 15.4 ms per-CV ``xform`` on a
    200-CV curve. Maya keeps a periodic curve's overlapping CVs in step."""
    if not positions:
        return
    flat = [v for p in positions for v in p]
    cmds.setAttr(f"{shape}.cv[0:{len(positions) - 1}]", *flat)


def _scale_shapes_about_centroid(shapes: list[str],
                                 scale: tuple[float, float, float],
                                 world_space: bool = False) -> None:
    """Scale every CV of ``shapes`` about their shared centroid.

    The centroid is the mean of all CV positions, read and written in
    object space by default or in world space with ``world_space``.
    Scaling about it keeps that point fixed, so the shapes resize in place.
    """
    positions = {sh: _read_cvs(sh, world_space) for sh in shapes}
    center = _centroid(positions)
    if center is None:
        return

    for sh, pts in positions.items():
        new = [tuple(c + (pv - c) * s for pv, c, s in zip(p, center, scale))
               for p in pts]
        if world_space:
            # setAttr only takes object space; a shared world centroid
            # (Scale Together) still writes CV by CV.
            for i, p in enumerate(new):
                cmds.xform(f"{sh}.cv[{i}]", worldSpace=True, translation=list(p))
        else:
            _write_cvs(sh, new)


def _centroid(positions: Dict[str, List[Tuple[float, float, float]]]
              ) -> "Tuple[float, float, float] | None":
    """Mean of every point across ``positions``; ``None`` when empty."""
    pts = [p for pl in positions.values() for p in pl]
    if not pts:
        return None
    n = len(pts)
    return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n,
            sum(p[2] for p in pts) / n)


def _scale_cvs_about_shared_world_centroid(
    nodes: list[str], scale: tuple[float, float, float]
) -> None:
    """Scale the CVs of every shape across ALL of ``nodes`` about one
    shared centroid, computed in world space so it means the same thing
    across controls that may each have their own object-space orientation
    or scale. The whole group resizes around its combined center rather
    than each control resizing about its own centroid independently.
    """
    all_shapes: list[str] = []
    seen: set[str] = set()
    for node in nodes:
        all_shapes.extend(_skip_seen(
            list_curve_shapes(cmds, node), seen))
    if all_shapes:
        _scale_shapes_about_centroid(all_shapes, scale, world_space=True)


def rotate_selected_cvs(axis: str, degrees: float) -> int:
    """Rotate the CVs of every selected Maya control by *degrees* on *axis*.

    Each call is its own undo chunk so Ctrl+Z undoes one step at a time.

    Args:
        axis:    Rotation axis: ``'x'``, ``'y'``, or ``'z'``.
        degrees: Signed rotation amount. Positive = +N°, negative = -N°.

    Returns:
        The number of transforms that were rotated (``0`` when nothing
        was selected).
    """
    sel = selected_transforms(cmds)
    if not sel:
        return 0
    direction = "+" if degrees > 0 else "-"
    with undo_chunk(f"Orient CV {direction}{axis.upper()}"):
        seen: set[str] = set()
        for node in sel:
            rotate_control_cvs(node, axis, degrees, seen=seen)
    return len(sel)


def scale_selected_cvs(factor: float, axes: str = "xyz",
                       from_center: bool = False,
                       scale_together: bool = False) -> int:
    """Scale the CVs of every selected Maya control by *factor*.

    ``axes`` selects which object-space axes are scaled (default ``"xyz"`` =
    uniform); e.g. ``"xz"`` scales X and Z and leaves Y unchanged.
    ``from_center`` pivots each control on its own CV centroid instead of its
    transform pivot. ``scale_together``, with 2+ controls selected, pivots
    the whole selection on one shared world-space centroid instead of each
    control independently — takes priority over ``from_center`` in that
    case; with a single control there is only one pivot either way.

    Returns the number of transforms that were scaled (``0`` when nothing
    was selected, when *factor* is effectively 1.0, or when ``axes`` is
    empty). The whole operation is wrapped in a single undo chunk, so one
    call = one Ctrl+Z.
    """
    if abs(factor - 1.0) < 1e-6 or not axes:
        return 0
    sel = selected_transforms(cmds)
    if not sel:
        return 0

    sx = factor if "x" in axes else 1.0
    sy = factor if "y" in axes else 1.0
    sz = factor if "z" in axes else 1.0

    chunk = "Scale CV" if axes == "xyz" else f"Scale CV {axes.upper()}"
    with undo_chunk(chunk):
        if scale_together and len(sel) > 1:
            _scale_cvs_about_shared_world_centroid(sel, (sx, sy, sz))
        else:
            seen: set[str] = set()
            for node in sel:
                scale_control_cvs(node, factor, axes=axes,
                                  from_center=from_center, seen=seen)
    return len(sel)


class _DragSession:
    """Shared undo-chunk lifecycle of the scale/move/rotate drag sessions.

    The chunk opens on one Qt event and closes on another, so it cannot be
    a context manager. Subclasses add ``start()`` (which calls
    ``_open_chunk``) and ``apply()``.
    """

    def __init__(self, nodes: List[str], axes: str) -> None:
        self._nodes = nodes
        self._axes = axes
        self._closed = False

    @staticmethod
    def _open_chunk(chunk_name: str) -> "List[str] | None":
        """Return the selected transforms and open the chunk, or ``None``
        when nothing is selected (so callers skip the chunk entirely)."""
        sel = selected_transforms(cmds)
        if not sel:
            return None
        open_undo_chunk(cmds, chunk_name)
        return sel

    def end(self) -> None:
        # Idempotent: the view closes a drag from more than one place
        # (slider release, and the panel being torn down mid-gesture), and
        # an unmatched closeChunk breaks Maya's undo queue just as badly as
        # a chunk left open.
        if self._closed:
            return
        self._closed = True
        close_undo_chunk(cmds)


class ScaleDragSession(_DragSession):
    """Group an entire scale-drag gesture under one undo chunk.

    Usage::

        session = ScaleDragSession.start()  # captures selection, opens chunk
        if session:
            session.apply(1.05)             # called per slider tick
            ...
            session.end()                   # closes chunk

    ``start()`` returns ``None`` if nothing is selected, so callers can
    skip the chunk overhead in that case.
    """

    def __init__(self, nodes: list[str], axes: str = "xyz",
                 from_center: bool = False,
                 scale_together: bool = False) -> None:
        super().__init__(nodes, axes)
        self._from_center = from_center
        self._scale_together = scale_together and len(nodes) > 1

    @classmethod
    def start(cls, axes: str = "xyz",
              from_center: bool = False,
              scale_together: bool = False) -> "ScaleDragSession | None":
        chunk = "Scale CV" if axes == "xyz" else f"Scale CV {axes.upper()}"
        sel = cls._open_chunk(chunk)
        if sel is None:
            return None
        return cls(sel, axes=axes, from_center=from_center,
                  scale_together=scale_together)

    def apply(self, factor: float) -> None:
        if abs(factor - 1.0) < 1e-6 or not self._axes:
            return
        if self._scale_together:
            sx = factor if "x" in self._axes else 1.0
            sy = factor if "y" in self._axes else 1.0
            sz = factor if "z" in self._axes else 1.0
            _scale_cvs_about_shared_world_centroid(self._nodes, (sx, sy, sz))
            return
        seen: set[str] = set()  # fresh per tick: each shape once per tick
        for node in self._nodes:
            scale_control_cvs(node, factor, axes=self._axes,
                              from_center=self._from_center, seen=seen)


# ---------------------------------------------------------------------------
# Move — offset CVs along the control's own object-space axes.
#
# Takes a combination ("x", "xz", "xyz") the same way scale does. It was
# one axis at a time originally, on the reasoning that a diagonal nudge is
# rarely what you want when pulling a control off a joint — true often
# enough, but not a reason to make the other case impossible, and having
# the two pickers behave differently was its own surprise.
# ---------------------------------------------------------------------------

def _axis_offset(distance: float, axes: str) -> Tuple[float, float, float]:
    """Turn a signed distance into an (x, y, z) delta over ``axes``.

    ``axes`` is any combination of x/y/z ("x", "xz", "xyz"); each named
    axis gets the full distance, so "xz" moves diagonally at 45 degrees
    rather than splitting the distance between them. An empty string is a
    no-op delta, which is how "the user unticked everything" arrives here.
    """
    unknown = set(axes) - {"x", "y", "z"}
    if unknown:
        raise ValueError(
            f"axes must be a combination of 'x', 'y', 'z', got {axes!r}"
        )
    return (
        distance if "x" in axes else 0.0,
        distance if "y" in axes else 0.0,
        distance if "z" in axes else 0.0,
    )


def move_control_cvs(node: str, distance: float, axes: str = "x",
                     *, seen: "set[str] | None" = None) -> None:
    """Offset a control's curve CVs along its own object-space axes.

    Like ``scale_control_cvs`` and ``rotate_control_cvs``, this moves only
    the CV points: the transform's own translate stays where it is, so the
    pivot, the connections driving it and any animation on it are all
    untouched. That is the whole point — moving the transform instead would
    be visible to the rig.

    Args:
        node:     Maya transform node name.
        distance: Signed offset in scene units. 0 is a no-op.
        axes:     Any combination of ``'x'``, ``'y'``, ``'z'`` in the
                  control's own space. Empty is a no-op.
    """
    if not axes:
        return
    dx, dy, dz = _axis_offset(distance, axes)

    shapes = list_curve_shapes(cmds, node)
    if not shapes:
        log.warning("move_control_cvs: no nurbsCurve shapes on %r", node)
        return
    shapes = _skip_seen(shapes, seen)

    for sh in shapes:
        cvs = cmds.ls(f"{sh}.cv[*]", flatten=True) or []
        if cvs:
            cmds.move(dx, dy, dz, cvs, objectSpace=True, relative=True)

    log.debug("move_control_cvs: %r moved %.4f on %s", node, distance, axes.upper())


# ---------------------------------------------------------------------------
# Center on pivot — put the shape back where the transform says it is.
#
# The panel's other answer to a shape sitting off its pivot is to move the
# PIVOT: create.py calls cmds.xform(centerPivots=True) on everything it
# builds. That works at creation time, when the control belongs to nobody.
# It stops being available the moment the control is rigged, because by then
# the pivot is what the animator rotates around and is usually constrained or
# driven -- so the shape is the only half still free to move.
#
# "Scale from center" exists for the same misalignment: scaling pivots on the
# transform, so an off-pivot shape flies away instead of resizing in place.
# This addresses the cause rather than working around it.
# ---------------------------------------------------------------------------

def center_control_cvs_on_pivot(node: str) -> bool:
    """Offset a control's CVs so their centroid lands on its rotate pivot.

    Like every other function here this moves only the CV points -- the
    transform's translate, its pivot, the connections driving it and any
    animation on it are untouched.

    The target is the rotate pivot read in object space, NOT the object
    origin. Those differ whenever a control carries a non-zero pivot (which
    is exactly what ``create.py``'s ``centerPivots=True`` produces), and
    centering on the origin there would move the shape somewhere the
    animator's rotation does not happen -- the opposite of what this is for.

    Returns True when CVs moved, False when the control has no curve shapes,
    no CVs, or is already centred.
    """
    shapes = list_curve_shapes(cmds, node)
    if not shapes:
        log.warning("center_control_cvs_on_pivot: no nurbsCurve shapes on %r", node)
        return False

    shape_cvs: Dict[str, List[str]] = {}
    sums = [0.0, 0.0, 0.0]
    total = 0
    for sh in shapes:
        cvs = cmds.ls(f"{sh}.cv[*]", flatten=True) or []
        shape_cvs[sh] = cvs
        for cv in cvs:
            pos = cmds.xform(cv, query=True, objectSpace=True, translation=True)
            sums[0] += pos[0]
            sums[1] += pos[1]
            sums[2] += pos[2]
            total += 1

    if total == 0:
        return False

    pivot = cmds.xform(node, query=True, objectSpace=True, rotatePivot=True)
    delta = [pivot[i] - sums[i] / total for i in range(3)]
    # Already there. Worth the check: without it every press writes an undo
    # entry that changes nothing, so Ctrl+Z appears to do nothing too.
    if max(abs(d) for d in delta) < 1e-9:
        log.debug("center_control_cvs_on_pivot: %r already centred", node)
        return False

    for cvs in shape_cvs.values():
        if cvs:
            cmds.move(delta[0], delta[1], delta[2], cvs,
                      objectSpace=True, relative=True)

    log.debug("center_control_cvs_on_pivot: %r moved by (%.4f, %.4f, %.4f)",
              node, *delta)
    return True


def center_selected_cvs_on_pivot() -> int:
    """Center every selected control's CVs on its own pivot.

    Each control goes to its OWN pivot -- there is no shared-centroid
    variant here the way scale has one, because the whole point is to make
    each shape agree with its own transform.

    Returns the number of controls actually moved. One undo chunk for the
    lot, so one Ctrl+Z puts them all back.
    """
    sel = selected_transforms(cmds)
    if not sel:
        return 0

    moved = 0
    with undo_chunk("Center CVs On Pivot"):
        for node in sel:
            if center_control_cvs_on_pivot(node):
                moved += 1
    return moved


# ---------------------------------------------------------------------------
# Pivot to shape — the inverse of center-on-pivot: leave the CVs where they
# are and bring the transform's pivot to their centroid instead.
#
# Uses the CV centroid, the same centre center_control_cvs_on_pivot uses,
# not Maya's Center Pivot (bounding-box centre), so the two buttons undo
# each other exactly. Moved with cmds.move on the pivot components, the
# way the interactive pivot tool does it: Maya compensates through
# rotatePivotTranslate/scalePivotTranslate, so nothing moves on screen.
# ---------------------------------------------------------------------------

def center_pivot_on_cvs(node: str) -> bool:
    """Move a control's rotate and scale pivots onto the centroid of its CVs.

    The CVs and the transform's translate/rotate/scale are untouched.
    Returns True when the pivot moved, False when the control has no curve
    shapes, no CVs, or its pivot already sits there.
    """
    shapes = list_curve_shapes(cmds, node)
    if not shapes:
        log.warning("center_pivot_on_cvs: no nurbsCurve shapes on %r", node)
        return False

    sums = [0.0, 0.0, 0.0]
    total = 0
    for sh in shapes:
        for cv in (cmds.ls(f"{sh}.cv[*]", flatten=True) or []):
            pos = cmds.xform(cv, query=True, worldSpace=True, translation=True)
            sums[0] += pos[0]
            sums[1] += pos[1]
            sums[2] += pos[2]
            total += 1
    if total == 0:
        return False

    center = [v / total for v in sums]
    pivot = cmds.xform(node, query=True, worldSpace=True, rotatePivot=True)
    # Same reason center_control_cvs_on_pivot checks: a no-op press would
    # still write an undo entry, and Ctrl+Z would appear to do nothing.
    if max(abs(center[i] - pivot[i]) for i in range(3)) < 1e-9:
        log.debug("center_pivot_on_cvs: %r already centred", node)
        return False

    cmds.move(center[0], center[1], center[2],
              f"{node}.scalePivot", f"{node}.rotatePivot",
              absolute=True, worldSpace=True)
    log.debug("center_pivot_on_cvs: %r pivot -> (%.4f, %.4f, %.4f)", node, *center)
    return True


def center_selected_pivots_on_cvs() -> int:
    """Move every selected control's pivot onto its own CV centroid.

    Returns the number of controls whose pivot moved. One undo chunk.
    """
    sel = selected_transforms(cmds)
    if not sel:
        return 0

    moved = 0
    with undo_chunk("Center Pivot On Shape"):
        for node in sel:
            if center_pivot_on_cvs(node):
                moved += 1
    return moved


def move_selected_cvs(distance: float, axes: str = "x") -> int:
    """Offset the CVs of every selected control by *distance* along *axes*.

    Returns the number of transforms moved (``0`` when nothing is selected,
    no axis is picked, or the distance is effectively zero). Wrapped in a
    single undo chunk, so one call = one Ctrl+Z.
    """
    if abs(distance) < 1e-9 or not axes:
        return 0
    sel = selected_transforms(cmds)
    if not sel:
        return 0

    with undo_chunk(f"Move CV {axes.upper()}"):
        seen: set[str] = set()
        for node in sel:
            move_control_cvs(node, distance, axes=axes, seen=seen)
    return len(sel)


class MoveDragSession(_DragSession):
    """Group an entire move-drag gesture under one undo chunk.

    The scale counterpart of this is ``ScaleDragSession``; the two differ
    only in what they apply, because the drag lifecycle is the same
    problem: the chunk opens on one Qt event and closes on another, so it
    cannot be a context manager.

    ``start()`` returns ``None`` when nothing is selected, so callers can
    skip the chunk entirely in that case.
    """

    @classmethod
    def start(cls, axes: str = "x") -> "MoveDragSession | None":
        sel = cls._open_chunk(f"Move CV {axes.upper()}")
        if sel is None:
            return None
        return cls(sel, axes=axes)

    def apply(self, distance: float) -> None:
        """Offset by *distance*, relative to wherever the last tick left it."""
        if abs(distance) < 1e-9 or not self._axes:
            return
        seen: set[str] = set()
        for node in self._nodes:
            move_control_cvs(node, distance, axes=self._axes, seen=seen)


# ---------------------------------------------------------------------------
# Rotate — free-angle CV rotation, the slider counterpart of Scale and Move.
#
# The Orient buttons (rotate_control_cvs above) turn a shape in 90° steps
# with cmds.rotate and leave the pivot to Maya. A slider needs any angle,
# and needs to say what it turns AROUND, the same choice Scale offers:
# the transform's pivot by default, or the shape's own CV centroid. Done
# by hand in object space so that pivot is exactly the one asked for.
# Several axes at once ("zy", "xyz") apply the same angle around each in
# turn, X then Y then Z -- requested live, after this shipped as one axis at
# a time.
# ---------------------------------------------------------------------------

def _rotate_point(p: Sequence[float], center: Sequence[float],
                  axis: str, cos_a: float, sin_a: float) -> List[float]:
    """Rotate ``p`` about ``center`` around ``axis`` (right-handed, like Maya)."""
    x, y, z = p[0] - center[0], p[1] - center[1], p[2] - center[2]
    if axis == "x":
        y, z = y * cos_a - z * sin_a, y * sin_a + z * cos_a
    elif axis == "y":
        x, z = x * cos_a + z * sin_a, -x * sin_a + z * cos_a
    else:
        x, y = x * cos_a - y * sin_a, x * sin_a + y * cos_a
    return [x + center[0], y + center[1], z + center[2]]


def rotate_control_cvs_around(node: str, axes: str, degrees: float,
                              from_center: bool = False,
                              *, seen: "set[str] | None" = None) -> None:
    """Rotate a control's CVs by any angle around object-space axes.

    Like every other function here this moves only the CV points -- the
    transform's rotate, its pivot and whatever drives it are untouched.

    Args:
        node:        Maya transform node name.
        axes:        Any combination of ``'x'``, ``'y'``, ``'z'`` in the
                     control's own space, applied in X, Y, Z order whatever
                     order they are written in. Empty is a no-op.
        degrees:     Signed angle, around each axis. 0 is a no-op.
        from_center: Turn around the shape's own CV centroid instead of the
                     transform's rotate pivot (see ``scale_control_cvs``).
    """
    unknown = set(axes) - {"x", "y", "z"}
    if unknown:
        raise ValueError(f"axes must be a combination of 'x', 'y', 'z', got {axes!r}")
    order = [ax for ax in "xyz" if ax in axes]
    if not order or abs(degrees) < 1e-9:
        return
    shapes = list_curve_shapes(cmds, node)
    if not shapes:
        log.warning("rotate_control_cvs_around: no nurbsCurve shapes on %r", node)
        return
    shapes = _skip_seen(shapes, seen)

    positions = {sh: _read_cvs(sh) for sh in shapes}
    centroid = _centroid(positions)
    if centroid is None:
        return

    if from_center:
        center = centroid
    else:
        piv = cmds.xform(node, query=True, objectSpace=True, rotatePivot=True)
        center = (piv[0], piv[1], piv[2])

    rad = math.radians(degrees)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    for sh, pts in positions.items():
        new: List[List[float]] = []
        for p in pts:
            q = list(p)
            for ax in order:
                q = _rotate_point(q, center, ax, cos_a, sin_a)
            new.append(q)
        _write_cvs(sh, new)

    log.debug("rotate_control_cvs_around: %r rotated %.4f° on %s (center=%s)",
              node, degrees, axes.upper(), from_center)


def rotate_selected_cvs_around(degrees: float, axes: str = "y",
                               from_center: bool = False) -> int:
    """Rotate every selected control's CVs by *degrees* around *axes*.

    Returns the number of controls rotated (``0`` when nothing is selected,
    no axis is picked, or the angle is effectively zero). One undo chunk.
    """
    if abs(degrees) < 1e-9 or not axes:
        return 0
    sel = selected_transforms(cmds)
    if not sel:
        return 0
    with undo_chunk(f"Rotate CV {axes.upper()}"):
        seen: set[str] = set()
        for node in sel:
            rotate_control_cvs_around(node, axes, degrees,
                                      from_center=from_center, seen=seen)
    return len(sel)


class RotateDragSession(_DragSession):
    """Group an entire rotate-drag gesture under one undo chunk.

    Same lifecycle as ``ScaleDragSession`` / ``MoveDragSession``: the chunk
    opens on slider press and closes on release, two separate Qt events.
    ``start()`` returns ``None`` when nothing is selected.
    """

    def __init__(self, nodes: List[str], axes: str = "y",
                 from_center: bool = False) -> None:
        super().__init__(nodes, axes)
        self._from_center = from_center

    @classmethod
    def start(cls, axes: str = "y",
              from_center: bool = False) -> "RotateDragSession | None":
        sel = cls._open_chunk(f"Rotate CV {axes.upper()}")
        if sel is None:
            return None
        return cls(sel, axes=axes, from_center=from_center)

    def apply(self, degrees: float) -> None:
        """Rotate by *degrees*, relative to wherever the last tick left it."""
        if abs(degrees) < 1e-9 or not self._axes:
            return
        seen: set[str] = set()
        for node in self._nodes:
            rotate_control_cvs_around(node, self._axes, degrees,
                                      from_center=self._from_center, seen=seen)


# A snapshot maps shape-name → list of (x, y, z) CV positions in object space.
# Uses typing aliases (not ``dict[...]``) so the module imports on Python 3.7
# (Maya 2022), where subscripting builtin generics at runtime is unsupported.
CvSnapshot = Dict[str, List[Tuple[float, float, float]]]


def snapshot_cv_positions(node: str) -> CvSnapshot:
    """Capture object-space CV positions for every nurbsCurve shape on ``node``.

    The result can be passed back to ``restore_cv_positions`` later to undo
    any number of subsequent CV-level edits (scale, rotate, etc.).
    """
    shapes = list_curve_shapes(cmds, node)
    snapshot: CvSnapshot = {}
    for sh in shapes:
        snapshot[sh] = _read_cvs(sh)
    return snapshot


def restore_cv_positions(
    node: str, snapshot: CvSnapshot, axes: str = "xyz"
) -> None:
    """Restore CV positions previously captured by ``snapshot_cv_positions``.

    With ``axes`` ``"xyz"`` every CV is restored to its full snapshot
    position. Pass a subset (e.g. ``"x"`` or ``"xz"``) to restore only those
    object-space components, leaving the other axes at their current values —
    the counterpart to a gated scale.

    Silently skips shapes whose CV count no longer matches the snapshot
    (e.g. the curve was rebuilt), logging a warning instead of raising.
    """
    idxs = [i for i, a in enumerate("xyz") if a in axes]
    if not idxs:
        return
    full = (len(idxs) == 3)
    for sh, positions in snapshot.items():
        current = _read_cvs(sh)
        if len(current) != len(positions):
            log.warning(
                "restore_cv_positions: CV count mismatch on %r "
                "(snapshot=%d, current=%d) — skipping",
                sh, len(positions), len(current),
            )
            continue
        if full:
            _write_cvs(sh, list(positions))
            continue
        merged = []
        for cur, pos in zip(current, positions):
            point = list(cur)
            for i in idxs:
                point[i] = pos[i]
            merged.append(point)
        _write_cvs(sh, merged)


def ensure_snapshots_for_selection(snapshots: dict[str, CvSnapshot]) -> None:
    """For every selected transform, add an entry to ``snapshots`` if missing.

    Mutates ``snapshots`` in place. Use this before applying a scale/rotate
    so that a later reset can restore the original CV positions.

    Existing entries are validated: if the shape nodes on a transform have
    changed since the snapshot was taken (e.g. Replace Control was called),
    the stale entry is discarded and re-captured.
    """
    sel = selected_transforms(cmds)
    for node in sel:
        if node in snapshots:
            current_shapes = set(
                list_curve_shapes(cmds, node)
            )
            if set(snapshots[node].keys()) != current_shapes:
                del snapshots[node]
        if node not in snapshots:
            snapshots[node] = snapshot_cv_positions(node)


def reset_selected_cvs(
    snapshots: dict[str, CvSnapshot],
    axes: str = "xyz",
) -> int:
    """Restore CV positions of every selected transform that has a snapshot.

    ``axes`` ``"xyz"`` restores the full snapshot position; pass a subset
    (e.g. ``"x"`` or ``"xz"``) to restore only those object-space components.

    Returns the number of nodes restored (``0`` when no snapshot matches or
    ``axes`` is empty). Whole operation is one undo chunk. Nodes without an
    entry in ``snapshots`` are silently skipped.
    """
    if not axes:
        return 0
    sel = selected_transforms(cmds)
    targets = [n for n in sel if n in snapshots]
    if not targets:
        return 0
    chunk = "Reset Scale" if axes == "xyz" else f"Reset Scale {axes.upper()}"
    with undo_chunk(chunk):
        for node in targets:
            restore_cv_positions(node, snapshots[node], axes=axes)
    return len(targets)
