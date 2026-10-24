"""Copy a control's shape onto other controls, and match control sizes."""
from __future__ import annotations

import maya.cmds as cmds

from control_me.logging_config import log
from control_me.maya.control import list_curve_shapes
from control_me.maya.operations._selection import selected_transforms
from control_me.maya.operations.cv_ops import scale_control_cvs
from control_me.maya.operations.mirror import _rebuild_mirror, shapes_match
from control_me.maya.operations.undo import undo_chunk


def _object_points(shape: str) -> list[list[float]]:
    """A shape's CV positions in its transform's object space."""
    cvs = cmds.ls(f"{shape}.cv[*]", flatten=True) or []
    return [list(cmds.xform(cv, query=True, objectSpace=True, translation=True))
            for cv in cvs]


def _copy_shape_onto(src: str, dst: str) -> bool:
    """Give ``dst`` ``src``'s curve shape (object space), keeping its nodes.

    When both share topology (``shapes_match``: curve count, degree, form,
    CV count and knots) the CVs are just moved, so connections -- a deformer
    included -- names and custom attrs on ``dst``'s shapes are untouched;
    otherwise the shapes are reshaped in place (see ``_rebuild_mirror``).
    Transform, pivot and colour of ``dst`` are left alone. Returns False when
    ``src`` has no curve shapes, or when ``dst`` needs a rebuild but is
    deformed (the rebuild would disconnect the deformer).
    """
    src_shapes = list_curve_shapes(cmds, src, visible_only=True)
    if not src_shapes:
        return False
    src_pts = [_object_points(s) for s in src_shapes]
    dst_shapes = list_curve_shapes(cmds, dst, visible_only=True)
    if shapes_match(src_shapes, dst_shapes):
        for d_sh, pts in zip(dst_shapes, src_pts):
            cvs = cmds.ls(f"{d_sh}.cv[*]", flatten=True) or []
            for cv, p in zip(cvs, pts):
                cmds.xform(cv, objectSpace=True, translation=p)
        return True
    return _rebuild_mirror(src, dst, src_pts, world=False)


def copy_shape_to_selected() -> tuple[int, int]:
    """Copy the LAST selected control's shape onto every other selected one.

    Select the targets first and the source last (Maya's usual parent
    order). One undo chunk. Returns ``(copied, skipped)``: how many controls
    received the shape, and how many were left alone (see
    ``_copy_shape_onto``). ``(0, 0)`` when fewer than two are selected.
    """
    sel = selected_transforms(cmds, long=True)
    if len(sel) < 2:
        return (0, 0)
    src, targets = sel[-1], sel[:-1]
    copied = 0
    with undo_chunk("Copy Control Shape"):
        for dst in targets:
            if _copy_shape_onto(src, dst):
                copied += 1
    log.debug("copy_shape_to_selected: %r -> %d control(s)", src, copied)
    return (copied, len(targets) - copied)


def _extent(node: str) -> float:
    """Largest object-space bounding-box side of a control's CVs."""
    pts = [p for s in list_curve_shapes(cmds, node, visible_only=True) for p in _object_points(s)]
    if not pts:
        return 0.0
    return max(
        max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3)
    )


def match_size_to_active() -> int:
    """Scale every selected control to the size of the LAST selected one.

    Size is the largest side of the control's CV bounding box; each target
    is scaled uniformly about its own centre. One undo chunk. Returns the
    number of controls scaled (``0`` when fewer than two are selected or the
    source is degenerate).
    """
    sel = selected_transforms(cmds, long=True)
    if len(sel) < 2:
        return 0
    target_size = _extent(sel[-1])
    if target_size <= 1e-9:
        return 0
    scaled = 0
    with undo_chunk("Match Control Size"):
        for node in sel[:-1]:
            size = _extent(node)
            if size > 1e-9:
                scale_control_cvs(node, target_size / size, from_center=True)
                scaled += 1
    return scaled
