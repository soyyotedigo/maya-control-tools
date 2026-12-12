"""
Scene Controls Snapshot — save every NURBS-curve control in the current
Maya scene to a JSON file, then later load that file and *restore* the
matching scene controls (shape + override colour + pivot). The
transform's TRS is deliberately NOT part of a snapshot -- see below.

Why this module
---------------
``control_me.maya.operations.replace_control`` is great for **library** shape
swaps: it normalises size, re-centers, and rotates to match the old flat
axis. That is the wrong behaviour for a snapshot restore — we want the
control to come back **exactly** the way it was saved, no size matching.

So this module does a direct curve rebuild from the saved CVs + degree +
knots + form, then reapplies the captured override colour.

CVs are stored in **object space**, and the transform's TRS is **not**
saved or restored. The transform belongs to the rig — constraints,
animation, hierarchy all drive it — so a snapshot that wrote world
positions back would be fighting the rig every time it loaded. Storing
the shape relative to its own transform means it comes back exactly as
drawn, wherever the rig has since put the control.

The pivot IS saved (v4): rotatePivot/scalePivot and their compensating
rotatePivotTranslate/scalePivotTranslate, all four, as raw attribute
values. Those are the transform's own local attributes rather than
something the rig drives, and restoring all four together puts the pivot
back without moving anything on screen. A pivot attribute that is locked
or connected is left alone.

Each entry records the control's UUID, full path and short name, and
loading tries them in that order (see ``_resolve_target``). A name is
user data that changes because somebody renamed something; a UUID is
identity, and only changes when the node stops being the same node.

Entry points
------------
- ``save_scene_snapshot(path, transforms=None)`` → ``SaveResult``
- ``save_selection_snapshot(path)`` → ``SaveResult`` (just the current
  Maya selection, resolved the same way every other selection-based
  operation is)
- ``load_scene_snapshot(path)`` → ``LoadResult``

Both run quietly when Maya is not available so the module is safe to
import from tests; the actual Maya calls happen inside the functions
where ``cmds`` is a module-level reference (patchable in tests).
"""

from __future__ import annotations

import datetime as _dt
import json
import math
import os
import tempfile
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

import maya.cmds as cmds

from control_me.logging_config import log
from control_me.maya import color as color_utils
from control_me.maya.control import Control, list_curve_shapes
from control_me.maya.curve_swap import CurveIsDriven, driven_reason, swap_curves
from control_me.maya.operations import undo_chunk
from control_me.maya.operations._selection import selected_transforms
from control_me.model.shape_data import same_topology

SNAPSHOT_FORMAT = "controlme_scene_snapshot"
SNAPSHOT_VERSION = 4
# v1 entries carry only a short name. v1/v2 entries carry a single "color"
# applied to every curve of the control. They still load — _resolve_target
# doesn't care about version, and load falls back to the singular "color"
# when the v3 "colors" list is absent — so upgrading never stranded
# anybody's existing snapshot.
# v4 adds an optional per-control "pivot"; entries without one (anything
# saved before v4) simply leave the pivot alone on load.
SUPPORTED_VERSIONS = (1, 2, 3, 4)

# The pivot attributes a snapshot saves and restores, in this order.
PIVOT_ATTRS = (
    "rotatePivot",
    "scalePivot",
    "rotatePivotTranslate",
    "scalePivotTranslate",
)


# ---------------------------------------------------------------------------
# Result dataclasses
# ---------------------------------------------------------------------------


@dataclass
class SaveResult:
    path: str
    saved: list[str] = field(default_factory=list)
    replaced: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.saved)


@dataclass
class LoadResult:
    path: str
    replaced: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    ambiguous: list[str] = field(default_factory=list)
    # How each restored control was found, keyed by the FULL PATH it
    # resolved to. Keyed by name, two controls sharing a short name would
    # collapse onto one entry and the report would quietly under-count —
    # the same mistake that used to drop one of them from the file itself.
    #
    # Worth reporting at all because the strategy carries information:
    # "uuid" means the control was renamed since the save, and "namespace"
    # means the snapshot was applied to a different namespace than it came
    # from. Both are usually intended, and both are worth knowing about.
    matched_by: dict[str, str] = field(default_factory=dict)

    @property
    def loosely_matched(self) -> list[str]:
        """Paths that did NOT match on identity or exact name."""
        return [target for target, how in self.matched_by.items() if how not in ("uuid", "name")]


# ---------------------------------------------------------------------------
# Helpers — colour capture / apply
# ---------------------------------------------------------------------------


def _read_shape_colors(shapes: list[str]) -> list[dict | None]:
    """Capture each shape's own override-colour attrs, in ``shapes`` order.

    One entry per curve, so a combined control with a different colour on
    each sub-shape round-trips every one of them instead of collapsing onto
    shape 0's colour. Each entry is ``None`` when that shape has no override
    enabled, so unset shapes round-trip as unset (instead of being forced to
    black).
    """
    return [color_utils.read_override_color(sh) for sh in shapes]


def _apply_shape_colors(shapes: list[str], colors: list) -> None:
    """Apply one captured colour per shape, matched by position.

    ``shapes``/``colors`` are expected to line up 1:1, the same way
    ``_apply_shapes_data`` zips ``existing`` with ``shapes_data`` — both
    walk the same ``list_curve_shapes`` ordering. A length mismatch
    (topology changed since save) just stops early rather than
    misapplying colours to the wrong curve.
    """
    for shape, color in zip(shapes, colors):
        color_utils.apply_override_color([shape], color)


# ---------------------------------------------------------------------------
# Helpers — direct shape rebuild (no size normalisation)
# ---------------------------------------------------------------------------


def _apply_shapes_data(
    transform: str,
    shapes_data: list[dict],
    *,
    strict: bool = False,
    force_rebuild: bool = False,
    shape_names: Optional[List[str]] = None,
) -> None:
    """Restore the curve shapes under ``transform`` *exactly* as saved.

    Different from ``operations.replace_control``: no scale match, no
    flat-axis rotate, no re-center. Snapshots restore literally.

    When the existing topology matches what was saved (same shape count,
    same per-shape CV count + degree + form), CV positions are updated
    **in place** via ``cmds.xform`` — preserving every downstream
    connection (curveInfo, motionPath, deformers, etc.). Otherwise the
    saved curves are rebuilt into the control's existing shape nodes
    (:func:`control_me.maya.curve_swap.swap_curves`), so what the rig hangs
    on them -- an IK/FK switch's visibility, custom attrs -- stays. Other
    shapes under the transform (a mesh) are never touched.

    Raises:
        CurveIsDriven: the topology changed and a curve that would take
            saved geometry is part of the rig (deformed, or read by another
            node). Nothing has changed when it raises. A surplus curve the
            rig uses is kept hidden instead (see ``swap_curves``).
    """
    if not shapes_data:
        return

    existing = list_curve_shapes(cmds, transform, visible_only=True)

    if not force_rebuild and _topology_matches(existing, shapes_data):
        for shape, s in zip(existing, shapes_data):
            _set_cv_positions(shape, s.get("cv_positions", []), strict=strict)
        return

    # Topology differs: rebuild the curves into the existing shape nodes.
    rewritten = sum(1 for s in shapes_data if s.get("cv_positions"))
    reason = driven_reason(cmds, transform, rewritten=rewritten)
    if reason:
        raise CurveIsDriven(reason)
    if existing:
        log.info("snapshot: the curves of %s changed since save; rebuilding them", transform)

    temp_nodes: list[str] = []
    for s in shapes_data:
        pts = [list(p) for p in s.get("cv_positions", [])]
        if not pts:
            continue
        degree = int(s.get("degree", 1))
        form = int(s.get("form", 0))
        knots = s.get("knots")

        kwargs: dict = {"degree": degree, "point": pts}
        if knots and len(knots) == len(pts) + degree - 1:
            kwargs["knot"] = knots
        if form == 2:
            kwargs["periodic"] = True

        try:
            created = cmds.curve(**kwargs)
            temp_nodes.append(created)
            if form == 1:
                cmds.closeCurve(created, constructionHistory=False, replaceOriginal=True)
        except Exception:
            if temp_nodes:
                cmds.delete(temp_nodes)
            raise

    if not temp_nodes:
        return

    new_curves = [sh for tnode in temp_nodes for sh in list_curve_shapes(cmds, tnode)]
    if not new_curves:  # nothing was built: leave the control as it is
        cmds.delete(temp_nodes)
        return
    try:
        shapes = swap_curves(cmds, transform, new_curves)
    finally:
        cmds.delete(temp_nodes)
    if shape_names is not None:
        for shape, name in zip(shapes, shape_names):
            if shape.rpartition("|")[2] != name:
                cmds.rename(shape, name)


def _curve_cv_count(shape: str) -> int:
    """CV count read the *same way the snapshot was saved*.

    ``MFnNurbsCurve.cvPositions`` (used by ``Control.get_all_shapes_data``)
    returns ``spans + degree`` CVs for a periodic curve, while
    ``cmds.ls("shape.cv[*]")`` only reports the ``spans`` unique CVs. Counting
    via the API here keeps the topology check from falsely flagging every
    periodic (circle-based) control as changed.
    """
    try:
        from maya.api import OpenMaya as om

        sel = om.MSelectionList()
        sel.add(shape)
        fn = om.MFnNurbsCurve(sel.getDagPath(0))
        n = int(fn.numCVs)
        if not isinstance(n, int):
            raise TypeError("OM2 not available in this context")
        return n
    except Exception:
        return len(cmds.ls(f"{shape}.cv[*]", flatten=True) or [])


def _set_cv_positions(shape: str, pts, *, strict: bool = False) -> None:
    """Move every CV in place — connection-preserving, periodic-safe,
    undoable.

    ``cmds.xform`` per CV rather than ``MFnNurbsCurve.setCVPositions``: the
    OpenMaya API call is a bulk, one-shot write, but it never registers
    with Maya's undo queue. Wrapping it in ``undo_chunk`` (as
    ``load_scene_snapshot`` does) still produced an EMPTY chunk, so
    ``cmds.undo()`` after a snapshot load skipped straight past the
    restored shapes to whatever real command came before them — up to and
    including undoing the control's own creation. ``cmds.xform`` is
    slower per call but every one of them is a real undo entry.
    """
    pts = list(pts)
    if not pts:
        return
    for i, pt in enumerate(pts):
        try:
            cmds.xform(f"{shape}.cv[{i}]", objectSpace=True, translation=list(pt))
        except Exception:
            if strict:
                raise
            log.exception("snapshot: failed to set CV %d on %s", i, shape)


def _read_pivot(transform: str) -> dict:
    """Capture the transform's pivot attributes as ``{attr: [x, y, z]}``."""
    return {
        attr: [float(v) for v in cmds.getAttr(f"{transform}.{attr}")[0]]
        for attr in PIVOT_ATTRS
    }


def _valid_pivot(pivot) -> bool:
    """True for a ``{attr: [x, y, z]}`` dict over PIVOT_ATTRS with finite numbers."""
    return (
        isinstance(pivot, dict)
        and set(pivot) == set(PIVOT_ATTRS)
        and all(
            isinstance(value, (list, tuple))
            and len(value) == 3
            and all(
                not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)
                for v in value
            )
            for value in pivot.values()
        )
    )


def _apply_pivot(transform: str, pivot, *, strict: bool = False) -> None:
    """Write a saved pivot back onto ``transform``.

    Attributes already at the saved value are skipped, so loading a file
    over an unchanged rig writes nothing. A locked or connected attribute
    is skipped with a warning (raises when ``strict``): the rig owns it.
    """
    if pivot is None:
        return
    if not _valid_pivot(pivot):
        if strict:
            raise ValueError(f"Invalid snapshot pivot: {transform}")
        log.warning("snapshot: ignoring malformed pivot on %s", transform)
        return
    for attr in PIVOT_ATTRS:
        plug = f"{transform}.{attr}"
        current = [float(v) for v in cmds.getAttr(plug)[0]]
        target = [float(v) for v in pivot[attr]]
        if max(abs(a - b) for a, b in zip(current, target)) < 1e-9:
            continue
        if cmds.getAttr(plug, lock=True) or cmds.connectionInfo(plug, isDestination=True):
            if strict:
                raise ValueError(f"Cannot restore locked or connected pivot: {plug}")
            log.warning("snapshot: %s is locked or connected, pivot not restored", plug)
            continue
        cmds.setAttr(plug, *target, type="double3")


def _topology_matches(existing_shapes: list[str], shapes_data: list[dict]) -> bool:
    """True iff in-place CV updates are safe (same shape/CV/degree/form)."""
    if len(existing_shapes) != len(shapes_data):
        return False
    for shape, s in zip(existing_shapes, shapes_data):
        saved_pts = s.get("cv_positions", []) or []
        try:
            cv_count = _curve_cv_count(shape)
            cur_degree = int(cmds.getAttr(f"{shape}.degree"))
            cur_form = int(cmds.getAttr(f"{shape}.form"))
        except Exception:
            return False
        if cv_count != len(saved_pts):
            return False
        if cur_degree != int(s.get("degree", cur_degree)):
            return False
        if cur_form != int(s.get("form", cur_form)):
            return False
    return True


# ---------------------------------------------------------------------------
# Scene scanning
# ---------------------------------------------------------------------------


def _iter_curve_transforms() -> list[str]:
    """Return long-path transform names that own at least one nurbsCurve.

    Deduped — a transform with multiple curve shapes appears once.
    """
    curves = cmds.ls(type="nurbsCurve", long=True) or []
    seen: dict[str, None] = {}
    for sh in curves:
        # Skip intermediate / history shapes.
        try:
            if cmds.getAttr(f"{sh}.intermediateObject"):
                continue
        except Exception:
            pass
        parents = cmds.listRelatives(sh, parent=True, fullPath=True) or []
        if parents:
            seen.setdefault(parents[0], None)
    return list(seen.keys())


def _short_name(long_path: str) -> str:
    return long_path.rpartition("|")[2]


def _strip_namespace(name: str) -> str:
    """``"charA:arm_CTRL"`` → ``"arm_CTRL"``. Namespace-free names pass through."""
    return name.rpartition(":")[2]


def _node_uuid(long_path: str) -> str:
    """The node's persistent UUID, or ``""`` if Maya will not give one."""
    try:
        found = cmds.ls(long_path, uuid=True) or []
    except Exception:
        return ""
    return found[0] if found else ""


# ---------------------------------------------------------------------------
# Matching a saved entry back to a scene node
#
# A name is user data: it changes because somebody decided to change it, and
# renaming is ordinary rigging work. A UUID is identity: it changes only when
# the node stops being the same node. So identity is tried first and the name
# is the fallback, not the other way round.
# ---------------------------------------------------------------------------


def _resolve_target(entry: dict) -> tuple[str, str]:
    """Find the scene node for a saved entry.

    Returns ``(long_path, how)``. ``how`` is the step that matched, or
    ``"missing"`` / ``"ambiguous"`` when nothing usable was found.
    """
    # 1. UUID — survives renames, reparenting and namespace changes.
    uuid = entry.get("uuid")
    if uuid:
        found = cmds.ls(uuid, long=True) or []
        if len(found) == 1:
            return found[0], "uuid"

    # 2. Full path — distinguishes two controls that share a short name,
    #    which the name step below can only report as ambiguous.
    path = entry.get("path")
    if path:
        found = cmds.ls(path, long=True) or []
        if len(found) == 1:
            return found[0], "path"

    name = entry.get("name") or ""
    if not name:
        return "", "missing"

    # 3. Exact name, including its namespace. What v1 snapshots have.
    found = cmds.ls(name, long=True) or []
    if len(found) == 1:
        return found[0], "name"
    exact_was_ambiguous = len(found) > 1

    # 4. Same name in a different namespace. Last resort, so it can never
    #    steal a control that any step above already matched: it only runs
    #    when nothing else in the scene answered to this entry at all. That
    #    is what makes a snapshot taken from charA usable on charB, and it
    #    is reported as a loose match rather than passed off as exact.
    bare = _strip_namespace(name)
    candidates = [
        node for node in _iter_curve_transforms() if _strip_namespace(_short_name(node)) == bare
    ]
    if len(candidates) == 1:
        return candidates[0], "namespace"
    if candidates or exact_was_ambiguous:
        return "", "ambiguous"
    return "", "missing"


# ---------------------------------------------------------------------------
# Public — save
# ---------------------------------------------------------------------------


def save_scene_snapshot(
    path: str,
    transforms: list[str] | None = None,
    *,
    strict: bool = False,
) -> SaveResult:
    """Merge scene controls into a JSON snapshot at ``path``.

    Each save reads any existing snapshot, then for every curve control
    considered either **replaces** the matching entry (by short name) or
    **appends** a new one. Entries already in the JSON whose controls are
    no longer considered are preserved untouched — the file accumulates.

    ``transforms``, when given, restricts the save to exactly those long
    paths instead of every curve control in the scene — this is what
    ``save_selection_snapshot`` passes for an "export selection" save. A
    listed transform with no curve shape is silently skipped, same as the
    scene-wide scan already does.
    """
    existing_controls, existing_index = _read_existing_snapshot(path)
    if strict:
        existing_index = {entry["name"]: index for index, entry in enumerate(existing_controls)}

    targets = transforms if transforms is not None else _iter_curve_transforms()

    # Build fresh entries from the scene, keyed by FULL PATH. Keying by
    # short name silently dropped controls: two nodes named the same under
    # different parents — left/right groups, two characters in one scene —
    # collapsed onto one dict entry and only the last one reached the file.
    fresh: list[dict] = []
    for transform_long in targets:
        try:
            shapes_data = Control(transform_long).get_all_shapes_data(space="object")
        except Exception:
            if strict:
                raise
            log.exception("snapshot: failed to read shapes on %s", transform_long)
            continue
        if not shapes_data:
            if strict:
                raise ValueError(f"Control has no curve shapes: {transform_long}")
            continue

        # Same shape list/order Control.get_curve_shapes() used to build
        # shapes_data, so colors[i] lines up with shapes_data[i].
        curve_shapes = list_curve_shapes(cmds, transform_long, visible_only=True)
        entry: Dict[str, Any] = {
            "name": _short_name(transform_long),
            "path": transform_long,
            "uuid": _node_uuid(transform_long),
            "shapes": shapes_data,
            "colors": (
                [color_utils.read_override_color(sh, strict=True) for sh in curve_shapes]
                if strict
                else _read_shape_colors(curve_shapes)
            ),
        }
        try:
            entry["pivot"] = _read_pivot(transform_long)
        except Exception:
            if strict:
                raise
            log.exception("snapshot: failed to read pivot on %s", transform_long)
        if strict:
            entry["shape_names"] = [_short_name(sh) for sh in curve_shapes]
            _validate_component_entry(entry)
        fresh.append(entry)

    # Nothing to save: leave the file untouched.
    if not fresh:
        log.info("scene snapshot: no curve controls found, file untouched: %s", path)
        return SaveResult(path=path)

    # Merge: replace the existing entry when this control is already in the
    # file, otherwise append. Looked up by identity first for the same
    # reason loading is — a control renamed since the last save should
    # update its own entry, not add a second one under the new name.
    merged: list[dict] = list(existing_controls)
    replaced: list[str] = []
    added: list[str] = []
    for entry in fresh:
        index = None
        keys = (entry["name"],) if strict else (entry["uuid"], entry["path"], entry["name"])
        for key in keys:
            if key and key in existing_index:
                index = existing_index[key]
                break
        if index is not None:
            merged[index] = entry
            replaced.append(entry["name"])
        else:
            merged.append(entry)
            added.append(entry["name"])

    scene_file = ""
    try:
        scene_file = cmds.file(q=True, sceneName=True) or ""
    except Exception:
        pass

    payload = {
        "format": SNAPSHOT_FORMAT,
        "version": SNAPSHOT_VERSION,
        "saved_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "maya_scene": scene_file,
        "controls": merged,
    }

    _write_json_atomic(path, payload)
    saved_names = replaced + added
    log.info(
        "scene snapshot saved: %d replaced, %d added → %s",
        len(replaced),
        len(added),
        path,
    )
    return SaveResult(
        path=path,
        saved=saved_names,
        replaced=replaced,
        added=added,
    )


def _explicit_controls(transforms: Iterable[str]) -> Dict[str, str]:
    """Resolve a caller-owned scope without selection or namespace fallback."""
    if isinstance(transforms, str):
        raise ValueError("Explicit controls must be a collection, not one string")
    targets: Dict[str, str] = {}
    for transform in transforms:
        found = cmds.ls(transform, long=True, type="transform") or []
        if len(found) != 1:
            raise ValueError(f"Expected one explicit control {transform}: {found}")
        name = _short_name(found[0])
        if name in targets:
            raise ValueError(f"Duplicate explicit control identity: {name}")
        targets[name] = found[0]
    return targets


def _validate_component_entry(entry: dict) -> None:
    """Reject malformed curve/color data before any component scene mutation."""
    shapes = entry.get("shapes")
    colors = entry.get("colors")
    if not isinstance(shapes, list) or not shapes:
        raise ValueError(f"Invalid snapshot shapes: {entry.get('name')}")
    if not isinstance(colors, list) or len(colors) != len(shapes):
        raise ValueError(f"Invalid snapshot colors: {entry.get('name')}")
    if "pivot" in entry and not _valid_pivot(entry["pivot"]):
        raise ValueError(f"Invalid snapshot pivot: {entry.get('name')}")
    names = entry.get("shape_names")
    if names is not None and (
        not isinstance(names, list)
        or len(names) != len(shapes)
        or any(not isinstance(name, str) or not name or "|" in name for name in names)
        or len(set(names)) != len(names)
    ):
        raise ValueError(f"Invalid snapshot shape names: {entry.get('name')}")
    for shape in shapes:
        if not isinstance(shape, dict):
            raise ValueError(f"Invalid snapshot curve record: {entry.get('name')}")
        degree = shape.get("degree")
        points = shape.get("cv_positions")
        knots = shape.get("knots")
        if (
            isinstance(degree, bool)
            or not isinstance(degree, int)
            or degree < 1
            or shape.get("form") not in (0, 1, 2)
            or not isinstance(points, (list, tuple))
            or len(points) < degree + 1
            or any(
                not isinstance(point, (list, tuple))
                or len(point) != 3
                or any(
                    isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                    for v in point
                )
                for point in points
            )
            or not isinstance(knots, (list, tuple))
            or len(knots) != len(points) + degree - 1
            or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                for v in knots
            )
            or list(knots) != sorted(knots)
        ):
            raise ValueError(f"Invalid snapshot curve data: {entry.get('name')}")
    allowed = {
        "overrideEnabled",
        "overrideRGBColors",
        "overrideColor",
        "overrideColorR",
        "overrideColorG",
        "overrideColorB",
    }
    for color in colors:
        if color is not None and (
            not isinstance(color, dict)
            or set(color) != allowed
            or any(
                not isinstance(v, (bool, int, float)) or not math.isfinite(v)
                for v in color.values()
            )
        ):
            raise ValueError(f"Invalid snapshot color data: {entry.get('name')}")


def save_component_snapshot(path: str, transforms: Iterable[str]) -> SaveResult:
    """Strict scoped save; preserve absent records and fail before file writes."""
    targets = _explicit_controls(transforms)
    previous, _ = _read_existing_snapshot(path)
    names = [entry.get("name") for entry in previous]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate control identities in component snapshot")
    return save_scene_snapshot(path, list(targets.values()), strict=True)


def load_component_snapshot(
    path: str,
    transforms: Iterable[str],
    *,
    allow_rebuild: bool = False,
) -> LoadResult:
    """Restore only exact scoped identities; preflight all entries before writes.

    UUID/namespace fallbacks are intentionally absent for rebuilt components.
    A topology rebuild is opt-in and never allowed on connected, intermediate
    or non-curve shapes. Runtime write failures propagate instead of succeeding.
    """
    targets = _explicit_controls(transforms)
    entries, _ = _read_existing_snapshot(path)
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    names = [entry.get("name") for entry in entries]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate control identities in component snapshot")
    plan = []
    reserved_names = set()
    for entry in entries:
        if entry.get("name") not in targets:
            continue
        _validate_component_entry(entry)
        target = targets[entry["name"]]
        existing = list_curve_shapes(cmds, target, visible_only=True)
        current = Control(target).get_all_shapes_data(space="object")
        rebuild = not same_topology(current, entry["shapes"])
        if rebuild:
            if not allow_rebuild:
                raise ValueError(f"Snapshot topology changed: {target}")
            all_shapes = cmds.listRelatives(target, shapes=True, fullPath=True) or []
            if set(all_shapes) != set(existing) or any(
                cmds.listConnections(shape, source=True, destination=True) for shape in existing
            ):
                raise ValueError(f"Cannot rebuild connected or protected shapes: {target}")
            shape_names = entry.get("shape_names")
            if shape_names is None:
                raise ValueError(f"Topology rebuild requires captured shape names: {target}")
            for name in shape_names:
                if name in reserved_names:
                    raise ValueError(f"Snapshot shape name collision between controls: {name}")
                reserved_names.add(name)
                found = cmds.ls(name, long=True) or []
                if any(node not in existing for node in found):
                    raise ValueError(f"Snapshot shape name collision: {name}")
        plan.append((entry, target, rebuild))
    result = LoadResult(path=path)
    with undo_chunk("Load Component Controls"):
        for entry, target, rebuild in plan:
            _apply_shapes_data(
                target,
                entry["shapes"],
                strict=True,
                force_rebuild=rebuild,
                shape_names=entry.get("shape_names"),
            )
            for shape, color in zip(list_curve_shapes(cmds, target, visible_only=True), entry["colors"]):
                color_utils.apply_override_color([shape], color, strict=True)
            _apply_pivot(target, entry.get("pivot"), strict=True)
            result.replaced.append(entry["name"])
            result.matched_by[target] = "name"
    return result


def save_selection_snapshot(path: str) -> SaveResult:
    """Like ``save_scene_snapshot``, but only for the current Maya selection.

    Resolves the selection the same way every other selection-based
    operation does (``selected_transforms``) — a selected shape promotes
    to its own transform instead of being dropped — then saves exactly
    that set, merging into any existing file at ``path`` same as a
    scene-wide save.
    """
    transforms = selected_transforms(cmds, long=True)
    return save_scene_snapshot(path, transforms=transforms)


def _read_existing_snapshot(path: str) -> tuple[list[dict], dict[str, int]]:
    """Load existing snapshot entries and a name→index map.

    Returns empty results when the file does not exist. Raises if the file
    is present but unreadable or has the wrong format/version — refusing to
    silently overwrite data the user can't recover.
    """
    if not os.path.exists(path):
        return [], {}

    try:
        with open(path, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"Existing snapshot at {path} is unreadable ({exc}). "
            "Refusing to overwrite — move or fix the file and retry."
        ) from exc

    fmt = payload.get("format")
    version = payload.get("version")
    if fmt != SNAPSHOT_FORMAT:
        raise ValueError(
            f"Existing file at {path} is not a snapshot (format={fmt!r}). Refusing to overwrite."
        )
    if version not in SUPPORTED_VERSIONS:
        raise ValueError(
            f"Existing snapshot at {path} has unsupported version {version!r}. "
            "Refusing to overwrite."
        )

    # Every identifier an entry carries points at its own index, so a fresh
    # entry can be matched to it by whichever of them it shares. A v1 entry
    # only has a name, which is exactly how it used to be looked up.
    controls = payload.get("controls") or []
    index: dict[str, int] = {}
    for i, entry in enumerate(controls):
        for key in (entry.get("uuid"), entry.get("path"), entry.get("name")):
            if key and key not in index:
                index[key] = i
    return list(controls), index


def _write_json_atomic(path: str, payload: dict) -> None:
    """Write to a sibling temp file then rename — avoids half-written JSON."""
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix=".snapshot_", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
        os.replace(tmp, path)
    except Exception:
        # Best-effort cleanup of the temp file on failure.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Public — load
# ---------------------------------------------------------------------------


def load_scene_snapshot(path: str) -> LoadResult:
    """Read a snapshot JSON and replace matching scene controls in-place."""
    with open(path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)

    fmt = payload.get("format")
    version = payload.get("version")
    if fmt != SNAPSHOT_FORMAT:
        raise ValueError(f"Unknown snapshot format: {fmt!r}")
    if version not in SUPPORTED_VERSIONS:
        raise ValueError(f"Unsupported snapshot version: {version!r}")

    result = LoadResult(path=path)

    with undo_chunk("Load Scene Controls"):
        for entry in payload.get("controls", []):
            name = entry.get("name")
            if not name:
                continue

            target, how = _resolve_target(entry)
            if how == "ambiguous":
                result.ambiguous.append(name)
                continue
            if not target:
                result.missing.append(name)
                continue

            try:
                _apply_shapes_data(target, entry.get("shapes") or [])
                # Re-read post-rebuild: a topology change replaces the shape
                # nodes, so the pre-restore list would point at deleted ones.
                curve_shapes = list_curve_shapes(cmds, target, visible_only=True)
                colors = entry.get("colors")
                if colors is not None:
                    _apply_shape_colors(curve_shapes, colors)
                elif "color" in entry:
                    # v1/v2 snapshot: one colour was saved for the whole
                    # control. Applying it to every curve matches what those
                    # versions actually restored, not what should have been
                    # captured — see SNAPSHOT_VERSION history above.
                    color_utils.apply_override_color(curve_shapes, entry.get("color"))
                _apply_pivot(target, entry.get("pivot"))
            except CurveIsDriven as reason:
                log.warning("snapshot: skipped %s -- its curves changed since the "
                            "save and %s; rebuilding them would break the rig",
                            name, reason)
                continue
            except Exception:
                log.exception("snapshot: failed to restore %s", name)
                continue

            result.replaced.append(name)
            result.matched_by[target] = how

    log.info(
        "scene snapshot loaded: %d replaced, %d missing, %d ambiguous (path=%s)",
        len(result.replaced),
        len(result.missing),
        len(result.ambiguous),
        path,
    )
    loose = result.loosely_matched
    if loose:
        log.warning(
            "scene snapshot: %d control(s) matched by path or namespace rather "
            "than by identity or exact name: %s",
            len(loose),
            ", ".join(loose),
        )
    return result
