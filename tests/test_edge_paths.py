"""Tests for control_me.model.edge_paths — pure graph code, no Maya."""
from __future__ import annotations

from control_me.model.edge_paths import merge_edges_into_paths


def _covered(path):
    return {frozenset(p) for p in zip(path, path[1:])}


def _assert_walkable(path, edges):
    """Every step of *path* is a real edge, and every edge is visited."""
    real = {frozenset(e) for e in edges}
    steps = _covered(path)
    assert steps <= real
    assert steps == real


def test_empty_input():
    assert merge_edges_into_paths([]) == []


def test_single_edge():
    assert merge_edges_into_paths([(0, 1)]) in ([[0, 1]], [[1, 0]])


def test_closed_loop_is_one_closed_path():
    edges = [(0, 1), (1, 2), (2, 3), (3, 0)]
    (path,) = merge_edges_into_paths(edges)
    assert path[0] == path[-1]
    assert len(path) == 5
    _assert_walkable(path, edges)


def test_cube_wireframe_becomes_one_path():
    # 8 vertices of degree 3 -> 4 trails without retracing; chained into 1.
    edges = [
        (0, 1), (1, 2), (2, 3), (3, 0),
        (4, 5), (5, 6), (6, 7), (7, 4),
        (0, 4), (1, 5), (2, 6), (3, 7),
    ]
    paths = merge_edges_into_paths(edges)
    assert len(paths) == 1
    _assert_walkable(paths[0], edges)


def test_star_branching_becomes_one_path():
    edges = [(0, 1), (0, 2), (0, 3), (0, 4), (0, 5)]
    (path,) = merge_edges_into_paths(edges)
    _assert_walkable(path, edges)


def test_sphere_like_grid_uses_no_retrace_when_euler_path_exists():
    # Two rings joined by 4 spokes plus 2 poles: all degree 4 except none odd.
    ring_a = [(i, (i + 1) % 4) for i in range(4)]
    ring_b = [(4 + i, 4 + (i + 1) % 4) for i in range(4)]
    spokes = [(i, i + 4) for i in range(4)]
    poles = [(8, i) for i in range(4)] + [(9, 4 + i) for i in range(4)]
    edges = ring_a + ring_b + spokes + poles
    (path,) = merge_edges_into_paths(edges)
    _assert_walkable(path, edges)
    assert len(path) - 1 == len(edges)  # every edge exactly once


def test_disconnected_pieces_stay_separate():
    edges = [(0, 1), (1, 2), (10, 11), (11, 12)]
    paths = merge_edges_into_paths(edges)
    assert len(paths) == 2


def test_duplicate_and_degenerate_edges_ignored():
    edges = [(0, 1), (1, 0), (1, 1), (1, 2)]
    (path,) = merge_edges_into_paths(edges)
    assert len(path) == 3


def test_tuple_vertices_across_meshes():
    edges = [(("a", 0), ("a", 1)), (("b", 0), ("b", 1))]
    assert len(merge_edges_into_paths(edges)) == 2


# ---------------------------------------------------------------------------
# merge_linear_polylines
# ---------------------------------------------------------------------------

from control_me.model.edge_paths import merge_linear_polylines  # noqa: E402


def test_polylines_one_segment_each_weld_into_one():
    # Square wireframe split into 4 separate 2-CV curves, endpoints a hair apart.
    lines = [
        [(0, 0, 0), (1, 0, 0)],
        [(1.00001, 0, 0), (1, 1, 0)],
        [(1, 1, 0), (0, 1, 0)],
        [(0, 1, 0), (0, 0, 0.00001)],
    ]
    (merged,) = merge_linear_polylines(lines, tolerance=1e-3)
    assert len(merged) == 5
    assert merged[0] == merged[-1]


def test_polylines_branching_star_merges():
    lines = [[(0, 0, 0), (1, 0, 0)], [(0, 0, 0), (0, 1, 0)], [(0, 0, 0), (0, 0, 1)]]
    assert len(merge_linear_polylines(lines, tolerance=1e-3)) == 1


def test_polylines_far_apart_stay_separate():
    lines = [[(0, 0, 0), (1, 0, 0)], [(5, 0, 0), (6, 0, 0)]]
    assert len(merge_linear_polylines(lines, tolerance=1e-3)) == 2


def test_polylines_weld_across_grid_cell_boundary():
    # 0.0999 and 0.1001 fall in different cells of size 0.01 but are within tolerance.
    lines = [[(0, 0, 0), (0.0999, 0, 0)], [(0.1001, 0, 0), (0.2, 0, 0)]]
    assert len(merge_linear_polylines(lines, tolerance=0.01)) == 1


# ---------------------------------------------------------------------------
# merge_linear_shapes
# ---------------------------------------------------------------------------

from control_me.model.edge_paths import merge_linear_shapes  # noqa: E402


def _seg(a, b, color=None, degree=1):
    return {"cv_positions": [a, b], "degree": degree, "knots": [0.0, 1.0], "form": 0, "color": color}


def test_shapes_per_edge_square_becomes_one_shape():
    shapes = [
        _seg((0, 0, 0), (1, 0, 0)), _seg((1, 0, 0), (1, 1, 0)),
        _seg((1, 1, 0), (0, 1, 0)), _seg((0, 1, 0), (0, 0, 0)),
    ]
    (merged,) = merge_linear_shapes(shapes)
    assert merged["degree"] == 1
    assert len(merged["cv_positions"]) == 5
    assert len(merged["knots"]) == 5


def test_shapes_different_colors_not_merged_together():
    shapes = [_seg((0, 0, 0), (1, 0, 0), (1, 0, 0)), _seg((1, 0, 0), (2, 0, 0), (0, 0, 1))]
    merged = merge_linear_shapes(shapes)
    assert len(merged) == 2
    assert {m["color"] for m in merged} == {(1, 0, 0), (0, 0, 1)}


def test_shapes_cubic_passes_through_untouched():
    cubic = {"cv_positions": [(0, 0, 0)] * 4, "degree": 3, "knots": [0] * 6, "form": 0, "color": None}
    shapes = [cubic, _seg((0, 0, 0), (1, 0, 0)), _seg((1, 0, 0), (2, 0, 0))]
    merged = merge_linear_shapes(shapes)
    assert merged[0] is cubic
    assert len(merged) == 2


def test_shapes_nothing_to_merge_returns_input_order():
    shapes = [_seg((0, 0, 0), (1, 0, 0)), _seg((5, 0, 0), (6, 0, 0))]
    assert merge_linear_shapes(shapes) == shapes
