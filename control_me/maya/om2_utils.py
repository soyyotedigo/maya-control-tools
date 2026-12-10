"""
OpenMaya API 2.0 utilities — fast path for geometry operations.

All functions here use maya.api.OpenMaya (OM2) instead of maya.cmds for
performance-critical operations.  OM2 avoids the MEL interpreter overhead,
works directly with C++ objects, and is the industry-standard approach for
production-quality Maya tools.

Import guard: this module is always imported inside Maya, never in standalone.
"""
from __future__ import annotations

import maya.api.OpenMaya as om

# ---------------------------------------------------------------------------
# DAG helpers
# ---------------------------------------------------------------------------

def dag_path_from_name(name: str) -> om.MDagPath:
    """Return an MDagPath for *name* (transform or shape node)."""
    sel = om.MSelectionList()
    sel.add(name)
    return sel.getDagPath(0)


# ---------------------------------------------------------------------------
# Mesh queries
# ---------------------------------------------------------------------------

def get_mesh_edge_vertices(mesh: str, edge_id: int) -> tuple[int, int]:
    """Return ``(v0, v1)`` vertex indices for a mesh edge.

    Replaces::
        cmds.polyInfo(edge, edgeToVertex=True)

    Args:
        mesh:     Transform or shape node name of the polygon mesh.
        edge_id:  Zero-based edge index.

    Returns:
        Tuple of two vertex indices.
    """
    fn = om.MFnMesh(dag_path_from_name(mesh))
    v0, v1 = fn.getEdgeVertices(edge_id)
    return int(v0), int(v1)


def get_mesh_world_points(mesh: str) -> list[tuple[float, float, float]]:
    """Return world-space ``(x, y, z)`` for every vertex of a mesh, by index.

    One ``MFnMesh.getPoints`` call instead of one ``getPoint`` per vertex.

    Args:
        mesh: Transform or shape node name of the polygon mesh.
    """
    fn = om.MFnMesh(dag_path_from_name(mesh))
    return [(p.x, p.y, p.z) for p in fn.getPoints(om.MSpace.kWorld)]


# ---------------------------------------------------------------------------
# NURBS curve operations
# ---------------------------------------------------------------------------

def create_nurbs_curve(
    points: list[tuple[float, float, float]],
    knots: list[float],
    degree: int,
    periodic: bool = False,
) -> str:
    """Create a NURBS curve via MFnNurbsCurve. Returns transform node name.

    Replaces::
        cmds.curve(p=pts, k=knots, d=deg)

    Args:
        points:   CV positions as (x, y, z) tuples.
        knots:    Knot vector.
        degree:   Curve degree (1 = linear, 3 = cubic).
        periodic: True for a closed/periodic curve.

    Returns:
        Short name of the created transform node.
    """
    m_points = om.MPointArray([om.MPoint(*p) for p in points])
    m_knots = om.MDoubleArray(knots)
    form = om.MFnNurbsCurve.kPeriodic if periodic else om.MFnNurbsCurve.kOpen
    fn = om.MFnNurbsCurve()
    fn.create(m_points, m_knots, degree, form, False, True, om.MObject.kNullObj)
    dag = om.MDagPath.getAPathTo(fn.parent(0))
    return dag.partialPathName()


WORLD_SPACE = om.MSpace.kWorld
OBJECT_SPACE = om.MSpace.kObject


def get_nurbs_cv_positions(
    curve: str,
    space: int | None = None,
) -> list[tuple[float, float, float]]:
    """Extract CV positions from a NURBS curve transform or shape node.

    Replaces::
        cmds.xform(f"{sh}.cv[*]", q=True, t=True, os=True)

    Args:
        curve: Transform or shape node name.
        space: ``om.MSpace`` constant (defaults to ``kObject``).

    Returns:
        List of ``(x, y, z)`` tuples, one per CV.
    """
    if space is None:
        space = OBJECT_SPACE
    fn = om.MFnNurbsCurve(dag_path_from_name(curve))
    return [(p.x, p.y, p.z) for p in fn.cvPositions(space)]


def get_nurbs_cv_positions_or_none(
    curve: str,
    space: int | None = None,
) -> list[tuple[float, float, float]] | None:
    """Like :func:`get_nurbs_cv_positions`, but returns ``None`` instead of a
    silently-empty result when OpenMaya is unavailable or mocked (e.g.
    running tests outside a live Maya session), so callers can fall back
    to a ``cmds``-based read.
    """
    fn = om.MFnNurbsCurve(dag_path_from_name(curve))
    if not isinstance(fn.numCVs, int):
        return None
    if space is None:
        space = OBJECT_SPACE
    return [(p.x, p.y, p.z) for p in fn.cvPositions(space)]


def get_nurbs_curve_data_or_none(
    curve: str,
    space: int | None = None,
) -> dict | None:
    """Bulk-read ``cv_positions``, ``degree`` and ``knots`` for *curve*.

    Returns ``None`` instead of bogus data when OpenMaya is unavailable or
    mocked, so callers can fall back to ``cmds``-based reads.
    """
    fn = om.MFnNurbsCurve(dag_path_from_name(curve))
    if not isinstance(fn.numCVs, int):
        return None
    if space is None:
        space = OBJECT_SPACE
    return {
        "cv_positions": [(p.x, p.y, p.z) for p in fn.cvPositions(space)],
        # int(): Aztek's API hands back a callable int-like (_CInt), which
        # its cmds then refuses as a callback where a number is due.
        "degree": int(fn.degree),
        "knots": list(fn.knots()),
    }


# ---------------------------------------------------------------------------
# Bounding box
# ---------------------------------------------------------------------------

def get_nurbs_surface_isoparm_params(surface: str) -> tuple[list[float], list[float]]:
    """Return ``(u_params, v_params)`` of a NURBS surface's span isoparms.

    These are the distinct knot values inside each direction's domain --
    exactly the lines Maya draws as the surface's wireframe. In a periodic
    direction (a sphere's U) the domain's last value is the first one
    again, so it is dropped.

    Args:
        surface: Transform or shape node name of the NURBS surface.
    """
    fn = om.MFnNurbsSurface(_surface_dag_path(surface))

    def params(knots, domain, periodic):
        lo, hi = domain
        found: list[float] = []
        for k in knots:
            if lo - 1e-9 <= k <= hi + 1e-9 and not any(abs(k - f) < 1e-9 for f in found):
                found.append(float(k))
        if periodic and len(found) > 1 and abs(found[-1] - hi) < 1e-9:
            found.pop()
        return found

    us = params(fn.knotsInU(), fn.knotDomainInU, fn.formInU == om.MFnNurbsSurface.kPeriodic)
    vs = params(fn.knotsInV(), fn.knotDomainInV, fn.formInV == om.MFnNurbsSurface.kPeriodic)
    return us, vs


def _surface_dag_path(surface: str) -> om.MDagPath:
    """DAG path to the surface SHAPE, given the shape or its transform
    (a selected isoparm can be named either way: "nurbsSphere1.u[0.5]")."""
    path = dag_path_from_name(surface)
    if path.apiType() == om.MFn.kTransform:
        path.extendToShape()
    return path


def get_nurbs_surface_domain(surface: str) -> tuple[tuple[float, float], tuple[float, float]]:
    """Return ``((u_min, u_max), (v_min, v_max))`` of a NURBS surface."""
    fn = om.MFnNurbsSurface(_surface_dag_path(surface))
    (u0, u1), (v0, v1) = fn.knotDomainInU, fn.knotDomainInV
    return (float(u0), float(u1)), (float(v0), float(v1))


def get_nurbs_surface_points(
    surface: str, uvs: list[tuple[float, float]]
) -> list[tuple[float, float, float]]:
    """World-space points of a NURBS surface at each ``(u, v)`` parameter."""
    fn = om.MFnNurbsSurface(_surface_dag_path(surface))
    out = []
    for u, v in uvs:
        p = fn.getPointAtParam(u, v, om.MSpace.kWorld)
        out.append((p.x, p.y, p.z))
    return out


def get_bounding_box(dag_node: str) -> om.MBoundingBox:
    """Return the local-space MBoundingBox for a DAG node.

    Replaces::
        cmds.exactWorldBoundingBox(node)   # (world-space variant)

    Note: MBoundingBox.min/max are in the node's local space.  For world
    space, iterate over shapes and use MFnNurbsCurve.boundingBox() after
    applying the world matrix, or continue to use cmds.exactWorldBoundingBox
    for the world-space path.

    Args:
        dag_node: Transform or shape node name.

    Returns:
        ``om.MBoundingBox`` with ``min`` and ``max`` MPoint attributes.
    """
    dag = dag_path_from_name(dag_node)
    fn = om.MFnDagNode(dag)
    return fn.boundingBox
