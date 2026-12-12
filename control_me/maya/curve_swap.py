"""Give a control new curves while keeping the curve shape nodes it has.

In a rig a control's curve shape is more than a drawing: an IK/FK switch
hides the control by driving the shape's ``visibility``, a control box
drives ``overrideVisibility``, and rig builders hang attributes on it.
Deleting the shape and parenting a new one cuts all of that, and Maya then
also deletes the utility nodes (a ``reverse``...) that fed nothing else.

Replace, Mirror and snapshot loading all reshape controls through
:func:`swap_curves`, which rewrites each existing shape's geometry in place,
gives any added curve the first shape's presentation and drivers, and
removes surplus curves without taking the rig's nodes with them -- or, when
a surplus curve is itself part of the rig, keeps it hidden.

Every function takes ``mc``, the caller's own ``maya.cmds`` reference (as
``list_curve_shapes`` does), so a unit test's per-module ``cmds`` patch
applies here too.
"""
from __future__ import annotations

from control_me.logging_config import log
from control_me.maya.control import list_curve_shapes


class CurveIsDriven(RuntimeError):
    """The control's curve geometry is part of the rig (a deformer, driven
    CVs, a curve another node reads), so reshaping it would break the rig."""


def driven_reason(mc, node: str, rewritten: int | None = None) -> str | None:
    """Why ``node``'s curves cannot be rewritten, or None when they can.

    Plain construction history (a ``makeNurbCircle``, or the
    ``transformGeometry`` a frozen curve keeps) is fine: it is baked. A
    deformer is not, nor CVs the rig drives, nor a curve another node
    reads -- a blink's blendShape target, a motion path: there the shape
    is the rig, and changing it moves or breaks what reads it.

    ``rewritten``: how many of the curves will take new geometry, the
    first ones (see :func:`swap_curves`). The rest are surplus, and
    :func:`swap_curves` keeps a driven one hidden rather than change it.
    None checks every curve.
    """
    for sh in list_curve_shapes(mc, node, visible_only=True)[:rewritten]:
        reason = _shape_reason(mc, sh)
        if reason:
            return reason
    return None


def _shape_reason(mc, sh: str) -> str | None:
    """Why the curve ``sh`` is part of the rig (see ``driven_reason``)."""
    history = mc.listHistory(sh, pruneDagObjects=True) or []
    deformers = mc.ls(history, type="geometryFilter") if history else []
    if deformers:
        return f"it is deformed by {deformers[0]}"
    if mc.listConnections(f"{sh}.controlPoints", source=True, destination=False):
        return "its CVs are driven by connections"
    readers = (mc.listConnections(f"{sh}.worldSpace", source=False, destination=True)
               or []) + (mc.listConnections(f"{sh}.local", source=False,
                                            destination=True) or [])
    if readers:
        return f"its curve is read by {readers[0]}"
    return None


def curve_data(shape: str) -> tuple:
    """(degree, spans, form, knots, object-space CVs) of a curve shape."""
    import maya.api.OpenMaya as om

    sel = om.MSelectionList()
    sel.add(shape)
    fn = om.MFnNurbsCurve(sel.getDagPath(0))
    form = {om.MFnNurbsCurve.kOpen: 0, om.MFnNurbsCurve.kClosed: 1,
            om.MFnNurbsCurve.kPeriodic: 2}[int(fn.form)]
    cvs = [(p.x, p.y, p.z) for p in fn.cvPositions(om.MSpace.kObject)]
    # int(): Aztek's API hands back callable int-likes, not ints.
    return int(fn.degree), int(fn.numSpans), form, list(fn.knots()), cvs


def write_curve(shape: str, data: tuple) -> None:
    """Rewrite ``shape``'s geometry in place, keeping the node itself.

    The same ``setAttr .cc -type nurbsCurve`` line a .ma file stores. It is
    issued through MEL because ``cmds.setAttr`` cannot parse that data type,
    and it is undoable, unlike setting the plug through the API.
    """
    from maya import mel  # here, not at import: the unit tests fake only maya.cmds

    degree, spans, form, knots, cvs = data
    values = [degree, spans, form, "no", 3, len(knots), *knots, len(cvs)]
    values += [v for point in cvs for v in point]
    mel.eval('setAttr "%s.cc" -type "nurbsCurve" %s;' % (
        shape, " ".join(repr(v) if isinstance(v, float) else str(v) for v in values)))


# Shape attrs a rig sets or drives besides colour, copied onto added curves
# so they hide, template and draw like the curve they join.
_PRESENTATION_ATTRS = (
    "visibility", "lodVisibility", "template", "hideOnPlayback",
    "lineWidth", "alwaysDrawOnTop", "overrideEnabled", "overrideVisibility",
    "overrideDisplayType", "overrideLevelOfDetail", "overrideShading",
    "overrideTexturing", "overridePlayback",
)
_ADDABLE_TYPES = {"bool", "long", "short", "byte", "float", "double",
                  "doubleLinear", "doubleAngle", "time", "enum", "message"}


def _copy_user_attrs(mc, src: str, dst: str) -> list[str]:
    """Add ``src``'s simple custom attrs to ``dst``; return their names."""
    copied = []
    for attr in mc.listAttr(src, userDefined=True) or []:
        if mc.attributeQuery(attr, node=src, listParent=True):
            continue  # a compound's child: the compound itself is skipped
        if mc.objExists(f"{dst}.{attr}"):
            copied.append(attr)
            continue
        kind = mc.getAttr(f"{src}.{attr}", type=True)
        if kind == "string":
            mc.addAttr(dst, longName=attr, dataType="string")
        elif kind == "enum":
            names = mc.attributeQuery(attr, node=src, listEnum=True)[0]
            mc.addAttr(dst, longName=attr, attributeType="enum", enumName=names)
        elif kind in _ADDABLE_TYPES:
            mc.addAttr(dst, longName=attr, attributeType=kind)
        else:
            log.debug("curve swap: not copying %s.%s (type %s)", src, attr, kind)
            continue
        copied.append(attr)
    return copied


def copy_presentation(mc, src: str, dst: str) -> None:
    """Give ``dst`` what ``src`` shows and is driven by: display attrs and
    custom attrs, with their values and incoming connections."""
    attrs = [a for a in _PRESENTATION_ATTRS if mc.objExists(f"{src}.{a}")]
    attrs += _copy_user_attrs(mc, src, dst)
    # By hand: cmds.copyAttr refuses geometry shapes.
    for attr in attrs:
        src_plug, dst_plug = f"{src}.{attr}", f"{dst}.{attr}"
        drivers = mc.listConnections(src_plug, source=True, destination=False,
                                     plugs=True) or []
        try:
            if drivers:
                mc.connectAttr(drivers[0], dst_plug, force=True)
                continue
            kind = mc.getAttr(src_plug, type=True)
            if kind == "message":
                continue
            if kind == "string":
                mc.setAttr(dst_plug, mc.getAttr(src_plug) or "", type="string")
            else:
                mc.setAttr(dst_plug, mc.getAttr(src_plug))
        except RuntimeError as error:
            log.debug("curve swap: could not copy %s to %s: %s", src_plug, dst_plug, error)


def outgoing_plugs(mc, shape: str) -> list[str]:
    return mc.listConnections(shape, source=False, destination=True, plugs=True) or []


def rig_outputs(mc, shape: str) -> list[str]:
    """``shape``'s outgoing plugs, less its set memberships.

    Being in a set (``instObjGroups`` -> ``dagSetMembers``) is not
    something the rig runs on: a deleted curve just leaves the set, and the
    control and its other curves are still in it.
    """
    pairs = mc.listConnections(shape, source=False, destination=True,
                               connections=True, plugs=True) or []
    outputs = []
    for local, remote in zip(pairs[0::2], pairs[1::2]):
        attr = local.partition(".")[2]
        if attr.startswith(("instObjGroups", "iog")) and mc.objectType(
                remote.partition(".")[0], isAType="objectSet"):
            continue
        outputs.append(remote)
    return outputs


def remove_curve(mc, shape: str) -> None:
    """Delete a curve shape without taking the rig's nodes with it.

    Deleting a shape also deletes upstream nodes left with no other output,
    such as the ``reverse`` an IK/FK switch drives its visibility through.
    Disconnecting those inputs first keeps them; the curve's own
    construction history (``create``) still goes with it.
    """
    pairs = mc.listConnections(shape, source=True, destination=False,
                               connections=True, plugs=True) or []
    for local, src in zip(pairs[0::2], pairs[1::2]):
        if local.rpartition(".")[2] != "create":
            mc.disconnectAttr(src, local)
    mc.delete(shape)


def swap_curves(mc, node: str, new_curves: list[str]) -> list[str]:
    """Give ``node`` the geometry of ``new_curves``, keeping its shape nodes.

    ``new_curves`` are curve shapes under a throwaway transform the caller
    deletes afterwards. ``node``'s existing curves take their geometry in
    order, so every connection and custom attr on them stays. Extra new
    curves are parented under ``node`` and copy the first existing curve's
    presentation (visibility and its drivers, display, custom attrs).

    Surplus existing curves are removed, leaving the nodes that drove them
    -- unless one is part of the rig (another node reads it or it is
    deformed; a set membership does not count, see ``rig_outputs``). That
    one is kept as it is, made an intermediate object: not drawn, but still
    evaluated, so what reads it keeps working. A warning names it.

    Returns ``node``'s visible curve shapes afterwards, in order.
    """
    old_shapes = list_curve_shapes(mc, node, visible_only=True)
    surplus = old_shapes[len(new_curves):]
    leaf = node.rpartition("|")[2]
    hidden = []
    for sh in surplus:
        reason = _shape_reason(mc, sh)
        outputs = rig_outputs(mc, sh)
        if reason or outputs:
            mc.setAttr(f"{sh}.intermediateObject", True)
            hidden.append(sh)
            log.warning(
                "%s: kept the curve %s hidden -- %s; deleting it would break "
                "the rig.", leaf, sh.rpartition("|")[2],
                reason or f"it feeds {outputs[0]}")
    for old, new in zip(old_shapes, new_curves):
        mc.delete(old, constructionHistory=True)  # bake a makeNurbCircle and the like
        write_curve(old, curve_data(new))
    for sh in surplus:
        if sh not in hidden:
            remove_curve(mc, sh)
    # Baking a frozen curve's history leaves its "Orig" input behind.
    for sh in list_curve_shapes(mc, node):
        if (sh not in hidden and mc.objExists(sh)
                and mc.getAttr(f"{sh}.intermediateObject")
                and not outgoing_plugs(mc, sh)):
            mc.delete(sh)
    kept = old_shapes[:len(new_curves)]
    for new in new_curves[len(old_shapes):]:
        parented = mc.parent(new, node, relative=True, shape=True)[0]
        added = (mc.ls(parented, long=True) or [parented])[0]
        if old_shapes:
            copy_presentation(mc, old_shapes[0], added)
        kept.append(added)
    return kept
