"""
ShapeService — decouples views from the database layer.

Views receive a ShapeService instance at construction and call methods
here instead of importing the database manager directly.
"""
from __future__ import annotations

import functools
import hashlib
import json
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from control_me.database import manager as db

if TYPE_CHECKING:
    from control_me.model.shape_data import JoinCurvesResult

# How many library steps Undo can walk back.
UNDO_LIMIT = 30


class LibraryChangedElsewhere(RuntimeError):
    """Undo/Redo refused: the library no longer matches the step it would
    take back, because something outside this panel changed it (a script
    through ``control_me.api``, another Maya). Restoring the step would
    silently erase that change, so the history is dropped instead."""


def _fingerprint(snap: dict) -> str:
    """A short digest of a ``snapshot_library`` copy, so each history step
    can remember what the library looked like without a second full copy."""
    return hashlib.sha256(repr(snap).encode("utf-8")).hexdigest()


@dataclass
class ImportShapesResult:
    """What ``import_shapes`` did with each record in the file.

    ``imported`` lists the saved names in file order; ``replaced`` is the
    subset that overwrote a shape already in the library (its groups, colour
    and position in the grid are not kept). ``skipped`` pairs each rejected
    record -- by name, or ``"#<index>"`` when it has none -- with the reason.
    """

    imported: list[str] = field(default_factory=list)
    replaced: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class MergeDatabaseResult:
    """What ``merge_database`` did: ``added`` names it brought in, and
    ``skipped`` names it left alone because the library already had them."""

    added: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def _check_curves(curves: list[dict]) -> None:
    """Raise ``ValueError`` unless every curve has at least one usable CV.

    ``decode_cv_data`` accepts any JSON, so an empty list or a dict decodes
    fine and would be saved as an empty or garbage curve.
    """
    for curve in curves:
        cvs = curve.get("cv_positions")
        if not isinstance(cvs, list) or not cvs:
            raise ValueError("cv_data has no CVs")
        for cv in cvs:
            if (not isinstance(cv, (list, tuple)) or len(cv) != 3
                    or not all(isinstance(v, (int, float)) for v in cv)):
                raise ValueError(f"cv_data has a CV that is not three numbers: {cv!r}")


def _undoable(label: str):
    """Make a library mutation one Undo step, labelled ``label``."""
    def decorate(method):
        @functools.wraps(method)
        def wrapper(self, *args, **kwargs):
            with self.undo_group(label):
                return method(self, *args, **kwargs)
        return wrapper
    return decorate


class ShapeService:
    """Thin wrapper around db.* calls for shape operations.

    With ``history=True`` every library mutation is undoable: before it
    runs, the whole library is snapshotted (``db.snapshot_library``) and
    pushed on an undo stack, so Join, Combine, Rename, Delete, colours and
    the rest can be taken back. Reported live: none of them could -- they
    write straight to the SQLite library, where Maya's own Ctrl+Z never
    reaches. Off by default, so scripted use (``control_me.api``) and
    tests pay nothing for it; the panel turns it on.
    """

    def __init__(self, history: bool = False) -> None:
        self._history = history
        # Each entry: (label, snapshot to restore, fingerprint of the library
        # that snapshot replaces -- what the library must still be).
        self._undo: list[tuple[str, dict, str]] = []
        self._redo: list[tuple[str, dict, str]] = []
        self._group_depth = 0

    # ------------------------------------------------------------------
    # Undo / redo
    # ------------------------------------------------------------------

    @contextmanager
    def undo_group(self, label: str):
        """Make everything inside one Undo step (nested groups fold into the
        outermost). A step that changed nothing -- a failed Join, a rename to
        the same name -- is not recorded."""
        outermost = self._group_depth == 0 and self._history
        before = db.snapshot_library() if outermost else None
        self._group_depth += 1
        try:
            yield
        finally:
            self._group_depth -= 1
            if before is not None:
                after = db.snapshot_library()
                if after != before:
                    self._undo.append((label, before, _fingerprint(after)))
                    del self._undo[:-UNDO_LIMIT]
                    self._redo.clear()

    def undo_label(self) -> str | None:
        """Label of the step Undo would take back, or None."""
        return self._undo[-1][0] if self._undo else None

    def redo_label(self) -> str | None:
        """Label of the step Redo would re-apply, or None."""
        return self._redo[-1][0] if self._redo else None

    def undo(self) -> str | None:
        """Put the library back as it was before the last step; return its
        label, or None when there is nothing to undo.

        Raises ``LibraryChangedElsewhere`` (and forgets the whole history)
        when the library changed outside this service since that step."""
        return self._step(self._undo, self._redo)

    def redo(self) -> str | None:
        """Re-apply the last undone step; return its label, or None.
        Raises ``LibraryChangedElsewhere`` like ``undo``."""
        return self._step(self._redo, self._undo)

    def _step(self, source: list, target: list) -> str | None:
        if not source:
            return None
        label, snap, expected = source[-1]
        current = db.snapshot_library()
        if _fingerprint(current) != expected:
            self._undo.clear()
            self._redo.clear()
            raise LibraryChangedElsewhere(label)
        db.restore_library(snap)
        # Move the entry only once the restore has succeeded, so a failure
        # leaves the stacks describing what the library really holds.
        source.pop()
        target.append((label, current, _fingerprint(snap)))
        return label

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def initialize(self) -> None:
        """Create tables and run schema migrations."""
        db.initialize()

    def seed_builtins(self) -> None:
        """Insert built-in shapes if not already present."""
        db.seed_builtins()

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def list_shapes(self, search: str = "") -> list[dict]:
        """Return all shapes, optionally filtered by label substring."""
        shapes = db.get_all_shapes()
        if search:
            q = search.lower()
            shapes = [s for s in shapes if q in s["label"].lower()]
        return shapes

    def get_shape(self, name: str) -> dict | None:
        return db.get_shape(name)

    def get_shape_labels(self) -> dict:
        """Return an ordered {name: label} mapping of all shapes."""
        return db.get_shape_labels()

    # ------------------------------------------------------------------
    # Mutations
    # ------------------------------------------------------------------

    @_undoable("Save Shape")
    def save_shape(self, name: str, label: str, shapes_data: list[dict],
                   color=None) -> None:
        """Save a custom shape and optionally set its color."""
        db.save_custom_shape(name=name, label=label, shapes_data=shapes_data)
        if color is not None:
            db.update_shape_color(name, color)

    @_undoable("Color")
    def update_color(self, name: str, rgb: tuple | None) -> None:
        """Save or clear the display color for a shape."""
        db.update_shape_color(name, rgb)

    @_undoable("Duplicate")
    def duplicate_shape(self, name: str) -> str | None:
        """Duplicate a shape and return the new name, or None on failure."""
        return db.duplicate_shape(name)

    @_undoable("Combine")
    def combine_shapes(self, names: list[str]) -> tuple[str, str] | None:
        """Merge 2+ library shapes' curves into one new multi-curve shape.

        Each source can itself already be single- or multi-curve; every
        curve from every source ends up as one curve of the result, so
        combining a 2-curve shape with a 1-curve shape yields 3 curves.
        Returns ``(new_name, new_label)``, or None if fewer than two of
        ``names`` actually exist.

        Each source is re-centred on its OWN centroid before joining the
        result (see ``recenter_curves``) -- a library shape's CVs are
        stored exactly as captured, with no guarantee they sit anywhere
        near local origin, and every other path that places a shape into
        a scene compensates for that at that point. Combine used to be the
        one that didn't, so joining a normal shape with an off-origin one
        put a curve near (0, 0, 0) beside another dozens of units away,
        reading as broken geometry rather than a merged control.

        Each source is then also scaled to match the FIRST source's
        bounding-box size (see ``bounding_size`` / ``scale_curves``). A
        library shape's CVs carry whatever absolute scale the scene control
        had at capture time, with no normalization applied anywhere -- two
        shapes that each look fine on their own can differ wildly in size,
        so joining them raw made one control read as visibly bigger/smaller
        than the other instead of a single, evenly-sized merged control.

        Each source's own color carries over onto every curve it
        contributes (a curve that already has its OWN per-curve color --
        itself the product of an earlier combine -- keeps that one
        instead), so a red shape combined with a yellow one keeps both
        colors distinguishable in the result rather than the combined
        shape coming out uncolored. The combined shape's own overall
        color is left unset either way: with two differently-colored
        sources there is no single color to pick, and reusing the first
        source's would silently repaint the second source's curves the
        next time anything applies "the shape's color" as one value
        (Control.set_color, the swatch, Replace's Replace-color option).
        """
        from control_me.model.shape_data import (
            bounding_size,
            decode_color,
            decode_cv_data,
            recenter_curves,
            scale_curves,
            shape_curves,
        )

        curves: list[dict] = []
        labels: list[str] = []
        reference_size: float | None = None
        for name in names:
            shape = db.get_shape(name)
            if not shape:
                continue
            source_curves = shape_curves(decode_cv_data(shape["cv_data"]), shape.get("degree", 1))
            source_color = decode_color(shape.get("color"))
            if source_color:
                source_curves = [
                    {**c, "color": c.get("color") or source_color}
                    for c in source_curves
                ]
            source_curves = recenter_curves(source_curves)

            size = bounding_size(source_curves)
            if reference_size is None:
                reference_size = size
            elif size > 0 and reference_size > 0:
                source_curves = scale_curves(source_curves, reference_size / size)

            curves.extend(source_curves)
            labels.append(shape["label"])

        if len(labels) < 2:
            return None

        if len(labels) == 1:
            new_label = f"{labels[0]} joined"
        else:
            new_label = " + ".join(labels)
        base = new_label.replace(" + ", "_").replace(" ", "_")[:60]
        new_name = db.unique_shape_name(base)
        db.save_custom_shape(name=new_name, label=new_label, shapes_data=curves)
        return new_name, new_label

    @_undoable("Reorder")
    def reorder_shapes(self, ordered_names: list[str]) -> None:
        """Persist a new full display order for the library."""
        db.reorder_shapes(ordered_names)

    @_undoable("Rename")
    def rename_shape(self, old: str, new_label: str) -> str:
        """Rename a shape's label and return the resulting new key."""
        return db.rename_shape(old, new_label)

    @_undoable("Delete")
    def delete_shape(self, name: str) -> None:
        db.delete_shape(name)

    # ------------------------------------------------------------------
    # Per-curve (Sub-shapes) operations -- for a combined shape's
    # individual curves. See mirror.py-style "no counterpart, no-op"
    # guards in database.manager for why these never raise on a
    # single-curve shape or an out-of-range index.
    # ------------------------------------------------------------------

    def get_shape_curves(self, name: str) -> list[dict]:
        """Return every curve of shape ``name`` as normalized dicts (see
        ``shape_data.shape_curves``) -- one entry regardless of whether
        the shape is single- or multi-curve."""
        from control_me.model.shape_data import decode_cv_data, shape_curves

        shape = db.get_shape(name)
        if not shape:
            return []
        return shape_curves(decode_cv_data(shape["cv_data"]), shape.get("degree", 1))

    @_undoable("Rename Sub-shape")
    def rename_curve(self, name: str, index: int, new_name: str) -> None:
        db.update_curve_name(name, index, new_name)

    @_undoable("Sub-shape Color")
    def set_curve_color(self, name: str, index: int, rgb: tuple) -> None:
        db.update_curve_color(name, index, rgb)

    @_undoable("Reset Sub-shape Color")
    def reset_curve_color(self, name: str, index: int) -> None:
        db.update_curve_color(name, index, None)

    @_undoable("Remove Sub-shape")
    def remove_curve(self, name: str, index: int) -> None:
        db.remove_curve(name, index)

    def update_preview_rotation(self, name: str, pitch: float, yaw: float) -> None:
        db.update_preview_rotation(name, pitch, yaw)

    @_undoable("Set Thumbnail")
    def set_thumbnail_rotation(self, name: str, pitch: float, yaw: float) -> None:
        """Draw ``name``'s grid thumbnail from this view angle."""
        db.update_thumbnail_rotation(name, pitch, yaw)

    @_undoable("Reset Thumbnail")
    def reset_thumbnail(self, name: str) -> None:
        """Back to the default perspective thumbnail."""
        db.update_thumbnail_rotation(name, None, None)

    @_undoable("Join")
    def join_curves(
        self, name: str, indices: list[int], tolerance: float | None = None
    ) -> "JoinCurvesResult | None":
        """Weld 2+ of shape ``name``'s own curves (by index) into one --
        see ``db.join_curves`` / ``shape_data.join_curves``. Returns a
        ``JoinCurvesResult`` on failure (carrying a retry-suggested
        tolerance when the reason was specifically "too far apart"), or
        None on success."""
        return db.join_curves(name, indices, tolerance=tolerance)

    @_undoable("Join")
    def join_shapes(
        self, names: list[str], tolerance: float | None = None
    ) -> "tuple[str, str] | JoinCurvesResult | None":
        """Weld 2+ separate library shapes' geometry into one new shape.

        Unlike ``combine_shapes`` (which bundles every source's curves
        side by side as separate curves of one control), this actually
        merges CVs end-to-end into a single continuous curve -- meant for
        "these are pieces of what should have been one stroke", not
        "these are different parts of one icon". Every curve of every
        selected shape takes part, so a single multi-curve shape (e.g. a
        control captured as one curve per mesh edge) can be joined on its
        own. The sources are never modified -- the result is always a new
        shape, so a join the user doesn't like costs one Delete, not a
        broken original.

        Returns ``(new_name, new_label)`` on success, a ``JoinCurvesResult``
        (``ok=False``) on failure, or None when the existing ``names``
        hold fewer than two curves in total -- mirrors ``combine_shapes``'
        None for that case since it isn't a geometry problem, just a
        stale or too-small selection.
        """
        from control_me.model.shape_data import (
            decode_color,
            decode_cv_data,
            join_curves,
            shape_curves,
        )

        curves: list[dict] = []
        labels: list[str] = []
        for name in names:
            shape = db.get_shape(name)
            if not shape:
                continue
            source_curves = shape_curves(
                decode_cv_data(shape["cv_data"]), shape.get("degree", 1)
            )
            source_color = decode_color(shape.get("color"))
            for curve in source_curves:
                if not curve.get("color") and source_color:
                    curve = {**curve, "color": source_color}
                curves.append(curve)
            labels.append(shape["label"])

        if len(curves) < 2:
            return None

        result = join_curves(curves, tolerance=tolerance)
        if not result.ok:
            return result

        if len(labels) == 1:
            new_label = f"{labels[0]} joined"
        else:
            new_label = " + ".join(labels)
        base = new_label.replace(" + ", "_").replace(" ", "_")[:60]
        new_name = db.unique_shape_name(base)
        db.save_custom_shape(name=new_name, label=new_label, shapes_data=[result.curve])
        return new_name, new_label

    # ------------------------------------------------------------------
    # Import / Export
    # ------------------------------------------------------------------

    def export_shapes(self, path: str, names: list[str]) -> list[str]:
        """Export named shapes to a JSON file; return the names written.

        A name with no shape in the library is left out of the file.
        """
        found = [db.get_shape(n) for n in names]
        shapes = [s for s in found if s is not None]
        with open(path, "w") as f:
            json.dump(shapes, f, indent=2)
        return [s["name"] for s in shapes]

    @_undoable("Import Shapes")
    def import_shapes(self, path: str) -> ImportShapesResult:
        """Import shapes from a JSON file written by ``export_shapes``.

        Each record is checked in full before anything is saved, so a record
        is either imported whole or skipped with its reason -- never saved
        and then reported as failed. Bad *data* skips the record; a database
        error propagates, because it is not a problem with the file. A file
        that is not JSON, or not a list of records, raises.

        Reuses ``shape_data.decode_cv_data``/``shape_curves`` -- the same
        normalizer every other reader of ``cv_data`` uses -- instead of a
        parser of its own that only understood the flat single-curve
        format. That ad-hoc parser silently imported a multi-curve shape
        (Combine/Join's own v2 payload, or a v1-wrapped closed/periodic
        curve) as one EMPTY curve: it matched neither of its two cases
        (bare list, or "give up"), so ``isinstance(cv, list)`` was False
        and every real CV was dropped without error.
        """
        from control_me.model.shape_data import decode_color, decode_cv_data, shape_curves

        with open(path) as f:
            raw = json.load(f)
        if not isinstance(raw, list):
            raise ValueError(f"{path} is not a list of shapes")

        existing = {s["name"] for s in db.get_all_shapes()}
        result = ImportShapesResult()
        for index, s in enumerate(raw):
            key = s.get("name") if isinstance(s, dict) else None
            key = key if isinstance(key, str) and key else f"#{index}"
            try:
                if not isinstance(s, dict):
                    raise ValueError("record is not an object")
                for required in ("name", "label"):
                    if not isinstance(s.get(required), str) or not s[required]:
                        raise ValueError(f"missing {required}")
                try:
                    cv_data = decode_cv_data(s.get("cv_data"))
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"cv_data is not valid JSON ({exc})") from exc
                shapes_data = shape_curves(cv_data, s.get("degree", 1))
                # A single curve's real captured knot vector lives in its
                # own top-level DB column, not inside cv_data -- shape_
                # curves() always reports "knots": None for that case (by
                # design, for its OTHER callers, where an auto-generated
                # knot vector is fine). Restore it here so a curve with a
                # genuinely non-default knot vector round-trips exactly,
                # not just "close enough to look right".
                if len(shapes_data) == 1 and s.get("knots"):
                    shapes_data[0]["knots"] = json.loads(s["knots"])
                _check_curves(shapes_data)
                color = decode_color(s.get("color"))
                if color is not None and len(color) != 3:
                    raise ValueError(f"color is not three numbers: {s.get('color')!r}")
            except (KeyError, TypeError, ValueError) as exc:
                result.skipped.append((key, str(exc)))
                continue

            db.save_custom_shape(name=s["name"], label=s["label"],
                                 shapes_data=shapes_data)
            if color:
                db.update_shape_color(s["name"], color)
            result.imported.append(s["name"])
            if s["name"] in existing:
                result.replaced.append(s["name"])
            existing.add(s["name"])
        return result

    # ------------------------------------------------------------------
    # Whole-database file operations
    # ------------------------------------------------------------------

    def export_database(self, dest_path: str) -> None:
        """Copy the active SQLite database file to *dest_path*."""
        db.export_library_file(dest_path)

    @_undoable("Import Database")
    def import_database(self, src_path: str) -> None:
        """Replace the active SQLite database with *src_path*.

        The file is copied next to the active database, checked and migrated
        there, and only then swapped in, so a corrupt or foreign file raises
        with the current library untouched. Callers are expected to refresh
        their views after this call.
        """
        db.replace_library_file(src_path)

    @_undoable("Merge Database")
    def merge_database(self, src_path: str) -> MergeDatabaseResult:
        """Add the shapes of the library at *src_path* that this one lacks.

        Matched by name: a shape already in the library is skipped and left
        exactly as it is. The file is checked and migrated on a copy first,
        so a corrupt or foreign file raises with nothing changed. One Undo
        step; callers are expected to refresh their views afterwards.
        """
        added, skipped = db.merge_library_file(src_path)
        return MergeDatabaseResult(added=added, skipped=skipped)
