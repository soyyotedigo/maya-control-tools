"""Selected-transforms resolution — shared by every operation that acts
on "the selected controls".
"""
from __future__ import annotations

from typing import Any


def selected_transforms(cmds: Any, long: bool = False) -> list[str]:
    """Every selected control's own TRANSFORM, promoting a selected shape
    to its parent instead of silently dropping it.

    Reported live: a user's real selection can land on a control's
    SHAPE node rather than its transform -- an Outliner row with shapes
    expanded, certain selection tools/scripts, a precise viewport click
    on the curve itself. Every operation here used to filter with plain
    ``cmds.ls(selection=True, transforms=True)``, which drops a
    shape-level selection outright rather than resolving it -- Replace
    Control (and every other selection-based action) then silently did
    nothing at all, reading as "I selected my controls and nothing
    happened", not as an error.

    Deduplicates (two selected shapes under the same transform collapse
    to one entry) while preserving selection order. ``long=True``
    matches ``cmds.ls``'s own kwarg -- pass it wherever the caller needs
    unambiguous full paths (e.g. before a ``cmds.select()`` that must
    survive a rename during the same operation).

    ``cmds`` is taken as a parameter, not imported here, so each caller
    passes its own already-imported module-level reference -- keeping
    ``patch("control_me.maya.operations.<module>.cmds", mock)`` (every
    existing test's own pattern) working unchanged, instead of also
    needing to patch this module's separate binding.
    """
    # objectsOnly: a selected component ("ctl.cv[0:7]") counts as its
    # control. Aztek's listRelatives refuses a component outright, and
    # Aztek leaves CVs selected after every move/rotate/scale of them.
    all_sel = cmds.ls(selection=True, objectsOnly=True, long=True) or []
    # The already-a-transform set: only a node that ISN'T in it (a shape)
    # needs the listRelatives hop below to find its parent. It must be
    # filtered AFTER the same objectsOnly conversion, because the hosts
    # convert a component differently: Maya turns "ctl.cv[0]" into the
    # shape, Aztek into the transform "ctl" itself. Without objectsOnly
    # here, Aztek's "ctl" was missing from this set, was taken for a
    # shape, and resolved to its PARENT -- Replace/colour on a CV
    # selection changed the control above, and edges of a mesh parented
    # under a control resolved to that control.
    xform_sel = set(
        cmds.ls(selection=True, objectsOnly=True, transforms=True, long=True) or []
    )
    transforms: list[str] = []
    seen: set[str] = set()
    for node in all_sel:
        if node in xform_sel:
            xform = node
        else:
            parents = cmds.listRelatives(node, parent=True, fullPath=True, type="transform") or []
            xform = parents[0] if parents else None
        if not xform or xform in seen:
            continue
        seen.add(xform)
        transforms.append(xform if long else xform.rsplit("|", 1)[-1])
    return transforms


def selection_has_curve_shapes(cmds: Any) -> bool:
    """True if the current Maya selection resolves (via ``selected_
    transforms``) to at least one transform carrying a nurbsCurve shape.

    Every CV-editing op (rotate/scale/move/center-on-pivot) already
    skips a selected transform with none, one at a time, logged at
    ``warning`` -- silent to anyone not watching the log. This is the
    cheap up-front check the UI needs instead, to grey those controls
    out rather than have them quietly do nothing. Short-circuits on the
    first match: only ever needs a yes/no, never the full list.
    """
    for node in selected_transforms(cmds, long=True):
        if cmds.listRelatives(node, shapes=True, type="nurbsCurve", fullPath=True):
            return True
    return False
