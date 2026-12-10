"""
ControlPresenter — orchestration layer between ControlMe (view) and the
core operations / ShapeService.

Why a presenter
---------------
The view (``control_me.views.main_view.ControlMe``) used to import seven distinct
helpers from ``control_me.maya.operations`` lazily inside its method bodies, hold
operation-critical state (CV snapshots, drag sessions, selection-sync
guards) as widget attributes, and orchestrate undo chunks. Moving all of
that here gives us:

- a single seam to mock when testing Maya orchestration (no QWidget needed)
- one place where transient state lives, so the Reset button does not
  depend on widget lifetime
- a view that is short enough to read top-to-bottom and only does UI

The presenter is a ``QtCore.QObject`` so it can be parented to the view
and emit Qt signals; it never imports widgets, dialogs, or pixmaps.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from control_me.compat import QtCore, is_maya
from control_me.config import MAX_INLINE_SUBSHAPES
from control_me.model.shape_service import LibraryChangedElsewhere, ShapeService

if TYPE_CHECKING:
    from control_me.maya.operations import (
        MoveDragSession,
        RotateDragSession,
        ScaleDragSession,
    )


# Slider travel that doubles (or halves) the control. The slider runs
# -SLIDER_SPAN..+SLIDER_SPAN, so the ends are 4x and 1/4x.
SLIDER_DOUBLING_STEP = 50
SLIDER_SPAN = 100


def slider_scale_factor(position: int, multiplier: float = 1.0) -> float:
    """Return the scale multiplier for a jog-bar ``position``.

    Exponential, not linear: scale is perceived as a ratio, so halving and
    doubling have to sit the same distance from the centre. A linear map
    puts 2x at +100 and 0.5x at -50, which reads as a lopsided control and
    is why the old slider needed an asymmetric -90..200 range.

    SLIDER_DOUBLING_STEP fixes the curve's shape. It used to be a Settings
    choice ("Step: Fine/Normal/Coarse"), dropped once ``multiplier``
    existed: both answered "the slider does too little", but one did it
    with a number that explains itself and the other with three labels
    about halves of a bar.

    ``multiplier`` (Settings > Scale > Multiplier) amplifies how much the
    same drag does. It scales the *distance from 1.0*, not the factor
    itself: multiplying the factor would make even an untouched slider
    scale by the multiplier, and putting it in the exponent
    (``2 ** (position * multiplier / step)``) explodes -- at 20x a full
    drag would ask for 2**40. Growing and shrinking are amplified as
    reciprocals of each other so the bar stays symmetric, and position 0
    is always exactly 1.0 no matter the multiplier.
    """
    base = 2.0 ** (position / SLIDER_DOUBLING_STEP)
    if multiplier == 1.0:
        return base
    if base >= 1.0:
        return 1.0 + (base - 1.0) * multiplier
    return 1.0 / (1.0 + (1.0 / base - 1.0) * multiplier)


# Scene units the move slider covers across its full travel. The slider is
# a rate, not a position: on release at either end the view recentres it,
# so this bounds how fast a drag moves the shape, never how far it can go.
# Three, not one. One unit edge-to-edge is a barely-visible nudge on a
# normally-sized rig, so the panel shipped a 3x multiplier by default to
# compensate -- which made Move's "1x" mean "a third of the useful
# travel" while Scale's "1x" meant "no amplification". Putting the 3 in
# the base instead lets both multipliers mean the same thing.
SLIDER_UNITS_PER_SPAN = 3.0


def slider_move_distance(
    position: int, units_per_span: float = SLIDER_UNITS_PER_SPAN
) -> float:
    """Return the offset in scene units for a jog-bar ``position``.

    Linear, unlike :func:`slider_scale_factor`. Scale is perceived as a
    ratio, so it needs an exponential map to put halving and doubling the
    same distance from the centre. Distance has no such asymmetry: two
    units is twice one unit at every point on the bar, and an exponential
    map here would make the slider unusable near its own centre, where
    small nudges are exactly what it is for.
    """
    return position / SLIDER_SPAN * units_per_span


# Degrees the rotate slider covers from the notch to either end: a full
# drag is half a turn. Like Move it is a rate, not a position -- the view
# recentres at an end stop, so this bounds speed, never how far it turns.
SLIDER_DEGREES_PER_SPAN = 180.0


def slider_rotate_degrees(
    position: int, degrees_per_span: float = SLIDER_DEGREES_PER_SPAN
) -> float:
    """Return the angle in degrees for a jog-bar ``position``.

    Linear, like :func:`slider_move_distance`: an angle has no ratio to
    preserve, and small turns near the notch are what the bar is for.
    """
    return position / SLIDER_SPAN * degrees_per_span


@dataclass(frozen=True)
class CreateControlResult:
    """Result of ``ControlPresenter.create_control_from_selection``."""

    ok: bool
    key: str = ""
    label: str = ""
    error: str = ""


class _SelectionSyncCtx:
    """Context manager that re-enters only once.

    Used to guard the outliner↔image-grid mirror handlers from each other:
    the first ``with`` acquires the lock and yields True; any nested call
    yields False so the inner handler exits early.
    """

    def __init__(self, presenter: "ControlPresenter") -> None:
        self._presenter = presenter
        self._acquired = False

    def __enter__(self) -> bool:
        if self._presenter._syncing:
            return False
        self._presenter._syncing = True
        self._acquired = True
        return True

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._acquired:
            self._presenter._syncing = False


class ControlPresenter(QtCore.QObject):
    """Orchestrates Maya operations for the ControlMe window."""

    # Emitted whenever the shape library is mutated wholesale (DB import).
    # Granular mutations (save/duplicate/rename/delete) update the view via
    # explicit calls — they don't need this broadcast.
    library_replaced = QtCore.Signal()

    def __init__(self, svc: ShapeService, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._svc = svc
        # CV snapshots keyed by node name. Populated lazily before any scale
        # so ``scale_reset`` can restore original positions even after many
        # scale gestures. Survives across method calls but not across
        # presenter recreation (which is what we want on hot-reload).
        self._cv_snapshots: dict[str, dict] = {}
        # Active drag session — None outside of slider press/release.
        self._scale_drag_session: "ScaleDragSession | None" = None
        # Slider value at the last apply tick — "from where" for the next
        # incremental factor. See slider_scale_factor for the mapping.
        self._scale_drag_last: int = 0
        # How much a scale drag is amplified; Settings writes this. 1.0 is
        # "no amplification" -- see slider_scale_factor. The move slider's
        # equivalent is move_units_per_span below: there the multiplier IS
        # the distance, so it needs no separate field.
        self.scale_multiplier: float = 1.0
        # Same three fields for the move slider. Kept separate from the
        # scale ones rather than shared: both sliders can be mid-drag in
        # the same session, and one closing the other's undo chunk would
        # split a gesture across two Ctrl+Z steps.
        self._move_drag_session: "MoveDragSession | None" = None
        self._move_drag_last: int = 0
        self.move_units_per_span: float = SLIDER_UNITS_PER_SPAN
        # And again for the rotate slider, for the same reason.
        self._rotate_drag_session: "RotateDragSession | None" = None
        self._rotate_drag_last: int = 0
        # Degrees a full rotate drag covers; Settings writes this (180 x the
        # Rotate multiplier). The spinbox typed value is not scaled by it.
        self.rotate_degrees_per_span: float = SLIDER_DEGREES_PER_SPAN
        # How many sub-shapes/curves is reasonable to inline-expand or
        # capture into one shape before warning/refusing -- Settings
        # writes this, same "presenter attribute Settings pushes into"
        # pattern as scale_multiplier/move_units_per_span above.
        # config.MAX_INLINE_SUBSHAPES is only the FIRST-RUN default now,
        # not a hard ceiling -- raising it further is the user's own call
        # (see settings_dialog.py's tooltip on the spin box).
        self.max_inline_subshapes: int = MAX_INLINE_SUBSHAPES
        # Re-entrance guard for the outliner↔image cross-mirror selection.
        self._syncing: bool = False

    # ------------------------------------------------------------------
    # Replace
    # ------------------------------------------------------------------

    def replace_control_shape(
        self,
        shape: dict,
        replace_name: bool = False,
        replace_color: bool = True,
    ) -> int:
        """Replace the shape of every selected Maya control. Returns the
        number of controls actually replaced (0 if nothing selected)."""
        from control_me.maya.operations import replace_controls_in_selection

        try:
            return replace_controls_in_selection(
                shape,
                replace_name=replace_name,
                replace_color=replace_color,
            )
        finally:
            self.invalidate_cv_snapshots()

    # ------------------------------------------------------------------
    # Rotate
    # ------------------------------------------------------------------

    def rotate_cvs(self, axis: str, degrees: float) -> int:
        from control_me.maya.operations import (
            ensure_snapshots_for_selection,
            rotate_selected_cvs,
        )

        # Snapshot first, like every other mutating CV operation here, so the
        # Reset (R) buttons can take this rotation back too.
        ensure_snapshots_for_selection(self._cv_snapshots)
        return rotate_selected_cvs(axis, degrees)

    def invalidate_cv_snapshots(self) -> None:
        """Forget every remembered "original" CV position.

        The Reset (R) buttons restore the CVs as they were when first
        touched. That memory is only meaningful while those CVs are still
        the baseline: Mirror, Copy shape and Replace Control rewrite the
        shape itself, and a Maya Ctrl+Z/Ctrl+Y can move it back and forth
        behind the panel's back. Dropping the memory makes the next
        Scale/Move/Rotate capture the shape as it is NOW, so R never
        resurrects a shape that is no longer there.
        """
        self._cv_snapshots.clear()

    # ------------------------------------------------------------------
    # Mirror
    # ------------------------------------------------------------------

    def mirror_controls(
        self, axis: str = "x", user_tokens: tuple[str, str] | None = None
    ) -> tuple[int, int, int]:
        """Mirror selected controls across ``axis``. Returns
        ``(mirrored, flipped, skipped)`` — see ``mirror_selected_controls``."""
        from control_me.maya.operations import mirror_selected_controls

        try:
            return mirror_selected_controls(axis, user_tokens)
        finally:
            self.invalidate_cv_snapshots()

    def detect_mirror_tokens(self) -> tuple[str, str] | None:
        """Guess the scene's L/R naming pair — see ``detect_side_tokens``."""
        import maya.cmds as cmds

        from control_me.maya.operations import detect_side_tokens

        names = cmds.ls(transforms=True, long=True) or []
        return detect_side_tokens(names)

    # ------------------------------------------------------------------
    # Viewport control colour
    # ------------------------------------------------------------------

    def set_viewport_color(self, rgb: tuple) -> int:
        """Apply an override colour to every selected viewport control.
        Returns the number of controls recoloured."""
        from control_me.maya.operations import set_selected_controls_color

        return set_selected_controls_color(rgb)

    def reset_viewport_color(self) -> int:
        """Clear the colour override on every selected viewport control.
        Returns the number of controls reset."""
        from control_me.maya.operations import reset_selected_controls_color

        return reset_selected_controls_color()

    def set_viewport_color_by_side(
        self,
        user_tokens: tuple[str, str] | None = None,
        colors: dict | None = None,
        center_token: str | None = None,
    ) -> int:
        """Colour each selected control by side, with ``colors`` (keys
        ``l`` / ``r`` / ``c``) or the defaults. With a ``center_token``
        only names containing it get the centre colour. Returns the number
        of selected controls."""
        from control_me.maya.operations import set_selected_controls_color_by_side

        return set_selected_controls_color_by_side(user_tokens, colors, center_token)

    def set_line_width(self, width: float) -> int:
        """Set the curve line width of every selected control (``<= 0``
        restores Maya's default). Returns the number of controls changed."""
        from control_me.maya.operations import set_selected_line_width

        return set_selected_line_width(width)

    # ------------------------------------------------------------------
    # Shape — copy / match size
    # ------------------------------------------------------------------

    def copy_shape_to_selected(self) -> tuple[int, int]:
        """Copy the last-selected control's shape onto the other selected
        ones. Returns ``(copied, skipped)`` -- see ``copy_shape_to_selected``
        in ``maya.operations``."""
        from control_me.maya.operations import copy_shape_to_selected

        try:
            return copy_shape_to_selected()
        finally:
            self.invalidate_cv_snapshots()

    def match_size_to_active(self) -> int:
        """Scale the selected controls to the last-selected one's size.
        Returns the number of controls scaled."""
        from control_me.maya.operations import (
            ensure_snapshots_for_selection,
            match_size_to_active,
        )

        # A scale in all but name: snapshot first so R can take it back.
        ensure_snapshots_for_selection(self._cv_snapshots)
        return match_size_to_active()

    # ------------------------------------------------------------------
    # Scale — drag session lifecycle
    # ------------------------------------------------------------------

    def scale_drag_start(
        self,
        slider_value: int,
        axes: str = "xyz",
        from_center: bool = False,
        scale_together: bool = False,
    ) -> None:
        """Open a drag session. Captures CV snapshots for the current
        Maya selection if not already captured.

        ``axes`` selects which object-space axes the drag scales (default
        ``"xyz"`` = uniform); pass a subset like ``"xz"`` to gate axes.
        ``from_center`` pivots each control on its own CV centroid.
        ``scale_together``, with 2+ controls selected, pivots the whole
        selection on one shared centroid instead — takes priority over
        ``from_center`` in that case; with a single control there is only
        one pivot either way, so it has no effect.
        """
        from control_me.maya.operations import (
            ScaleDragSession,
            ensure_snapshots_for_selection,
        )

        # Close anything still open before opening a new session. A session
        # owns a Maya undo chunk that only ``end()`` closes, and the close is
        # driven by a *separate* Qt event (sliderReleased) — so if that event
        # never arrives, silently overwriting the attribute here would strand
        # the chunk open for the rest of the Maya session and break Ctrl+Z
        # globally. Two undo steps instead of one is the cheap failure; a
        # permanently broken undo queue is not.
        self.scale_drag_end()

        ensure_snapshots_for_selection(self._cv_snapshots)
        self._scale_drag_last = slider_value
        self._scale_drag_session = ScaleDragSession.start(
            axes=axes, from_center=from_center, scale_together=scale_together,
        )

    def scale_drag_apply(self, slider_value: int) -> None:
        """Apply the incremental factor between ``_scale_drag_last`` and the
        new slider value. No-op outside an active drag.
        """
        if self._scale_drag_session is None:
            return
        prev_factor = slider_scale_factor(
            self._scale_drag_last, self.scale_multiplier
        )
        new_factor = slider_scale_factor(slider_value, self.scale_multiplier)
        if abs(new_factor - prev_factor) < 1e-9:
            return
        self._scale_drag_session.apply(new_factor / prev_factor)
        self._scale_drag_last = slider_value

    def scale_drag_end(self) -> None:
        """Close the active drag session (if any) and clear state."""
        if self._scale_drag_session is not None:
            self._scale_drag_session.end()
        self._scale_drag_session = None
        self._scale_drag_last = 0

    # ------------------------------------------------------------------
    # Scale — manual + reset
    # ------------------------------------------------------------------

    def scale_apply_manual(
        self,
        factor: float,
        axes: str = "xyz",
        from_center: bool = False,
        scale_together: bool = False,
    ) -> int:
        """Apply a single scale by direct multiplier ``factor`` (1.0 = no
        change; 2.0 = double size; 0.5 = half). Returns the number of
        controls scaled — 0 for no selection, no change, or an invalid
        (<= 0) factor.

        ``axes`` selects which object-space axes are scaled (default
        ``"xyz"`` = uniform); pass a subset like ``"xz"`` to gate axes.
        ``from_center`` pivots each control on its own CV centroid.
        ``scale_together``, with 2+ controls selected, pivots the whole
        selection on one shared centroid instead — see
        ``scale_drag_start`` for the same note on priority.
        """
        from control_me.maya.operations import (
            ensure_snapshots_for_selection,
            scale_selected_cvs,
        )

        if factor == 1.0 or factor <= 0:
            return 0
        ensure_snapshots_for_selection(self._cv_snapshots)
        return scale_selected_cvs(
            factor, axes=axes, from_center=from_center, scale_together=scale_together
        )

    # ------------------------------------------------------------------
    # Move — drag lifecycle
    # ------------------------------------------------------------------

    def move_drag_start(self, slider_value: int, axes: str = "x") -> None:
        """Open a move-drag session on the picked object-space axes.

        ``axes`` is any combination ("x", "xz", "xyz"), matching the scale
        side. Captures CV snapshots for the current selection if they
        aren't captured yet, so ``scale_reset`` can put the shape back —
        the snapshot is of CV positions, so one reset undoes moves, scales
        and rotations alike.
        """
        from control_me.maya.operations import (
            MoveDragSession,
            ensure_snapshots_for_selection,
        )

        # Close anything still open first, for the same reason the scale
        # drag does: the session owns a Maya undo chunk that only end()
        # closes, and overwriting the attribute would strand it open.
        self.move_drag_end()

        ensure_snapshots_for_selection(self._cv_snapshots)
        self._move_drag_last = slider_value
        self._move_drag_session = MoveDragSession.start(axes=axes)

    def move_drag_apply(self, slider_value: int) -> None:
        """Move by the distance between the last slider value and this one."""
        if self._move_drag_session is None:
            return
        previous = slider_move_distance(self._move_drag_last, self.move_units_per_span)
        current = slider_move_distance(slider_value, self.move_units_per_span)
        delta = current - previous
        if abs(delta) < 1e-9:
            return
        self._move_drag_session.apply(delta)
        self._move_drag_last = slider_value

    def move_drag_end(self) -> None:
        """Close the active move session (if any) and clear state."""
        if self._move_drag_session is not None:
            self._move_drag_session.end()
        self._move_drag_session = None
        self._move_drag_last = 0

    # ------------------------------------------------------------------
    # Move — manual + reset
    # ------------------------------------------------------------------

    def move_apply_manual(self, distance: float, axes: str = "x") -> int:
        """Offset the selection by an exact distance along ``axes``.

        Returns the number of controls moved (0 for no selection, no axis
        picked, or a zero distance).
        """
        from control_me.maya.operations import (
            ensure_snapshots_for_selection,
            move_selected_cvs,
        )

        if abs(distance) < 1e-9 or not axes:
            return 0
        ensure_snapshots_for_selection(self._cv_snapshots)
        return move_selected_cvs(distance, axes=axes)

    def move_reset(self, axes: str = "x") -> int:
        """Restore the picked axes of the selection's CVs to their snapshot.

        Deliberately the same snapshot the scale reset uses, restricted to
        the picked axes: two independent "undo my edits" stores over the
        same CVs would be two things to keep in sync and two ways to
        disagree.
        """
        from control_me.maya.operations import reset_selected_cvs

        return reset_selected_cvs(self._cv_snapshots, axes=axes)

    # ------------------------------------------------------------------
    # Rotate — drag lifecycle, manual + reset
    # ------------------------------------------------------------------

    def rotate_drag_start(
        self, slider_value: int, axes: str = "y", from_center: bool = False
    ) -> None:
        """Open a rotate-drag session around the object-space ``axes``
        (any combination, e.g. ``"y"`` or ``"zy"``).

        Snapshots first, like Scale and Move, so the shared Reset can put
        the shape back.
        """
        from control_me.maya.operations import (
            RotateDragSession,
            ensure_snapshots_for_selection,
        )

        # Close anything still open first -- see scale_drag_start.
        self.rotate_drag_end()

        ensure_snapshots_for_selection(self._cv_snapshots)
        self._rotate_drag_last = slider_value
        self._rotate_drag_session = RotateDragSession.start(
            axes=axes, from_center=from_center
        )

    def rotate_drag_apply(self, slider_value: int) -> None:
        """Rotate by the angle between the last slider value and this one."""
        if self._rotate_drag_session is None:
            return
        span = self.rotate_degrees_per_span
        delta = (slider_rotate_degrees(slider_value, span)
                 - slider_rotate_degrees(self._rotate_drag_last, span))
        if abs(delta) < 1e-9:
            return
        self._rotate_drag_session.apply(delta)
        self._rotate_drag_last = slider_value

    def rotate_drag_end(self) -> None:
        """Close the active rotate session (if any) and clear state."""
        if self._rotate_drag_session is not None:
            self._rotate_drag_session.end()
        self._rotate_drag_session = None
        self._rotate_drag_last = 0

    def rotate_apply_manual(
        self, degrees: float, axes: str = "y", from_center: bool = False
    ) -> int:
        """Rotate the selection by an exact angle. Returns the number of
        controls rotated (0 for no selection, no axis or a zero angle)."""
        from control_me.maya.operations import (
            ensure_snapshots_for_selection,
            rotate_selected_cvs_around,
        )

        if abs(degrees) < 1e-9 or not axes:
            return 0
        ensure_snapshots_for_selection(self._cv_snapshots)
        return rotate_selected_cvs_around(degrees, axes=axes, from_center=from_center)

    def rotate_reset(self) -> int:
        """Restore the selection's CVs to their snapshot on all three axes.

        A rotation moves every coordinate at once, so unlike the Scale and
        Move resets there is no per-axis subset that would mean anything.
        Same snapshot store as theirs -- see move_reset.
        """
        from control_me.maya.operations import reset_selected_cvs

        return reset_selected_cvs(self._cv_snapshots, axes="xyz")

    def center_cvs_on_pivot(self) -> int:
        """Center every selected control's shape on its own pivot.

        Snapshots first, like every other mutating operation here, so the
        panel's Reset can undo this the same way it undoes a scale or a
        move -- a shape yanked onto its pivot is exactly the edit someone
        wants to take back, and leaving it out of the snapshot store would
        have made this the one op Reset could not reach.
        """
        from control_me.maya.operations import (
            center_selected_cvs_on_pivot,
            ensure_snapshots_for_selection,
        )

        ensure_snapshots_for_selection(self._cv_snapshots)
        return center_selected_cvs_on_pivot()

    def center_pivot_on_shape(self) -> int:
        """Move every selected control's pivot onto its own shape's centre --
        the inverse of center_cvs_on_pivot. Only the pivot moves, so there
        is no CV snapshot to take; Ctrl+Z undoes it."""
        from control_me.maya.operations import center_selected_pivots_on_cvs

        return center_selected_pivots_on_cvs()

    def scale_reset(self, axes: str = "xyz") -> int:
        """Restore selected controls to their captured CV positions.

        ``axes`` ``"xyz"`` restores all axes; pass a subset like ``"xz"`` to
        restore only those object-space components. Returns the number of
        nodes restored (0 if no snapshots).
        """
        from control_me.maya.operations import reset_selected_cvs

        return reset_selected_cvs(self._cv_snapshots, axes=axes)

    @property
    def has_scale_snapshots(self) -> bool:
        """Read-only — useful for tests and view diagnostics."""
        return bool(self._cv_snapshots)

    # ------------------------------------------------------------------
    # Drag-and-drop into the Maya viewport
    # ------------------------------------------------------------------

    def create_controls_from_drop(self, shapes: list[dict]) -> list:
        """Create one control per shape at the world origin. Returns the
        list of created transform names (empty if ``shapes`` is empty)."""
        from control_me.maya.operations import drop_controls_at_origin

        if not shapes:
            return []
        return drop_controls_at_origin(shapes)

    # ------------------------------------------------------------------
    # Library CRUD (shape database)
    # ------------------------------------------------------------------

    def initialize_library(self) -> None:
        """Create the database schema and seed the built-in shapes."""
        self._svc.initialize()
        self._svc.seed_builtins()

    def get_shape(self, key: str) -> dict | None:
        """Return one shape record, or ``None`` when *key* is unknown."""
        return self._svc.get_shape(key)

    def get_shapes(self, keys: list[str]) -> list[dict | None]:
        """Return the shape record for each key, preserving order."""
        return [self._svc.get_shape(key) for key in keys]

    def list_shapes(self) -> list[dict]:
        """Return every shape record in the library."""
        return self._svc.list_shapes()

    def export_database(self, dest_path: str) -> None:
        """Copy the shape database to *dest_path*."""
        self._svc.export_database(dest_path)

    def duplicate_shapes(self, keys: list[str]) -> list[tuple[str, str, str]]:
        """Duplicate each shape in *keys*. Returns ``(source_key, new_key,
        label)`` triples for every shape that was actually duplicated
        (skips failures). ``source_key`` is what the caller needs to place
        the new item next to its original in the UI, rather than always at
        the end — the database already inserts it right after the source
        in sort order (see ``duplicate_shape`` in database/manager.py)."""
        created: list[tuple[str, str, str]] = []
        with self._svc.undo_group("Duplicate"):
            for key in keys:
                new_name = self._svc.duplicate_shape(key)
                if new_name:
                    shape = self._svc.get_shape(new_name)
                    if shape:
                        created.append((key, new_name, shape["label"]))
        return created

    def combine_shapes(self, keys: list[str]) -> tuple[str, str] | None:
        """Merge 2+ selected library shapes' curves into one new shape.

        Returns ``(new_key, label)``, or None when fewer than two of
        ``keys`` resolve to real shapes (mirrors the guard the UI's
        Combine action itself enforces via selection count, kept here too
        since the presenter must not assume its caller checked)."""
        return self._svc.combine_shapes(keys)

    def reorder_shapes(self, ordered_keys: list[str]) -> None:
        """Persist a new full display order for the library.

        ``ordered_keys`` must be the complete library in its new order —
        see ``ShapeService.reorder_shapes`` / ``database.manager.
        reorder_shapes`` for why a partial list would give inconsistent
        results.
        """
        self._svc.reorder_shapes(ordered_keys)

    def rename_shape(self, old_key: str, new_label: str) -> str:
        """Rename a shape in the database. Returns the new key."""
        return self._svc.rename_shape(old_key, new_label)

    def delete_shapes(self, keys: list[str]) -> None:
        """Delete every shape in *keys* from the database (one Undo step)."""
        with self._svc.undo_group("Delete"):
            for key in keys:
                self._svc.delete_shape(key)

    def set_shapes_color(self, keys: list[str], rgb: tuple) -> None:
        """Apply an override colour to every shape in *keys*."""
        with self._svc.undo_group("Color"):
            for key in keys:
                self._svc.update_color(key, rgb)

    def reset_shapes_color(self, keys: list[str]) -> None:
        """Clear the colour override on every shape in *keys*."""
        with self._svc.undo_group("Reset Color"):
            for key in keys:
                self._svc.update_color(key, None)

    def get_shape_curves(self, key: str) -> list[dict]:
        """Return every curve of shape *key* -- see ``ShapeService.
        get_shape_curves``. Used by the Sub-shapes context menu."""
        return self._svc.get_shape_curves(key)

    def rename_curve(self, key: str, index: int, new_name: str) -> None:
        """Set curve *index* of a combined shape's own display name."""
        self._svc.rename_curve(key, index, new_name)

    def set_curve_color(self, key: str, index: int, rgb: tuple) -> None:
        """Set curve *index*'s own colour override, independent of the
        shape's overall colour."""
        self._svc.set_curve_color(key, index, rgb)

    def reset_curve_color(self, key: str, index: int) -> None:
        """Clear curve *index*'s own colour override."""
        self._svc.reset_curve_color(key, index)

    def remove_curve(self, key: str, index: int) -> None:
        """Remove curve *index* from a combined shape (no-op on the last
        remaining curve -- see ``ShapeService.remove_curve``)."""
        self._svc.remove_curve(key, index)

    def update_preview_rotation(self, key: str, pitch: float, yaw: float) -> None:
        """Persist the rotatable preview's last orbit angle for shape
        *key* -- see ``ShapeService.update_preview_rotation``."""
        self._svc.update_preview_rotation(key, pitch, yaw)

    def set_thumbnail_rotation(self, key: str, pitch: float, yaw: float) -> None:
        """Draw shape *key*'s grid thumbnail from the preview's view angle."""
        self._svc.set_thumbnail_rotation(key, pitch, yaw)

    def reset_thumbnail(self, key: str) -> None:
        """Back to the default thumbnail for shape *key*."""
        self._svc.reset_thumbnail(key)

    def join_curves(
        self, key: str, indices: list[int], tolerance: float | None = None
    ):
        """Weld shape *key*'s own curves at *indices* end-to-end into one.
        Returns a ``JoinCurvesResult`` on failure, else None."""
        return self._svc.join_curves(key, indices, tolerance=tolerance)

    def join_shapes(self, keys: list[str], tolerance: float | None = None):
        """Weld 2+ selected library shapes' geometry into one new shape.
        See ``ShapeService.join_shapes`` for the ok/error/None contract."""
        return self._svc.join_shapes(keys, tolerance=tolerance)

    # ------------------------------------------------------------------
    # Library undo / redo
    # ------------------------------------------------------------------

    def library_step(self, label: str):
        """Context manager: everything inside is ONE library Undo step --
        for a view action that makes several library calls in a row
        (renaming or removing several sub-shapes at once)."""
        return self._svc.undo_group(label)

    def library_undo_label(self) -> str | None:
        return self._svc.undo_label()

    def library_redo_label(self) -> str | None:
        return self._svc.redo_label()

    def undo_library(self) -> str | None:
        """Take back the last library change; the view reloads through
        ``library_replaced``. Returns the step's label, or None.

        When the library changed outside the panel the service refuses
        (``LibraryChangedElsewhere``, re-raised for the view to explain);
        the view still reloads, since what it shows is out of date."""
        return self._step_library(self._svc.undo)

    def redo_library(self) -> str | None:
        """Re-apply the last undone library change. See ``undo_library``."""
        return self._step_library(self._svc.redo)

    def _step_library(self, step) -> str | None:
        try:
            label = step()
        except LibraryChangedElsewhere:
            self.library_replaced.emit()
            raise
        if label is not None:
            self.library_replaced.emit()
        return label

    def scene_selection_has_curves(self) -> bool:
        """True if the current Maya selection resolves to at least one
        transform with a nurbsCurve shape -- what Rotate/Scale/Move/
        Center-on-pivot actually need to have anything to act on. The
        view greys those controls out on this, instead of them quietly
        doing nothing (every CV op already skips a curveless transform
        one at a time, logged at ``warning`` only).

        True (fail open, nothing disabled) outside a real Maya session
        -- there is no scene selection to check there at all, and the
        view constructs/tests widgets in that environment routinely.
        Module-level ``is_maya`` (not a local import), so tests can
        monkeypatch it here the same way maya_integration.py's own
        module-level import is patched (see test_main_view.py's
        controlme_factory fixture) -- is_maya() itself stays True for
        the rest of a test SESSION once any earlier-collected test file
        mocks maya into sys.modules, so relying on that alone here
        would make this method's behavior depend on file collection
        order.
        """
        if not is_maya():
            return True

        import maya.cmds as cmds

        from control_me.maya.operations._selection import selection_has_curve_shapes

        return selection_has_curve_shapes(cmds)

    def check_selection_for_create(self) -> str | None:
        """Return an error message if the current Maya selection can't be
        converted to a control shape, else ``None``."""
        from control_me.maya.control_creation import resolve_control_selection

        selection = resolve_control_selection()
        if selection.kind == "invalid":
            return selection.error or ""
        return None

    def estimate_create_size(self) -> int:
        """How many curves/edges the current Maya selection would
        capture if used with ``create_control_from_selection`` -- lets
        the view warn before committing to a huge capture. Reported
        live: selecting far more mesh geometry than intended (a dense
        mesh instead of an edge loop) saved a shape with 5430 curves to
        the library, almost certainly by accident -- nothing warned
        beforehand, and the mistake was only discovered later when
        Sub-shapes-related actions on that shape turned out slow (see
        MAX_INLINE_SUBSHAPES in config.py). Call this BEFORE prompting
        for a name, not after -- cheap (no curve creation happens yet),
        so it costs nothing when the selection is a normal size.
        """
        from control_me.maya.control_creation import resolve_control_selection

        selection = resolve_control_selection()
        if selection.kind == "curves":
            return len(selection.curve_transforms)
        if selection.kind == "edges":
            return len(selection.edges)
        if selection.kind == "isoparms":
            return len(selection.isoparms)
        return 0

    def create_control_from_selection(self, label: str) -> CreateControlResult:
        """Convert the current Maya selection + *label* into a new library
        shape and save it. Call ``check_selection_for_create`` first if the
        caller wants to validate before prompting for a name.
        """
        from control_me.maya.control_creation import (
            create_shapes_from_selection,
            resolve_control_selection,
            unique_shape_identity,
        )

        selection = resolve_control_selection()
        if selection.kind == "invalid":
            return CreateControlResult(ok=False, error=selection.error or "")

        existing = {s["name"] for s in self._svc.list_shapes()}
        key, clean_label = unique_shape_identity(label, existing)

        result = create_shapes_from_selection(selection)
        if not result.ok:
            return CreateControlResult(
                ok=False, error=result.error or "Could not create control from selection."
            )

        # A single captured curve's own color becomes the shape's overall
        # color (the only way save_shape's single-curve/flat path can
        # store one at all -- shapes_data[0]["color"] itself is otherwise
        # ignored there, unlike the multi-curve v2 payload, which keeps
        # each curve's color independently and is left alone here).
        # 2+ curves: no single color to promote if they differ, and
        # reusing one would silently repaint the others the next time
        # anything applies "the shape's color" as one value -- same
        # reasoning combine_shapes already uses for the exact same
        # decision.
        color = (
            result.shapes_data[0].get("color")
            if len(result.shapes_data) == 1 else None
        )
        self._svc.save_shape(
            name=key, label=clean_label, shapes_data=result.shapes_data, color=color
        )
        return CreateControlResult(ok=True, key=key, label=clean_label)

    # ------------------------------------------------------------------
    # Selection mirror — re-entrance guard
    # ------------------------------------------------------------------

    def selection_sync(self) -> _SelectionSyncCtx:
        """Return a context manager that yields True the first time it is
        entered and False on any re-entrant call. Use to guard the
        outliner↔image-grid mirror handlers."""
        return _SelectionSyncCtx(self)

    # ------------------------------------------------------------------
    # Library lifecycle (DB import) — broadcast to view
    # ------------------------------------------------------------------

    def import_database(self, src_path: str) -> None:
        """Replace the SQLite library file and emit ``library_replaced`` so
        the view can re-render outliner + grid in one place."""
        self._svc.import_database(src_path)
        self.library_replaced.emit()

    def merge_database(self, src_path: str):
        """Add the shapes of another library file that this one lacks and
        return the ``MergeDatabaseResult``; ``library_replaced`` is emitted
        only when something was added, so a no-op merge skips the reload."""
        result = self._svc.merge_database(src_path)
        if result.added:
            self.library_replaced.emit()
        return result

    # ------------------------------------------------------------------
    # Scene snapshot (save / load all scene controls to a JSON file)
    # ------------------------------------------------------------------

    def save_scene_snapshot(self, dest_path: str):
        """Serialize every curve control in the current Maya scene to JSON.

        Returns the ``SaveResult`` from ``scene_snapshot.save_scene_snapshot``
        so the view can show a result message. Imports lazily — the module
        touches ``maya.cmds`` at import time and must not load in tests
        that don't need it.
        """
        from control_me.maya.scene_snapshot import save_scene_snapshot
        return save_scene_snapshot(dest_path)

    def save_selection_snapshot(self, dest_path: str):
        """Serialize only the currently selected controls to JSON.

        Returns the same ``SaveResult`` shape as ``save_scene_snapshot``.
        """
        from control_me.maya.scene_snapshot import save_selection_snapshot
        return save_selection_snapshot(dest_path)

    def load_scene_snapshot(self, src_path: str):
        """Restore controls from a snapshot file. Returns ``LoadResult``.

        Loading rewrites the controls' shapes, so the Reset buttons'
        originals go too -- like Mirror and Replace Control."""
        from control_me.maya.scene_snapshot import load_scene_snapshot
        try:
            return load_scene_snapshot(src_path)
        finally:
            self.invalidate_cv_snapshots()
