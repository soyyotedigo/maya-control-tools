"""Reading and writing a curve's CV positions, without the selection.

Every CV edit ControlMe makes is computed and written here with ``setAttr``
rather than done with ``cmds.move``/``rotate``/``scale`` on the CVs. In
Aztek (a Maya-based application) those commands select the CVs they act on
-- dragging a Fine adjust bar showed the control in component mode the whole
drag -- and they do not even agree with Maya there: measured on a rotated
control with offset pivots, Aztek's object-space ``move`` went in another
direction, its ``scale`` used the CV centroid and its ``rotate`` yet another
point. Done by hand, both hosts get Maya's result and the selection is
never touched.

``cmds`` is a parameter, as in ``_selection.py``: each caller passes its own
module-level reference, so the tests' per-module ``cmds`` patch applies.
"""
from __future__ import annotations

from typing import Any, List, Sequence, Tuple

Point = Tuple[float, float, float]


def read_cvs(cmds: Any, shape: str, world_space: bool = False) -> List[Point]:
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


def write_cvs(cmds: Any, shape: str, positions: Sequence[Sequence[float]]) -> None:
    """Set every CV of ``shape`` to ``positions`` (object space) in one
    undoable ``setAttr`` -- 6.3 ms against 15.4 ms per-CV ``xform`` on a
    200-CV curve. Maya keeps a periodic curve's overlapping CVs in step."""
    if not positions:
        return
    flat = [v for p in positions for v in p]
    cmds.setAttr(f"{shape}.cv[0:{len(positions) - 1}]", *flat)


def offset_cvs(cmds: Any, shapes: Sequence[str], delta: Sequence[float]) -> None:
    """Add ``delta`` (object space) to every CV of ``shapes`` -- what
    ``cmds.move(*delta, cvs, objectSpace=True, relative=True)`` does in Maya."""
    dx, dy, dz = delta
    for sh in shapes:
        write_cvs(cmds, sh, [(p[0] + dx, p[1] + dy, p[2] + dz)
                             for p in read_cvs(cmds, sh)])


def object_pivot(cmds: Any, node: str, which: str) -> Point:
    """``node``'s ``"rotatePivot"`` or ``"scalePivot"`` in object space --
    the space its CVs are read and written in. Maya's own ``rotate`` of the
    CVs turns them about the first, its ``scale`` about the second."""
    p = cmds.xform(node, query=True, objectSpace=True, **{which: True})
    return (p[0], p[1], p[2])
