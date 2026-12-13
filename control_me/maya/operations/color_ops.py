"""Selection-driven colour override actions (toolbar recolor buttons)."""
from __future__ import annotations

import maya.cmds as cmds

from control_me.config import DEFAULT_SIDE_COLORS
from control_me.logging_config import log
from control_me.maya import color
from control_me.maya.control import list_curve_shapes
from control_me.maya.operations._selection import selected_transforms
from control_me.maya.operations.undo import undo_chunk


def set_selected_controls_color(rgb: tuple[float, float, float]) -> int:
    """Override the display colour of every selected control's curve shapes.

    Enables RGB colour override on each nurbsCurve shape of every selected
    transform and sets it to ``rgb`` (0-1 floats). Wrapped in one undo chunk,
    so the whole batch is a single Ctrl+Z. Returns the number of transforms
    recoloured (``0`` when nothing is selected).
    """
    sel = selected_transforms(cmds, long=True)
    if not sel:
        return 0
    with undo_chunk("Set Control Color"):
        for node in sel:
            shapes = list_curve_shapes(cmds, node)
            color.set_override_rgb(shapes, rgb)
    log.debug("set_selected_controls_color: %d control(s) -> %r", len(sel), rgb)
    return len(sel)


def reset_selected_controls_color() -> int:
    """Disable the colour override on every selected control's curve shapes.

    Restores each shape to its default (layer/draw-based) colour. Wrapped in
    one undo chunk. Returns the number of transforms reset (``0`` when nothing
    is selected).
    """
    sel = selected_transforms(cmds, long=True)
    if not sel:
        return 0
    with undo_chunk("Reset Control Color"):
        for node in sel:
            shapes = list_curve_shapes(cmds, node)
            color.reset_override(shapes)
    log.debug("reset_selected_controls_color: %d control(s)", len(sel))
    return len(sel)


# Left / right / centre colours used by "By side" when none are passed in.
SIDE_COLORS = DEFAULT_SIDE_COLORS


def set_selected_controls_color_by_side(
    user_tokens: tuple[str, str] | None = None,
    colors: dict | None = None,
    center_token: str | None = None,
) -> int:
    """Colour each selected control by its side (left / right / centre).

    ``colors`` maps ``"l"``, ``"r"`` and ``"c"`` to 0-1 RGB tuples (the
    Settings > Sides choice); anything missing falls back to the defaults
    (left red, right blue, centre yellow).

    ``center_token`` is optional: blank, every control without a left/right
    token is centre; set, only controls whose name contains it are coloured
    as centre and the rest are left alone.

    The side comes from the control's name with the same rules Mirror uses
    (``user_tokens`` first, then the built-in L/R patterns). One undo chunk.
    Returns the number of transforms recoloured (``0`` when nothing is
    selected).
    """
    from control_me.maya.operations.mirror import side_of

    sel = selected_transforms(cmds, long=True)
    if not sel:
        return 0
    palette = {**SIDE_COLORS, **(colors or {})}
    with undo_chunk("Set Control Color By Side"):
        for node in sel:
            side = side_of(node, user_tokens)
            if side == "c" and center_token and center_token not in node.rpartition("|")[2]:
                continue
            shapes = list_curve_shapes(cmds, node)
            color.set_override_rgb(shapes, palette[side])
    log.debug("set_selected_controls_color_by_side: %d control(s)", len(sel))
    return len(sel)


def set_selected_line_width(width: float) -> int:
    """Set ``lineWidth`` on every selected control's curve shapes.

    ``width`` below 0 restores Maya's default (``-1`` = use the preference).
    One undo chunk. Returns the number of transforms changed (``0`` when
    nothing is selected).
    """
    sel = selected_transforms(cmds, long=True)
    if not sel:
        return 0
    value = float(width) if width > 0 else -1.0
    with undo_chunk("Set Control Line Width"):
        for node in sel:
            for shape in list_curve_shapes(cmds, node):
                cmds.setAttr(f"{shape}.lineWidth", value)
    log.debug("set_selected_line_width: %d control(s) -> %r", len(sel), value)
    return len(sel)
