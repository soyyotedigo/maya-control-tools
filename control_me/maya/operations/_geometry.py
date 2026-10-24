"""Flat-axis detection and reorientation lookup — shared by ``create`` and
``replace``.
"""
from __future__ import annotations

# Rotation lookup: (from_flat_axis, to_flat_axis) → (rx, ry, rz).
ORIENT: dict[tuple[str, str], tuple[int, int, int]] = {
    ('Z', 'Y'): (-90,  0,   0),   # XY  → XZ
    ('Z', 'X'): (  0, 90,   0),   # XY  → YZ
    ('Y', 'Z'): ( 90,  0,   0),   # XZ  → XY
    ('Y', 'X'): (  0,  0, -90),   # XZ  → YZ
    ('X', 'Z'): (  0, -90,  0),   # YZ  → XY
    ('X', 'Y'): (  0,  0,  90),   # YZ  → XZ
}


def flat_axis(sx: float, sy: float, sz: float) -> str | None:
    """Return the axis letter with the least spread, or None when the shape is 3D.

    A shape is considered flat when its thinnest axis is < 15 % of the
    largest axis.
    """
    max_s = max(sx, sy, sz)
    if max_s == 0:
        return None
    pairs: list[tuple[str, float]] = [('X', sx), ('Y', sy), ('Z', sz)]
    axis, min_s = min(pairs, key=lambda p: p[1])
    return axis if (min_s / max_s) < 0.15 else None
