"""
Maya control operations — heavy Maya logic extracted from views.

All public functions here require an active Maya session. They are
imported lazily (inside Maya-guarded method bodies) so this module
never loads during standalone execution.

Split into submodules by responsibility (undo, edge helpers, creation,
replacement, CV ops, mirror, colour) — this package re-exports the full
public API so ``from control_me.maya.operations import X`` keeps working
unchanged for every caller.
"""
from __future__ import annotations

from control_me.maya.operations.color_ops import (
    reset_selected_controls_color,
    set_selected_controls_color,
    set_selected_controls_color_by_side,
    set_selected_line_width,
)
from control_me.maya.operations.create import (
    create_control_from_curves,
    create_control_from_edges,
    create_control_from_isoparms,
    drop_controls_at_origin,
)
from control_me.maya.operations.cv_ops import (
    CvSnapshot,
    MoveDragSession,
    RotateDragSession,
    ScaleDragSession,
    center_control_cvs_on_pivot,
    center_pivot_on_cvs,
    center_selected_cvs_on_pivot,
    center_selected_pivots_on_cvs,
    ensure_snapshots_for_selection,
    move_control_cvs,
    move_selected_cvs,
    reset_selected_cvs,
    restore_cv_positions,
    rotate_control_cvs,
    rotate_control_cvs_around,
    rotate_selected_cvs,
    rotate_selected_cvs_around,
    scale_control_cvs,
    scale_selected_cvs,
    snapshot_cv_positions,
)
from control_me.maya.operations.edge_helpers import (
    group_connected_edges,
    group_has_branching,
)
from control_me.maya.operations.mirror import (
    detect_side_tokens,
    mirror_name,
    mirror_selected_controls,
)
from control_me.maya.operations.replace import (
    replace_control,
    replace_controls_in_selection,
)
from control_me.maya.operations.shape_ops import (
    copy_shape_to_selected,
    match_size_to_active,
)
from control_me.maya.operations.undo import undo_chunk

__all__ = [
    "CvSnapshot",
    "MoveDragSession",
    "RotateDragSession",
    "ScaleDragSession",
    "center_control_cvs_on_pivot",
    "copy_shape_to_selected",
    "match_size_to_active",
    "set_selected_controls_color_by_side",
    "set_selected_line_width",
    "center_pivot_on_cvs",
    "center_selected_cvs_on_pivot",
    "center_selected_pivots_on_cvs",
    "create_control_from_curves",
    "create_control_from_edges",
    "create_control_from_isoparms",
    "detect_side_tokens",
    "drop_controls_at_origin",
    "ensure_snapshots_for_selection",
    "group_connected_edges",
    "group_has_branching",
    "mirror_name",
    "move_control_cvs",
    "move_selected_cvs",
    "mirror_selected_controls",
    "replace_control",
    "replace_controls_in_selection",
    "reset_selected_controls_color",
    "reset_selected_cvs",
    "restore_cv_positions",
    "rotate_control_cvs",
    "rotate_control_cvs_around",
    "rotate_selected_cvs",
    "rotate_selected_cvs_around",
    "scale_control_cvs",
    "scale_selected_cvs",
    "set_selected_controls_color",
    "snapshot_cv_positions",
    "undo_chunk",
]
