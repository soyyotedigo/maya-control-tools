"""Merge mesh edges into as few continuous polylines as possible.

Pure graph code (no Maya): the input is a list of vertex pairs, the output
is a list of vertex sequences.  Each connected piece of the edge graph comes
back as ONE sequence that visits every edge, so a wireframe sphere becomes a
single linear curve instead of one curve per edge.

Algorithm, per connected component:

1. Hierholzer's algorithm finds an Euler trail/circuit.  When the component
   has odd-degree vertices, a virtual vertex joined to all of them makes every
   degree even; splitting the resulting circuit at the virtual vertex yields
   the minimum number of edge-disjoint trails (``odd_count / 2``).
2. The trails are chained end to start through the shortest path along
   existing edges (BFS).  Those connector edges are traced twice, which is
   invisible on a degree-1 curve and keeps the shape exact.
"""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Hashable, Sequence, Tuple, TypeVar

V = TypeVar("V", bound=Hashable)

_VIRTUAL = object()


def merge_edges_into_paths(edges: Sequence[tuple[V, V]]) -> list[list[V]]:
    """Return one vertex path per connected component covering every edge.

    Duplicate edges and degenerate ``(v, v)`` edges are ignored.  A closed
    component (every vertex of even degree) returns a path whose first and
    last vertex are equal.

    Args:
        edges: Vertex pairs; vertices can be any hashable (e.g. ``int`` or
            ``(mesh, index)`` tuples when edges span several meshes).

    Returns:
        List of vertex sequences, each with at least two vertices.
    """
    unique: list[tuple[V, V]] = []
    seen: set[frozenset] = set()
    for a, b in edges:
        key = frozenset((a, b))
        if a == b or key in seen:
            continue
        seen.add(key)
        unique.append((a, b))

    adjacency: dict = defaultdict(set)
    for a, b in unique:
        adjacency[a].add(b)
        adjacency[b].add(a)

    paths: list[list[V]] = []
    for component in _components(unique):
        trails = _euler_trails(component)
        paths.append(_chain_trails(trails, adjacency))
    return paths


# typing.Tuple, not tuple[...]: a module-level alias is evaluated at import,
# and Maya 2022's Python 3.7 cannot subscript builtin types.
Point = Tuple[float, float, float]


def merge_linear_polylines(
    polylines: Sequence[Sequence[Point]], tolerance: float
) -> list[list[Point]]:
    """Merge degree-1 curves (as CV lists) into as few polylines as possible.

    CVs closer than *tolerance* are welded into one vertex (the first one
    seen keeps its position), each consecutive CV pair becomes an edge, and
    the edge graph goes through ``merge_edges_into_paths``.  Pieces that
    never touch stay separate.

    Args:
        polylines: CV positions of each linear curve.
        tolerance: Max distance for two CVs to count as the same point.

    Returns:
        CV position lists, one per connected piece.
    """
    cell = max(tolerance, 1e-12)
    grid: dict[tuple[int, int, int], list[int]] = defaultdict(list)
    welded: list[Point] = []

    def vertex_id(p: Point) -> int:
        key = (int(p[0] // cell), int(p[1] // cell), int(p[2] // cell))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for vid in grid[(key[0] + dx, key[1] + dy, key[2] + dz)]:
                        q = welded[vid]
                        if sum((p[i] - q[i]) ** 2 for i in range(3)) <= tolerance ** 2:
                            return vid
        welded.append((p[0], p[1], p[2]))
        grid[key].append(len(welded) - 1)
        return len(welded) - 1

    edges: list[tuple[int, int]] = []
    for line in polylines:
        ids = [vertex_id(p) for p in line]
        edges.extend(zip(ids, ids[1:]))
    return [[welded[v] for v in path] for path in merge_edges_into_paths(edges)]


def _components(edges: list[tuple[V, V]]) -> list[list[tuple[V, V]]]:
    """Group edges into connected components (union-find on vertices)."""
    parent: dict = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in edges:
        parent[find(a)] = find(b)

    groups: dict = defaultdict(list)
    for a, b in edges:
        groups[find(a)].append((a, b))
    return list(groups.values())


def _euler_trails(edges: list[tuple[V, V]]) -> list[list[V]]:
    """Split one connected component into the minimum number of trails."""
    degree: dict = defaultdict(int)
    for a, b in edges:
        degree[a] += 1
        degree[b] += 1
    odd = [v for v, d in degree.items() if d % 2]
    # Hashable, not V: the virtual vertex pairing odd ones is a plain object().
    all_edges: list[tuple[Hashable, Hashable]] = list(edges) + [(_VIRTUAL, v) for v in odd]

    incident: dict = defaultdict(list)  # vertex -> [(edge_id, other_vertex)]
    for eid, (u, w) in enumerate(all_edges):
        incident[u].append((eid, w))
        incident[w].append((eid, u))

    used = [False] * len(all_edges)
    cursor: dict = defaultdict(int)
    start = _VIRTUAL if odd else all_edges[0][0]
    stack = [start]
    circuit: list = []
    while stack:
        v = stack[-1]
        nbs = incident[v]
        while cursor[v] < len(nbs) and used[nbs[cursor[v]][0]]:
            cursor[v] += 1
        if cursor[v] == len(nbs):
            circuit.append(stack.pop())
        else:
            eid, other = nbs[cursor[v]]
            used[eid] = True
            stack.append(other)

    if not odd:
        return [circuit]
    trails: list[list[V]] = []
    current: list[V] = []
    for v in circuit:
        if v is _VIRTUAL:
            if len(current) > 1:
                trails.append(current)
            current = []
        else:
            current.append(v)
    if len(current) > 1:
        trails.append(current)
    return trails


def _shortest_path(adjacency: dict, source: V, targets: set) -> list[V]:
    """BFS from *source* to the nearest vertex in *targets* (inclusive)."""
    if source in targets:
        return [source]
    prev: dict = {source: None}
    queue = deque([source])
    while queue:
        v = queue.popleft()
        for nb in adjacency[v]:
            if nb in prev:
                continue
            prev[nb] = v
            if nb in targets:
                path = [nb]
                while prev[path[-1]] is not None:
                    path.append(prev[path[-1]])
                return path[::-1]
            queue.append(nb)
    return []


def _chain_trails(trails: list[list[V]], adjacency: dict) -> list[V]:
    """Join trails into one path, bridging gaps along existing edges."""
    path = list(trails[0])
    remaining = [list(t) for t in trails[1:]]
    while remaining:
        endpoints = {t[0] for t in remaining} | {t[-1] for t in remaining}
        bridge = _shortest_path(adjacency, path[-1], endpoints)
        target = bridge[-1]
        idx = next(i for i, t in enumerate(remaining) if target in (t[0], t[-1]))
        trail = remaining.pop(idx)
        if trail[0] != target:
            trail.reverse()
        path.extend(bridge[1:])
        path.extend(trail[1:])
    return path


# Weld distance as a fraction of the shapes' size: CVs that come from the
# same mesh vertex coincide to float precision, far below this.
WELD_FRACTION = 1e-4


def merge_linear_shapes(shapes_data: list[dict]) -> list[dict]:
    """Merge the degree-1 shapes of a ``shapes_data`` list into as few as possible.

    Shapes are only merged with others of the same color, so a two-tone
    control keeps its tones.  Non-linear shapes pass through unchanged and
    keep their position in the list; merged shapes follow them.  When
    merging would not reduce the count, *shapes_data* is returned as is.

    Args:
        shapes_data: Shape dicts with ``cv_positions``, ``degree``, ``form``
            and optional ``color`` (as from ``Control.get_all_shapes_data``).

    Returns:
        A new list of shape dicts.
    """
    linear_by_color: dict = defaultdict(list)
    others = []
    for shape in shapes_data:
        if shape.get("degree") == 1 and len(shape.get("cv_positions") or []) >= 2:
            color = shape.get("color")
            linear_by_color[tuple(color) if color else None].append(shape)
        else:
            others.append(shape)

    merged_shapes = []
    for color, group in linear_by_color.items():
        polylines = []
        for shape in group:
            cvs = [tuple(p) for p in shape["cv_positions"]]
            if shape.get("form") and cvs[0] != cvs[-1]:
                cvs.append(cvs[0])  # closed/periodic: walk back to the start
            polylines.append(cvs)
        points = [p for line in polylines for p in line]
        size = max(max(p[i] for p in points) - min(p[i] for p in points) for i in range(3))
        for path in merge_linear_polylines(polylines, max(size * WELD_FRACTION, 1e-6)):
            merged_shapes.append({
                "cv_positions": path,
                "degree": 1,
                "knots": [float(i) for i in range(len(path))],
                "form": 0,
                "color": group[0].get("color"),
            })

    linear_count = sum(len(g) for g in linear_by_color.values())
    if len(merged_shapes) >= linear_count:
        return list(shapes_data)
    return others + merged_shapes
