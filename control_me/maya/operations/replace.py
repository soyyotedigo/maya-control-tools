"""Shape replacement — swap a control's curve shape with a library shape,
preserving its size, offset, and orientation.

The control's own curve shape nodes are kept and only their geometry is
rewritten. In a rig the shape is more than a drawing: an IK/FK switch hides
a control by driving its shape's ``visibility``, a control box drives
``overrideVisibility``, and builders hang attributes on it. Deleting the
shape and parenting a new one cut all of that, and Maya then also deleted
the utility nodes (``reverse``...) that fed nothing else.
"""
from __future__ import annotations

import maya.cmds as cmds

from control_me.logging_config import log
from control_me.maya import color, om2_utils
from control_me.maya.control import Control, list_curve_shapes
from control_me.maya.curve_swap import CurveIsDriven, driven_reason, swap_curves
from control_me.maya.operations import _cv_io
from control_me.maya.operations._geometry import ORIENT, flat_axis
from control_me.maya.operations._selection import selected_transforms
from control_me.maya.operations.mirror import side_of
from control_me.maya.operations.undo import undo_chunk


def _rig_name_reasons(node: str) -> list[str]:
    """Why ``node``'s name belongs to a rig, or ``[]`` when it can be renamed.

    A side token (``L_``, ``_R``...) is what Mirror pairs controls by, and
    custom attributes or outgoing connections mean other nodes rely on it.
    Renaming any of those to a library label breaks the rig.
    """
    reasons = []
    if side_of(node) != "c":
        reasons.append("a left/right side token in its name")
    if cmds.listAttr(node, userDefined=True):
        reasons.append("custom attributes")
    if cmds.listConnections(node, source=False, destination=True):
        reasons.append("outgoing connections")
    return reasons


def _clear_transform_color(node: str) -> None:
    """Take the colour off ``node``'s own drawing override, keeping the rest.

    A control coloured on its transform rather than its shapes would keep
    that colour through a Replace color whose library shape has none. The
    override itself stays enabled: it may also be what templates or hides
    the control (display type, visibility), so only the colour is reset.
    """
    try:
        if cmds.getAttr(f"{node}.overrideEnabled"):
            cmds.setAttr(f"{node}.overrideRGBColors", 0)
            cmds.setAttr(f"{node}.overrideColor", 0)
    except RuntimeError:
        log.warning("Replace: could not clear the colour on %r's transform "
                    "(locked or connected)", node.rpartition("|")[2])


def _name_shapes_after(node: str) -> None:
    """Name ``node``'s curve shapes after it: ``<node>Shape`` for one curve,
    ``<node>Shape1``, ``<node>Shape2``... for several. The swapped-in curves
    otherwise keep the temporary library node's names (``curveShape1``)."""
    leaf = node.rpartition("|")[2]
    # visible_only: an intermediate curve is the rig's (a deformer's
    # "Orig", a surplus curve swap_curves kept), named by the rig.
    curves = list_curve_shapes(cmds, node, visible_only=True)
    if len(curves) == 1:
        names = [f"{leaf}Shape"]
    else:
        names = [f"{leaf}Shape{i}" for i in range(1, len(curves) + 1)]
    for sh, name in zip(curves, names):
        if sh.rpartition("|")[2] != name:
            cmds.rename(sh, name)


def replace_control(
    node: str,
    shape: dict,
    replace_name: bool = False,
    replace_color: bool = True,
) -> str:
    """Swap the curve shape of a Maya control with a library shape.

    Preserves the existing object-space size, CV center offset, and
    guesses orientation from the flat axis of the old curve layout.

    Args:
        node:          Existing Maya transform node name.
        shape:         Shape dict from the database (as returned by ``db.get_shape``).
        replace_name:  When True, rename the transform to the library shape
                       label -- unless it is a rig control (side token,
                       custom attributes or outgoing connections), whose
                       name is kept and a warning logged.
        replace_color: When True (default), the control takes the library's
                       colours exactly: curves without one stay uncoloured,
                       and a colour on the transform is cleared. When False,
                       the control keeps the colour it had (none if it had
                       none) -- library colours are never applied.

    The new curve shapes are named after the final transform (see
    ``_name_shapes_after``).

    The control's curve shape nodes are kept, with their connections and
    custom attrs; only their geometry changes. A library shape with more
    curves adds shapes that copy the first one's presentation (visibility
    and its drivers, display, custom attrs); one with fewer removes the
    extra shapes, leaving the nodes that drove them in place, or keeps one
    hidden when the rig runs on it (see ``curve_swap.swap_curves``).
    Intermediate curves under the control are never moved, recoloured or
    renamed.

    Returns:
        The final Maya transform node name (may differ from *node* when
        ``replace_name=True`` and the node was successfully renamed).

    Raises:
        CurveIsDriven: a curve that would take the new geometry is deformed,
            has driven CVs or is read by another node. Nothing has changed
            when it raises.
    """

    # ── 0. Capture existing color override so we can restore it after swap ──
    # Read ALL override attrs (not just RGB) so index-based colors (the
    # standard Maya integer palette) are preserved as well as RGB overrides.
    original_color_attrs: dict | None = None
    if not replace_color:
        pre_shapes = list_curve_shapes(cmds, node, visible_only=True)
        if pre_shapes:
            original_color_attrs = color.read_override_color(pre_shapes[0])

    # ── 1. Analyse existing shape in object space ─────────────────────────
    # Use fullPath=True so the shape name is always unique, even when the
    # scene contains multiple nodes with the same short name.
    # openMaya fast path: bulk-read all CVs in one API call per shape.
    old_cv_pos: list[tuple[float, float, float]] = []
    old_shapes_full = list_curve_shapes(cmds, node, visible_only=True)
    for sh in old_shapes_full:
        old_cv_pos.extend(om2_utils.get_nurbs_cv_positions(sh))

    if old_cv_pos:
        xs = [p[0] for p in old_cv_pos]
        ys = [p[1] for p in old_cv_pos]
        zs = [p[2] for p in old_cv_pos]
        sx = max(xs) - min(xs)
        sy = max(ys) - min(ys)
        sz = max(zs) - min(zs)
        old_obj_size: float = max(sx, sy, sz)
        old_center: tuple[float, float, float] = (
            (max(xs) + min(xs)) / 2.0,
            (max(ys) + min(ys)) / 2.0,
            (max(zs) + min(zs)) / 2.0,
        )
        old_axis = flat_axis(sx, sy, sz)
    else:
        old_obj_size = 1.0
        old_center = (0.0, 0.0, 0.0)
        old_axis = None

    # ── 2. Build replacement: normalised, centred at world origin ─────────
    temp_node = Control.create_from_db(shape)
    # Checked now, when the curve count is known: only the curves that take
    # new geometry must be free; a surplus one the rig uses is kept hidden.
    reason = driven_reason(cmds, node, rewritten=len(list_curve_shapes(cmds, temp_node)))
    if reason:
        cmds.delete(temp_node)
        raise CurveIsDriven(reason)
    temp_ctrl = Control(name=temp_node)
    temp_ctrl.normalize_scale()

    bb = cmds.exactWorldBoundingBox(temp_node)
    cx = (bb[0] + bb[3]) / 2.0
    cy = (bb[1] + bb[4]) / 2.0
    cz = (bb[2] + bb[5]) / 2.0
    for sh in (cmds.listRelatives(temp_node, shapes=True, fullPath=True) or []):
        cmds.move(-cx, -cy, -cz, f"{sh}.cv[*]", relative=True, worldSpace=True)
    cmds.xform(temp_node, centerPivots=True)

    # ── 3. Rotate new shape to match old flat axis ────────────────────────
    if old_axis:
        new_bb = cmds.exactWorldBoundingBox(temp_node)
        new_axis = flat_axis(
            new_bb[3] - new_bb[0],
            new_bb[4] - new_bb[1],
            new_bb[5] - new_bb[2],
        )
        if new_axis and new_axis != old_axis:
            rx, ry, rz = ORIENT.get((new_axis, old_axis), (0, 0, 0))
            if rx or ry or rz:
                cmds.rotate(rx, ry, rz, temp_node, objectSpace=True)
                cmds.makeIdentity(temp_node, apply=True, t=1, r=1, s=1, n=0)

    # ── 4. Scale to match old object-space size ───────────────────────────
    # Use CV spread (same method as old_obj_size) to avoid a systematic
    # mismatch: for cubic curves, CVs sit slightly outside the actual
    # geometry, so old_obj_size (CV spread) > exactWorldBoundingBox → factor
    # would be > 1 and the replacement would grow by ~2-3% each time.
    new_cv_pos: list[tuple[float, float, float]] = []
    for _sh in (list_curve_shapes(cmds, temp_node)):
        new_cv_pos.extend(om2_utils.get_nurbs_cv_positions(_sh))
    if new_cv_pos:
        nxs = [p[0] for p in new_cv_pos]
        nys = [p[1] for p in new_cv_pos]
        nzs = [p[2] for p in new_cv_pos]
        new_size = max(max(nxs) - min(nxs), max(nys) - min(nys), max(nzs) - min(nzs))
    else:
        new_size = temp_ctrl.get_max_dimension()
    if new_size > 0 and old_obj_size > 0:
        factor = old_obj_size / new_size
        cmds.scale(factor, factor, factor, temp_node)
        cmds.makeIdentity(temp_node, apply=True, t=1, r=1, s=1, n=0)

    # ── 5. Swap the curves, keeping the control's own shape nodes ─────────
    # Curves only: the analysis above looked at curves, and a transform that
    # also carries a mesh (or any other shape) must keep it.
    new_curves = list_curve_shapes(cmds, temp_node)
    new_colors = [color.read_override_color(sh) for sh in new_curves]
    swap_curves(cmds, node, new_curves)
    cmds.delete(temp_node)

    # Restore old object-space center so the shape sits where the original was.
    ocx, ocy, ocz = old_center
    if abs(ocx) > 1e-4 or abs(ocy) > 1e-4 or abs(ocz) > 1e-4:
        # By hand, not cmds.move: Aztek's object-space move of CVs goes in
        # another direction on a rotated control (see _cv_io).
        _cv_io.offset_cvs(cmds, list_curve_shapes(cmds, node, visible_only=True), old_center)

    # Note: deliberately NOT calling cmds.xform(node, centerPivots=True) here.
    # The transform's pivot is a user-owned property — a shape swap must not
    # silently re-center it (this caused a regression where any pivot that
    # had been moved manually got snapped to the new shape's geometric center).

    # ── 6. Apply color ────────────────────────────────────────────────────
    # Curves only, so a mesh sharing the transform is never recoloured.
    from control_me.model.shape_data import decode_color
    # The kept shapes still carry their old colour, so each curve takes the
    # library curve's own colour or has its colour cleared -- never by
    # turning the override off when it also hides or templates the curve.
    new_shapes = list_curve_shapes(cmds, node, visible_only=True)
    if replace_color:
        _clear_transform_color(node)
        for sh, curve_color in zip(new_shapes, new_colors):
            if curve_color:
                color.apply_override_color([sh], curve_color)
            else:
                color.clear_override_color([sh])
        rgb_color = decode_color(shape.get("color"))
        if rgb_color:
            color.set_override_rgb(new_shapes, rgb_color)
    elif original_color_attrs:
        # Write every captured override attr directly so both RGB and
        # index-based colors are restored faithfully.
        color.apply_override_color(new_shapes, original_color_attrs)
    else:
        # The control had no colour: drop the per-curve colours a combined
        # library shape brings with it.
        color.clear_override_color(new_shapes)

    # ── 7. Optionally rename the transform to match the library label ─────
    reasons = _rig_name_reasons(node) if replace_name else []
    if reasons:
        log.warning(
            "Replace: kept the name %r -- it looks like a rig control (%s). "
            "'Replace name' only renames controls that are not part of a rig; "
            "rename it by hand if you really mean to.",
            node.rpartition("|")[2], ", ".join(reasons))
    elif replace_name:
        raw = shape.get("label", "").strip().replace(" ", "_")
        if raw:
            # Reported live: cmds.rename()'s return value is NOT reliably
            # a bare leaf name -- when the new name collides with some
            # other node elsewhere in the scene (a mirrored/duplicated
            # rig hierarchy easily has one), Maya returns however much of
            # the path it needs to stay unambiguous, which can already be
            # a partial "parent|leaf" string. Blindly prefixing the OLD
            # parent path onto that (the previous approach) then produced
            # a doubled, nonexistent path ("grp|grp|leaf") -- the node
            # itself renamed fine, but the caller's own reselect
            # (cmds.select on that fabricated path) raised ValueError:
            # No object matches name, killing the whole batch after the
            # fact. A UUID captured before the rename is stable across it
            # and immune to any naming collision, so resolve through that
            # instead of parsing rename()'s return value at all.
            node_uuid = cmds.ls(node, uuid=True)[0]
            cmds.rename(node, raw)
            resolved = cmds.ls(node_uuid, long=True) or []
            if resolved:
                node = resolved[0]

    # ── 8. Name the new shapes after the (possibly renamed) transform ─────
    _name_shapes_after(node)

    log.debug("replace_control: replaced shape on %r", node)
    return node


def replace_controls_in_selection(
    shape: dict,
    replace_name: bool = False,
    replace_color: bool = True,
) -> int:
    """Swap the curve shape of every selected Maya transform with *shape*.

    Wraps all swaps in a single undo chunk so the entire batch is
    reversible with one Ctrl+Z.

    Args:
        shape:          Shape dict from the database (as returned by ``db.get_shape``).
        replace_name:   Rename each transform to the library shape label.
        replace_color:  Apply library color; when False, preserve scene color.

    Returns:
        The number of transforms that were replaced (``0`` when nothing
        was selected — caller can show a warning). A control whose curves
        the rig drives (``CurveIsDriven``) is skipped with a warning and
        not counted.
    """
    # long=True: several selected controls can share the same leaf name
    # (e.g. mirrored/duplicated rig hierarchies), which makes a short name
    # ambiguous scene-wide and breaks the cmds.select(final_sel) below.
    sel = selected_transforms(cmds, long=True)
    if not sel:
        return 0
    final_sel: list[str] = []
    replaced = 0
    with undo_chunk("Replace Control"):
        for node in sel:
            try:
                final_node = replace_control(
                    node, shape,
                    replace_name=replace_name,
                    replace_color=replace_color,
                )
            except CurveIsDriven as reason:
                log.warning("Replace: skipped %r -- %s; replacing it would "
                            "break the rig.", node.rpartition("|")[2], reason)
                final_sel.append(node)
                continue
            final_sel.append(final_node)
            replaced += 1
        # Control.create_from_db auto-selects the temp node; deleting it
        # clears the selection. Restore so subsequent scale/rotate ops
        # operate on the new controls.
        cmds.select(final_sel)
    return replaced
