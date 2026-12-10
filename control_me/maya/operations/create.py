"""High-level control creation — from mesh edges, NURBS surface isoparms,
existing curves, or the shape library (drag-and-drop).
"""
from __future__ import annotations

import maya.cmds as cmds

from control_me.logging_config import log
from control_me.maya import om2_utils
from control_me.maya.control import Control
from control_me.maya.operations._geometry import ORIENT, flat_axis
from control_me.maya.operations.edge_helpers import group_connected_edges, group_has_branching
from control_me.maya.operations.undo import undo_chunk
from control_me.model.edge_paths import (
    WELD_FRACTION,
    merge_edges_into_paths,
    merge_linear_polylines,
    merge_linear_shapes,
)


def create_control_from_edges(edges: list[str]) -> tuple[Control, list[dict]]:
    """Convert a list of Maya edges to a NURBS curve control.

    Groups edges by connectivity, converts each group to a curve, and
    parents all shapes under one new transform node.  The pivot is
    centred after all shapes are collected.

    Args:
        edges: Expanded edge component strings (``filterExpand`` output).

    Returns:
        ``(control, shapes_data)`` where *control* wraps the new
        transform node and *shapes_data* is ready for ``db.save_custom_shape``.

    Raises:
        RuntimeError: If every edge group fails to convert.
    """
    groups = group_connected_edges(edges)
    transform = cmds.createNode("transform", name="ctrl_tmp")
    succeeded = 0

    for group in groups:
        if group_has_branching(group):
            # Branching topology (e.g. spheres, platonic solids) —
            # polyToCurve can't follow it, so walk every edge in one
            # continuous linear curve (Euler trail; see model.edge_paths).
            _add_merged_edge_curves(group, transform)
            succeeded += 1
            continue

        # Non-branching path — polyToCurve works cleanly.
        cmds.select(group)
        try:
            curve_node = cmds.polyToCurve(form=2, degree=1)[0]
        except Exception:
            try:
                curve_node = cmds.polyToCurve(form=0, degree=1)[0]
            except Exception:
                log.warning(
                    "create_control_from_edges: failed to convert group (first edge: %r)",
                    group[0] if group else "?",
                )
                continue

        _cut_from_mesh(curve_node)
        for sh in (cmds.listRelatives(curve_node, shapes=True, fullPath=True) or []):
            cmds.parent(sh, transform, relative=True, shape=True)
        cmds.delete(curve_node)
        succeeded += 1

    if succeeded == 0:
        cmds.delete(transform)
        raise RuntimeError("Could not convert any edge group to a curve.")

    ctrl, shapes_data = _finish_created_control(transform)
    log.debug("create_control_from_edges: created %r with %d shape(s)", transform, len(shapes_data))
    return ctrl, shapes_data


def _cut_from_mesh(curve_node: str) -> None:
    """Freeze a ``polyToCurve`` result and delete the node that drives it,
    leaving the mesh it was read from exactly as it was.

    The usual ``cmds.delete(curve, constructionHistory=True)`` must not be
    used here: Aztek's walks on up the history past the polyEdgeToCurve
    node and deletes the source mesh's shape too -- Create from edges
    destroyed the user's mesh. Cutting the one input connection keeps the
    curve as last evaluated, in Maya and in Aztek.
    """
    for shape in cmds.listRelatives(curve_node, shapes=True, fullPath=True) or []:
        inputs = cmds.listConnections(
            f"{shape}.create", plugs=True, source=True, destination=False) or []
        for plug in inputs:
            cmds.disconnectAttr(plug, f"{shape}.create")
            cmds.delete(plug.split(".", 1)[0])


# Segments per span when an isoparm is traced as a polyline: enough that a
# sphere's circles read as round at control size.
SURFACE_SAMPLES_PER_SPAN = 8


def create_control_from_isoparms(isoparms: list[str]) -> tuple[Control, list[dict]]:
    """Convert NURBS surface isoparms to a control of as few curves as possible.

    Each isoparm (``"surfShape.u[0.5]"``) is traced on the surface as a
    polyline, then the lot is merged like a mesh wireframe (an Euler-trail
    walk over the welded points, see model.edge_paths): a sphere's
    meridians and circles come out as ONE linear curve. Reported live: one
    cubic curve per isoparm split a sphere into a pile of separate pieces.

    Every polyline is sampled at the parameters of every isoparm running
    the other way, so wherever two isoparms cross they share the exact same
    surface point and weld; SURFACE_SAMPLES_PER_SPAN points in between keep
    it round. Isoparms that collapse to a point (a sphere's poles) weld
    into nothing.

    Raises:
        RuntimeError: If no isoparm produced a usable curve.
    """
    by_surface: dict[str, tuple[set, set]] = {}
    for iso in isoparms:
        parsed = _parse_isoparm(iso)
        if parsed is None:
            log.warning("create_control_from_isoparms: cannot read isoparm %r", iso)
            continue
        surface, direction, value = parsed
        us, vs = by_surface.setdefault(surface, (set(), set()))
        (us if direction == "u" else vs).add(value)

    polylines: list[list[tuple[float, float, float]]] = []
    for surface, (us, vs) in by_surface.items():
        try:
            polylines += _isoparm_polylines(surface, sorted(us), sorted(vs))
        except Exception:
            log.exception("create_control_from_isoparms: failed on %s", surface)

    points = [p for line in polylines for p in line]
    paths = []
    if points:
        size = max(max(p[i] for p in points) - min(p[i] for p in points) for i in range(3))
        paths = [path for path in merge_linear_polylines(
            polylines, max(size * WELD_FRACTION, 1e-6)) if len(path) >= 2]
    if not paths:
        raise RuntimeError("Could not extract any curve from the selected surface.")

    transform = cmds.createNode("transform", name="ctrl_tmp")
    for path in paths:
        crv = om2_utils.create_nurbs_curve(path, [float(i) for i in range(len(path))], 1)
        for sh in (cmds.listRelatives(crv, shapes=True, fullPath=True) or []):
            cmds.parent(sh, transform, relative=True, shape=True)
        cmds.delete(crv)

    ctrl, shapes_data = _finish_created_control(transform)
    log.debug("create_control_from_isoparms: created %r with %d shape(s) from %d isoparm(s)",
              transform, len(shapes_data), len(isoparms))
    return ctrl, shapes_data


def _parse_isoparm(iso: str) -> tuple[str, str, float] | None:
    """``"surfShape.u[0.5]"`` -> ``("surfShape", "u", 0.5)``, or None.

    Split at the FIRST dot: Maya node names never contain one, while the
    parameter itself usually does.
    """
    surface, _, comp = iso.partition(".")
    if not surface or len(comp) < 4 or comp[0] not in "uv" or comp[1] != "[":
        return None
    try:
        return surface, comp[0], float(comp[2:comp.index("]")])
    except ValueError:
        return None


def _sample_params(breaks: list[float], per_span: int) -> list[float]:
    """``breaks`` (sorted, deduplicated) plus ``per_span - 1`` evenly spaced
    values inside each interval between consecutive ones."""
    out: list[float] = []
    for a, b in zip(breaks, breaks[1:]):
        out += [a + (b - a) * i / per_span for i in range(per_span)]
    out.append(breaks[-1])
    return out


def _breaks(values, lo: float, hi: float) -> list[float]:
    found: list[float] = []
    for value in sorted({lo, hi, *values}):
        if lo - 1e-9 <= value <= hi + 1e-9 and not (found and abs(value - found[-1]) < 1e-9):
            found.append(value)
    return found


def _isoparm_polylines(surface: str, us: list[float], vs: list[float]) -> list[list]:
    """Trace each isoparm of one surface as a polyline through every crossing."""
    knot_us, knot_vs = om2_utils.get_nurbs_surface_isoparm_params(surface)
    (u0, u1), (v0, v1) = om2_utils.get_nurbs_surface_domain(surface)
    # Sampled across its whole domain (both ends, so a periodic circle
    # closes on itself), at every crossing isoparm's parameter.
    along_v = _sample_params(_breaks(list(knot_vs) + list(vs), v0, v1), SURFACE_SAMPLES_PER_SPAN)
    along_u = _sample_params(_breaks(list(knot_us) + list(us), u0, u1), SURFACE_SAMPLES_PER_SPAN)
    lines = []
    for u in us:
        lines.append(om2_utils.get_nurbs_surface_points(surface, [(u, v) for v in along_v]))
    for v in vs:
        lines.append(om2_utils.get_nurbs_surface_points(surface, [(u, v) for u in along_u]))
    return lines


def _finish_created_control(transform: str) -> tuple[Control, list[dict]]:
    """Centre the pivot, lay a flat result on the XZ plane, capture shapes."""
    cmds.xform(transform, centerPivots=True)

    # Normalize flat shapes to XZ plane (Y-up).
    bb = cmds.exactWorldBoundingBox(transform)
    sx, sy, sz = bb[3] - bb[0], bb[4] - bb[1], bb[5] - bb[2]
    flat = flat_axis(sx, sy, sz)
    if flat and flat != 'Y':
        rx, ry, rz = ORIENT.get((flat, 'Y'), (0, 0, 0))
        if rx or ry or rz:
            cmds.rotate(rx, ry, rz, transform, objectSpace=True)
            cmds.makeIdentity(transform, apply=True, t=1, r=1, s=1, n=0)
            cmds.xform(transform, centerPivots=True)

    ctrl = Control(name=transform)
    return ctrl, ctrl.get_all_shapes_data()


def _add_merged_edge_curves(edges: list[str], transform: str) -> None:
    """Parent one linear curve per connected piece of *edges* under *transform*."""
    pairs = []
    for edge in edges:
        mesh, idx_str = edge.split(".e[")
        v1, v2 = om2_utils.get_mesh_edge_vertices(mesh, int(idx_str.rstrip("]")))
        pairs.append(((mesh, v1), (mesh, v2)))

    points_by_mesh: dict[str, list[tuple[float, float, float]]] = {}
    for path in merge_edges_into_paths(pairs):
        points = []
        for mesh, vtx in path:
            if mesh not in points_by_mesh:
                points_by_mesh[mesh] = om2_utils.get_mesh_world_points(mesh)
            points.append(points_by_mesh[mesh][vtx])
        crv = om2_utils.create_nurbs_curve(points, [float(i) for i in range(len(points))], 1)
        for sh in (cmds.listRelatives(crv, shapes=True, fullPath=True) or []):
            cmds.parent(sh, transform, relative=True, shape=True)
        cmds.delete(crv)


def create_control_from_curves(transforms: list[str]) -> tuple[Control | None, list[dict]]:
    """Capture shapes_data from existing NURBS curve transforms.

    Args:
        transforms: List of Maya transform node names containing NURBS curves.

    Returns:
        ``(control, shapes_data)`` where *control* wraps the first
        transform and *shapes_data* combines all shapes from every node.
    """
    shapes_data: list[dict] = []
    first_ctrl: Control | None = None
    for t in transforms:
        ctrl = Control(name=t)
        if first_ctrl is None:
            first_ctrl = ctrl
        shapes_data.extend(ctrl.get_all_shapes_data())
    # A control built one curve per mesh edge would otherwise land in the
    # library as 100+ separate shapes; the scene control is left as is.
    captured = len(shapes_data)
    shapes_data = merge_linear_shapes(shapes_data)
    if len(shapes_data) < captured:
        log.debug("create_control_from_curves: merged %d linear shape(s) into %d",
                  captured, len(shapes_data))
    log.debug(
        "create_control_from_curves: captured %d shape(s) from %d transform(s)",
        len(shapes_data), len(transforms),
    )
    return first_ctrl, shapes_data


def drop_controls_at_origin(shapes: list[dict]) -> list[str]:
    """Create one control per shape dict, each centred at world origin.

    Used by the viewport drag-and-drop handler. For every shape:

    1. Build the control from the library dict.
    2. Normalise its scale to one unit.
    3. Offset its CVs so the geometry is centred at (0, 0, 0).
    4. Re-apply the library colour if one is stored.

    Wraps all creation in a single undo chunk and selects the created
    transforms at the end.

    Args:
        shapes: List of shape dicts (as returned by ``db.get_shape``).

    Returns:
        List of created Maya transform node names.
    """
    from control_me.model.shape_data import decode_color

    created: list[str] = []
    with undo_chunk("Drop Control"):
        for shape in shapes:
            node = Control.create_from_db(shape)
            ctrl = Control(name=node)
            ctrl.normalize_scale()

            bb = cmds.exactWorldBoundingBox(node)
            cx = (bb[0] + bb[3]) / 2.0
            cy = (bb[1] + bb[4]) / 2.0
            cz = (bb[2] + bb[5]) / 2.0
            for sh in (cmds.listRelatives(node, shapes=True, fullPath=True) or []):
                cmds.move(
                    -cx, -cy, -cz, f"{sh}.cv[*]",
                    relative=True, worldSpace=True,
                )
            cmds.xform(node, centerPivots=True)

            rgb_color = decode_color(shape.get("color"))
            if rgb_color:
                ctrl.set_color(rgb_color)
            created.append(node)

    if created:
        cmds.select(created)
    return created
