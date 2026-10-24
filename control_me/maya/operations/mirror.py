"""Mirror a control's shape -- and its pivot -- to its opposite-side
counterpart, or flip both in place when no counterpart exists.
"""
from __future__ import annotations

import maya.cmds as cmds

from control_me.logging_config import log
from control_me.maya import color, om2_utils
from control_me.maya.control import list_curve_shapes
from control_me.model.shape_data import same_topology
from control_me.maya.operations._selection import selected_transforms
from control_me.maya.operations.undo import undo_chunk

_AXIS_INDEX = {"x": 0, "y": 1, "z": 2}

# Side tokens recognised when locating a control's opposite-side counterpart.
# Order matters: more specific patterns (infix ``_L_``) are tested before the
# looser prefix/suffix ones. Each entry is (kind, left_token, right_token).
_SIDE_TOKENS = [
    ("infix", "_L_", "_R_"),
    ("infix", "_l_", "_r_"),
    ("prefix", "L_", "R_"),
    ("prefix", "l_", "r_"),
    ("suffix", "_L", "_R"),
    ("suffix", "_l", "_r"),
    ("infix", "Left", "Right"),
    ("infix", "left", "right"),
]

# Extra candidates tried only when scanning a scene for `detect_side_tokens`
# -- these aren't in `_SIDE_TOKENS` because `mirror_name` already covers
# them via the prefix/suffix entries above once a user token is supplied,
# but a bare heuristic scan benefits from a couple more common conventions.
_DETECT_CANDIDATES = _SIDE_TOKENS + [
    ("prefix", "lf_", "rt_"),
    ("suffix", "_lf", "_rt"),
]


def _substitute(base: str, a: str, b: str) -> str | None:
    """Substring swap of ``a`` -> ``b`` in ``base``, or ``None`` if absent."""
    if a in base:
        return base.replace(a, b, 1)
    return None


def mirror_name(name: str, user_tokens: tuple[str, str] | None = None) -> str | None:
    """Return the opposite-side counterpart short name, or ``None``.

    Recognises L/R side tokens as infix (``arm_L_ctl``), prefix (``L_arm``),
    suffix (``arm_L``) and the words ``Left``/``Right`` (both cases). Any DAG
    path is stripped, so only the short name is compared and returned.

    ``user_tokens``, when given, is a ``(left, right)`` substring pair
    (typically the user's own Settings entry) tried first, in both
    directions, as a plain substring swap -- position-agnostic, unlike the
    prefix/suffix/infix distinction below, so it also covers prefix and
    suffix conventions on its own. Falls through to the built-in patterns
    below when it doesn't match, so a rig that already worked keeps working.

    A namespace (``guides:L_arm_ctl``) is stripped before matching and
    reattached to the result -- left in, "guides:L_arm_ctl" doesn't START
    WITH "L_" (it starts with "guides:"), so the prefix pattern silently
    never matched and every namespaced rig fell back to flip-in-place for
    every control, every time. Reported live: Mirror ran with no error and
    no skip warning (flip-in-place always "succeeds"), so it read as doing
    nothing at all -- a locally symmetric control flipped about its own
    axis looks identical before and after.
    """
    short = name.rpartition("|")[2]
    namespace, has_ns, base = short.rpartition(":")
    prefix = f"{namespace}:" if has_ns else ""

    if user_tokens:
        left, right = user_tokens
        for a, b in ((left, right), (right, left)):
            swapped = _substitute(base, a, b)
            if swapped is not None:
                return prefix + swapped

    for kind, left, right in _SIDE_TOKENS:
        for a, b in ((left, right), (right, left)):
            if kind == "prefix" and base.startswith(a):
                return prefix + b + base[len(a):]
            if kind == "suffix" and base.endswith(a):
                return prefix + base[:-len(a)] + b
            if kind == "infix" and a in base:
                return prefix + base.replace(a, b, 1)
    return None


def side_of(name: str, user_tokens: tuple[str, str] | None = None) -> str:
    """Which side a control's name says it is: ``"l"``, ``"r"`` or ``"c"``.

    Same recognition rules as :func:`mirror_name` (user tokens first, then the
    built-in prefix/suffix/infix patterns), so whatever Mirror pairs up as
    left/right is what gets coloured left/right. A name with no side token
    is ``"c"`` (centre).
    """
    base = name.rpartition("|")[2].rpartition(":")[2]
    if user_tokens:
        left, right = user_tokens
        if left and left in base:
            return "l"
        if right and right in base:
            return "r"
    for kind, left, right in _SIDE_TOKENS:
        for token, side in ((left, "l"), (right, "r")):
            if (
                (kind == "prefix" and base.startswith(token))
                or (kind == "suffix" and base.endswith(token))
                or (kind == "infix" and token in base)
            ):
                return side
    return "c"


def detect_side_tokens(names: list[str]) -> tuple[str, str] | None:
    """Guess the rig's L/R naming pair from a list of scene transform names.

    Scores each candidate pair by counting names whose *computed* opposite
    actually exists in ``names`` -- not just names containing the token --
    so a coincidental substring match on one control doesn't win over a
    convention that is actually followed throughout the rig. Returns the
    left/right tokens of the best-scoring candidate, or ``None`` when no
    candidate scores above zero.
    """
    # `counterpart` below is always a short (namespace-qualified, no DAG
    # path) name, so the set it's checked against has to be too -- fed the
    # raw long-path names `cmds.ls(long=True)` returns, every counterpart
    # lookup missed (wrong side of a `|foo|bar|L_x` vs `L_x` comparison)
    # and every candidate scored 0, even with real counterparts in the
    # scene: reported live, a rig with matching L_/R_ pairs still got "no
    # pattern detected" because everything but a top-level node has a path.
    shorts = [n.rpartition("|")[2] for n in names]
    name_set = set(shorts)
    best: tuple[str, str] | None = None
    best_score = 0
    for kind, left, right in _DETECT_CANDIDATES:
        score = 0
        for short in shorts:
            _, has_ns, base = short.rpartition(":")
            prefix = f"{short.rpartition(':')[0]}:" if has_ns else ""
            for a, b in ((left, right), (right, left)):
                if kind == "prefix" and base.startswith(a):
                    counterpart = prefix + b + base[len(a):]
                elif kind == "suffix" and base.endswith(a):
                    counterpart = prefix + base[:-len(a)] + b
                elif kind == "infix" and a in base:
                    counterpart = prefix + base.replace(a, b, 1)
                else:
                    continue
                if counterpart in name_set:
                    score += 1
        if score > best_score:
            best_score = score
            best = (left, right)
    return best


def _flip_cvs_in_place(node: str, axis: str) -> bool:
    """Mirror a control's own CVs across its local ``axis``. Connection-safe.

    Returns True when at least one curve shape was flipped.
    """
    idx = _AXIS_INDEX[axis]
    shapes = list_curve_shapes(cmds, node)
    if not shapes:
        log.warning("mirror: no nurbsCurve shapes on %r", node)
        return False
    for sh in shapes:
        for cv in (cmds.ls(f"{sh}.cv[*]", flatten=True) or []):
            pos = cmds.xform(cv, query=True, objectSpace=True, translation=True)
            pos[idx] = -pos[idx]
            cmds.xform(cv, objectSpace=True, translation=pos)
    # The pivot flips with the shape, about the same local axis.
    piv = cmds.xform(node, query=True, objectSpace=True, rotatePivot=True)
    if abs(piv[idx]) > 1e-9:
        piv[idx] = -piv[idx]
        _move_pivot_to(node, _object_to_world(node, piv))
    return True


def _object_to_world(node: str, p) -> list[float]:
    """``p`` in ``node``'s object space -> world space (row-vector matrix)."""
    m = cmds.xform(node, query=True, worldSpace=True, matrix=True)
    return [p[0] * m[0 + i] + p[1] * m[4 + i] + p[2] * m[8 + i] + m[12 + i]
            for i in range(3)]


def _move_pivot_to(node: str, world) -> None:
    """Move ``node``'s rotate and scale pivots to a world point without moving
    anything on screen (cmds.move on the pivots compensates, the way the
    interactive pivot tool does). A locked pivot is left alone."""
    current = cmds.xform(node, query=True, worldSpace=True, rotatePivot=True)
    if max(abs(current[i] - world[i]) for i in range(3)) < 1e-9:
        return
    try:
        cmds.move(world[0], world[1], world[2],
                  f"{node}.scalePivot", f"{node}.rotatePivot",
                  absolute=True, worldSpace=True)
    except RuntimeError:
        log.warning("mirror: pivot of %r is locked or connected, left as is", node)


def _mirror_pivot_onto(src: str, dst: str, idx: int) -> None:
    """Put ``dst``'s pivot at the mirror image of ``src``'s across the world
    plane ``idx`` -- the shape is mirrored, and so is where it turns from."""
    piv = cmds.xform(src, query=True, worldSpace=True, rotatePivot=True)
    piv[idx] = -piv[idx]
    _move_pivot_to(dst, piv)


def _read_mirrored_world(shapes: list[str], idx: int) -> list[list]:
    """Per shape, return its CVs' world positions with axis ``idx`` negated."""
    out: list[list] = []
    for sh in shapes:
        pts = []
        for cv in (cmds.ls(f"{sh}.cv[*]", flatten=True) or []):
            p = cmds.xform(cv, query=True, worldSpace=True, translation=True)
            p[idx] = -p[idx]
            pts.append(p)
        out.append(pts)
    return out


def _curve_topology(shape: str) -> dict:
    """``shape``'s structure in the form ``same_topology`` compares.

    ``cv_positions`` holds the CV *names*: only their count matters here.
    Knots come from OpenMaya when it is available, else stay ``None`` (and
    ``same_topology`` then compares degree, form and CV count only).
    """
    try:
        data = om2_utils.get_nurbs_curve_data_or_none(shape)
    except Exception:
        data = None
    return {
        "degree": cmds.getAttr(f"{shape}.degree"),
        "form": cmds.getAttr(f"{shape}.form"),
        "cv_positions": cmds.ls(f"{shape}.cv[*]", flatten=True) or [],
        "knots": data["knots"] if data else None,
    }


def shapes_match(src_shapes: list[str], dst_shapes: list[str]) -> bool:
    """Whether ``dst_shapes`` can take ``src_shapes``' geometry by moving
    their CVs alone -- same curve count, and each curve the same degree,
    form, CV count and knots."""
    return bool(dst_shapes) and same_topology(
        [_curve_topology(s) for s in src_shapes],
        [_curve_topology(d) for d in dst_shapes],
    )


def _is_rig_driven(shape: str) -> bool:
    """Whether ``shape``'s geometry comes from the rig, so a rebuild -- which
    cuts ``.create`` -- would break the rig.

    True when its history holds a deformer (skinCluster, cluster, any
    ``geometryFilter``) or another shape (a "sticky" control built from a
    mesh edge, say). Plain construction history -- the ``makeNurbCircle``
    of a circle made in Maya, a ``rebuildCurve`` -- is not rig wiring, and
    cutting it is what a rebuild has always done.
    """
    if not cmds.listConnections(f"{shape}.create", source=True, destination=False):
        return False
    # listHistory names the shape itself too, by its short name.
    own = (cmds.ls(shape, long=True) or [shape])[0]
    for node in cmds.listHistory(shape) or []:
        if (cmds.ls(node, long=True) or [node])[0] == own:
            continue
        inherited = cmds.nodeType(node, inherited=True) or []
        if "geometryFilter" in inherited or "shape" in inherited:
            return True
    return False


def _mirror_onto(src: str, dst: str, axis: str) -> bool:
    """Mirror ``src``'s shape onto ``dst`` across the world ``axis`` plane.

    When the two controls share topology (see :func:`shapes_match`), CVs are
    updated in place so ``dst``'s connections are preserved -- a deformer
    included. When the shapes differ, ``dst``'s curves are reshaped into a
    mirrored copy of ``src`` while keeping its shape nodes (names, custom
    attrs, colour) -- see :func:`_rebuild_mirror`. Returns False (caller
    counts it as *skipped*) when ``src`` has no curve shapes, or when
    ``dst`` would need a rebuild but is deformed.

    Only visible curves are compared: the intermediate "Orig" shape a
    deformer leaves behind is not a curve of the control.
    """
    idx = _AXIS_INDEX[axis]
    src_shapes = list_curve_shapes(cmds, src, visible_only=True)
    if not src_shapes:
        log.warning("Mirror: skipped %r -- it has no curve shapes to mirror",
                    src.rpartition("|")[2])
        return False
    src_world = _read_mirrored_world(src_shapes, idx)

    dst_shapes = list_curve_shapes(cmds, dst, visible_only=True)
    if shapes_match(src_shapes, dst_shapes):
        # Connection-safe: move existing CVs to the mirrored world positions.
        for d_sh, pts in zip(dst_shapes, src_world):
            d_cvs = cmds.ls(f"{d_sh}.cv[*]", flatten=True) or []
            for d_cv, p in zip(d_cvs, pts):
                cmds.xform(d_cv, worldSpace=True, translation=p)
    elif not _rebuild_mirror(src, dst, src_world):
        return False
    # Requested live: the opposite control's pivot is mirrored too, so
    # both sides turn from matching points.
    _mirror_pivot_onto(src, dst, idx)
    return True


def _rebuild_mirror(src: str, dst: str, src_world: list[list],
                    world: bool = True) -> bool:
    """Reshape ``dst``'s curves into a mirrored copy of ``src``'s.

    ``dst``'s existing shape NODES are kept: only their geometry is replaced,
    by piping a duplicate of the matching ``src`` curve into each one's
    ``.create`` and disconnecting again. Deleting them and parenting the
    duplicate's shapes over instead (the previous approach) threw away every
    custom attr on the target shape (rig owner/role/solution...), its name,
    colour and connections, and stamped the SOURCE side's values onto it
    (reported live: mirroring ``L_brow_ctl`` left ``R_brow_ctl``'s shape
    called ``L_brow_ctlShape`` with Rig Role ``L_brow_ctl``).

    Only when the shape counts differ is anything added or removed: extra
    ``src`` curves are parented over (named ``<dst>ShapeN``, given ``dst``'s
    colour) and surplus ``dst`` curves are deleted. Every CV then moves to
    its mirrored world position from ``src_world``. ``world=False`` reads
    ``src_world`` as object-space points instead (used by Copy Shape).

    Refuses, changing nothing and returning False, when any of ``dst``'s
    curves is driven by the rig (see :func:`_is_rig_driven`): the reshape
    wires into ``.create`` and cuts it again, which would silently
    disconnect a deformer. Reproduced in Maya 2026.
    Returns True once ``dst`` is reshaped.
    """
    dst_shapes = list_curve_shapes(cmds, dst, visible_only=True)
    driven = [sh for sh in dst_shapes if _is_rig_driven(sh)]
    if driven:
        log.warning(
            "%r has a different curve structure and is driven by the rig "
            "(%s); rebuilding it would disconnect it, so it was skipped",
            dst, ", ".join(sh.rpartition("|")[2] for sh in driven))
        return False
    override_attrs = color.read_override_color(dst_shapes[0]) if dst_shapes else None

    dup = cmds.duplicate(src, returnRootsOnly=True)[0]
    # Drop any duplicated child transforms — we only want the curve shapes.
    for child in (cmds.listRelatives(dup, children=True, type="transform",
                                     fullPath=True) or []):
        cmds.delete(child)
    dup_shapes = list_curve_shapes(cmds, dup, visible_only=True)

    for d_sh, t_sh in zip(dup_shapes, dst_shapes):
        _copy_curve_geometry(d_sh, t_sh)
    if len(dst_shapes) > len(dup_shapes):
        cmds.delete(dst_shapes[len(dup_shapes):])
    added = []
    for i, sh in enumerate(dup_shapes[len(dst_shapes):], start=len(dst_shapes)):
        parented = cmds.parent(sh, dst, relative=True, shape=True)[0]
        added.append(cmds.rename(parented, _shape_name(dst, i)))
    cmds.delete(dup)
    if added:
        color.apply_override_color(added, override_attrs)

    for d_sh, pts in zip(list_curve_shapes(cmds, dst, visible_only=True), src_world):
        d_cvs = cmds.ls(f"{d_sh}.cv[*]", flatten=True) or []
        for d_cv, p in zip(d_cvs, pts):
            if world:
                cmds.xform(d_cv, worldSpace=True, translation=p)
            else:
                cmds.xform(d_cv, objectSpace=True, translation=p)
    return True


def _copy_curve_geometry(src_shape: str, dst_shape: str) -> None:
    """Give ``dst_shape`` ``src_shape``'s curve (degree, knots, CVs) in place.

    The node itself, its name, custom attrs and outgoing connections are
    untouched -- only its geometry changes.
    """
    cmds.connectAttr(f"{src_shape}.local", f"{dst_shape}.create", force=True)
    # Pull the new curve through before cutting the connection, or the
    # shape keeps its old geometry.
    cmds.dgeval(f"{dst_shape}.local")
    cmds.disconnectAttr(f"{src_shape}.local", f"{dst_shape}.create")


def _shape_name(dst: str, index: int) -> str:
    """Maya's ``<transform>Shape`` / ``<transform>ShapeN`` name for ``dst``."""
    base = dst.rpartition("|")[2]
    return f"{base}Shape" if index == 0 else f"{base}Shape{index}"


def mirror_selected_controls(
    axis: str = "x", user_tokens: tuple[str, str] | None = None
) -> tuple[int, int, int]:
    """Mirror every selected control across the world ``axis``.

    For each selected transform: if a name counterpart (L<->R) exists in the
    scene, mirror the shape onto that opposite control (updating CVs in place
    when topology matches, else rebuilding the opposite shape); otherwise flip
    the control's own CVs in place. Returns ``(mirrored, flipped, skipped)`` —
    skipped covers an ambiguous counterpart name, a control with no curve
    shapes, and a deformed counterpart whose curves would need a rebuild.
    The whole batch is one undo chunk.

    ``user_tokens`` is forwarded to :func:`mirror_name` — see its docstring.
    """
    if axis not in _AXIS_INDEX:
        return (0, 0, 0)
    sel = selected_transforms(cmds, long=True)
    if not sel:
        return (0, 0, 0)

    mirrored = flipped = skipped = 0
    with undo_chunk(f"Mirror Control {axis.upper()}"):
        for node in sel:
            leaf = node.rpartition("|")[2]
            counterpart = mirror_name(leaf, user_tokens)
            targets = []
            if counterpart:
                targets = [t for t in (cmds.ls(counterpart, long=True,
                                                type="transform") or [])
                           if t != node]
            if counterpart and len(targets) == 1:
                if _mirror_onto(node, targets[0], axis):
                    mirrored += 1
                else:
                    skipped += 1
                continue
            if counterpart and len(targets) > 1:
                log.warning(
                    "Mirror: skipped %r -- more than one %r in the scene (%s); "
                    "it will not guess which one is the opposite control",
                    leaf, counterpart, ", ".join(targets))
                skipped += 1
                continue
            # No opposite control: say why, so a flip in place is not
            # mistaken for a mirror that silently did nothing.
            if counterpart:
                log.warning(
                    "Mirror: %r -- its opposite %r is not in the scene, so it "
                    "was flipped in place instead", leaf, counterpart)
            else:
                log.info(
                    "Mirror: %r has no left/right token in its name (L_, _R, "
                    "Left...), so it was flipped in place. If it has an "
                    "opposite control, give it the side token to mirror onto it",
                    leaf)
            if _flip_cvs_in_place(node, axis):
                flipped += 1
            else:
                skipped += 1
    log.info("Mirror: %d mirrored to the opposite side, %d flipped in place, "
             "%d skipped (axis %s)", mirrored, flipped, skipped, axis.upper())
    return (mirrored, flipped, skipped)
