"""Edge-to-curve connectivity helpers (grouping mesh edges into paths)."""
from __future__ import annotations

from collections import defaultdict

import maya.cmds as cmds

from control_me.maya import om2_utils


def group_connected_edges(edges: list[str]) -> list[list[str]]:
    """Split a flat edge list into connected-component groups.

    Uses cmds.polyInfo to get vertex pairs, then union-find to cluster
    edges that share vertices.

    Args:
        edges: List of Maya edge component strings (e.g. ``"pCube1.e[0]"``).

    Returns:
        List of groups; each group is a list of edge component strings.
    """
    edge_verts: dict[str, tuple[int, int]] = {}

    # Try OM2 first (fast path in Maya).  On the first failure fall back to a
    # single batch cmds.polyInfo call so the mock in tests works correctly.
    om2_ok = True
    for edge in edges:
        mesh, idx_str = edge.split(".e[")
        idx = int(idx_str.rstrip("]"))
        try:
            v0, v1 = om2_utils.get_mesh_edge_vertices(mesh, idx)
            if not (isinstance(v0, int) and isinstance(v1, int)):
                raise TypeError("OM2 not available")
            edge_verts[edge] = (v0, v1)
        except Exception:
            om2_ok = False
            break

    if not om2_ok:
        # Fallback: single batch call; result order matches input edge order.
        edge_verts = {}
        info_list = cmds.polyInfo(edges, edgeToVertex=True) or []
        for edge, info in zip(edges, info_list):
            parts = info.split(":")[-1].split()
            edge_verts[edge] = (int(parts[0]), int(parts[1]))

    parent: dict[int, int] = {}

    def find(x: int) -> int:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: int, y: int) -> None:
        parent[find(x)] = find(y)

    for v1, v2 in edge_verts.values():
        union(v1, v2)

    groups: dict[int, list[str]] = {}
    for edge, (v1, _) in edge_verts.items():
        groups.setdefault(find(v1), []).append(edge)

    return list(groups.values())


def group_has_branching(edges: list[str]) -> bool:
    """Return True if any vertex has more than 2 of the given edges meeting it.

    A branching vertex means the edges cannot form a single continuous,
    non-branching path — ``polyToCurve`` would silently drop edges.

    Args:
        edges: List of Maya edge component strings.
    """
    deg: dict[int, int] = defaultdict(int)
    for edge in edges:
        mesh, idx_str = edge.split(".e[")
        idx = int(idx_str.rstrip("]"))
        try:
            v1, v2 = om2_utils.get_mesh_edge_vertices(mesh, idx)
            if not (isinstance(v1, int) and isinstance(v2, int)):
                raise TypeError("OM2 not available")
        except Exception:
            info = cmds.polyInfo(edge, edgeToVertex=True)
            parts = info[0].split(":")[-1].split()
            v1, v2 = int(parts[0]), int(parts[1])
        deg[v1] += 1
        deg[v2] += 1
    return any(d > 2 for d in deg.values())
