"""ControlMe's scripting API: ask what shapes exist, and build with them.

Unlike the panel, nothing here needs a window open. The shape library lives
in SQLite and every operation acts on Maya's current selection, so this runs
in a plain ``mayapy`` batch just as well as in an interactive session::

    import control_me.api as cm

    cm.shapes()                      # ['circle', 'cube', 'arrow', ...]
    cm.create('circle')              # -> 'Circle_CTRL'
    cmds.select('arm_L_ctl')
    cm.replace('cube')               # -> 1
    cm.mirror('x')                   # -> (mirrored, flipped, skipped)
    cm.color((1.0, 0.0, 0.0))        # -> 1

    cm.save_snapshot('controls.json')   # every control's shape + colour
    cm.load_snapshot('controls.json')   # put them all back

    cm.export_shapes('shapes.json', ['arrow'])   # share library shapes
    cm.import_shapes('shapes.json')              # -> ImportShapesResult

This module is the tool's stable, public surface. ``ControlPresenter`` has
far more methods, but they are internal: they carry UI state (in-flight drag
sessions, CV snapshots, selection-sync guards), their names follow the
interface rather than the task, and they change when the interface does.
Nothing here does.

Scope, deliberately: **the library, and building with it.** Editing the
library itself (rename, delete, reorder, duplicate, combine) and nudging
individual CVs are what the panel is for -- they are gestures, not pipeline
steps, and leaving them out keeps this small enough to hand to someone, or
to an LLM, who has never seen the code.

Shape *names* are the keys you pass here; ``shape(name)['label']`` is the
display name the panel shows for it.

**An unknown shape name is a no-op, not an error.** ``shape`` and ``create``
return ``None``, ``replace`` returns ``0``; nothing raises and nothing is
built. That matches ``ShapeService``, which this sits on top of, so a caller
already handling ``None`` from one handles both. The cost lands on
unattended code: a batch run that builds nothing because of one typo looks
exactly like a batch run that worked, so check the return value there.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Iterable

from control_me.model.shape_service import ShapeService

if TYPE_CHECKING:
    from control_me.maya.scene_snapshot import LoadResult, SaveResult
    from control_me.model.shape_service import ImportShapesResult

__all__ = [
    "shapes",
    "shape",
    "export_shapes",
    "import_shapes",
    "create",
    "replace",
    "mirror",
    "color",
    "reset_color",
    "save_snapshot",
    "load_snapshot",
    "save_controls_snapshot",
    "load_controls_snapshot",
]


def _service() -> ShapeService:
    """A ready-to-use ShapeService.

    Constructed per call rather than held in a module global: ``ShapeService``
    is a thin stateless wrapper over the database module, and a global would
    survive a hot reload holding a connection to a database path that
    ``paths.get_db_path()`` may since have re-resolved.

    Seeds the built-in shapes as the panel does on opening, so a script run
    before the panel was ever opened (a fresh install, mayapy) finds
    ``circle`` and the rest instead of an empty library. Seeding is
    idempotent and never brings back a built-in the user deleted.
    """
    service = ShapeService()
    service.initialize()
    service.seed_builtins()
    return service


def _resolve_shape(name: str) -> dict | None:
    """Return the library shape record for *name*, or ``None`` if there is none.

    Every acting function resolves a name through here first, so this is the
    failure behaviour of the whole API: an unknown name is not an error, it is
    a no-op. That matches ``ShapeService.get_shape``, which this API sits on
    top of, so a caller that already handles ``None`` from one handles both.

    The cost is on the caller, and it is real: a batch script that builds
    nothing because of one typo looks exactly like a batch script that worked.
    Check the return value in unattended code -- ``create`` returns ``None``
    and ``replace`` returns ``0`` when the shape does not exist.
    """
    return _service().get_shape(name)


# ---------------------------------------------------------------------------
# Asking
# ---------------------------------------------------------------------------


def shapes() -> list[str]:
    """Every shape name in the library, in the panel's own order.

    These are the keys accepted by :func:`create` and :func:`replace`. Needs
    no Maya.
    """
    return list(_service().get_shape_labels().keys())


def shape(name: str) -> dict | None:
    """The full library record for *name* -- CV data, label, colour.

    ``None`` when the library has no such shape. Needs no Maya.
    """
    return _resolve_shape(name)


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------


def create(name: str) -> str | None:
    """Create one control from the library shape *name*, at the world origin.

    The control is normalised to one unit and centred, and the library colour
    is applied when the shape carries one.

    Returns:
        The new transform's name, or ``None`` when the library has no shape
        called *name* -- in which case nothing is created.
    """
    from control_me.maya.operations import drop_controls_at_origin

    record = _resolve_shape(name)
    if record is None:
        return None
    created = drop_controls_at_origin([record])
    return created[0] if created else None


def replace(name: str, rename: bool = False, recolor: bool = True) -> int:
    """Swap the curve shape of every selected transform for *name*.

    Size, offset and orientation of each target are preserved -- this is a
    shape swap, not a rebuild. The whole batch is one undo chunk.

    Args:
        name:    Library shape to apply.
        rename:  Also rename each transform to the shape's label.
        recolor: Apply the library colour; when False the scene colour stays.

    Returns:
        How many transforms were replaced. ``0`` covers both "nothing was
        selected" and "no such shape" -- the price of the no-op contract; use
        :func:`shape` first if a script needs to tell them apart.
    """
    from control_me.maya.operations import replace_controls_in_selection

    record = _resolve_shape(name)
    if record is None:
        return 0
    return replace_controls_in_selection(record, replace_name=rename, replace_color=recolor)


def mirror(axis: str = "x") -> tuple[int, int, int]:
    """Mirror every selected control across the world *axis*.

    When a name counterpart exists (L<->R) the shape is mirrored onto it;
    otherwise the control's own CVs are flipped in place. One undo chunk.

    A deformed counterpart (skin, cluster...) whose curves differ in
    structure is skipped, not rebuilt: rebuilding it would disconnect the
    deformer. With the same structure its CVs are moved and it stays
    deformed.

    Returns:
        ``(mirrored, flipped, skipped)``.
    """
    from control_me.maya.operations import mirror_selected_controls

    return mirror_selected_controls(axis)


def color(rgb: tuple[float, float, float]) -> int:
    """Override the display colour of every selected control.

    Args:
        rgb: Three 0-1 floats.

    Returns:
        How many transforms were recoloured. ``0`` means nothing was selected.
    """
    from control_me.maya.operations import set_selected_controls_color

    return set_selected_controls_color(rgb)


def reset_color() -> int:
    """Drop the colour override on every selected control, back to the
    layer/draw default.

    Returns:
        How many transforms were reset. ``0`` means nothing was selected.
    """
    from control_me.maya.operations import reset_selected_controls_color

    return reset_selected_controls_color()


# ---------------------------------------------------------------------------
# Sharing the library -- no Maya needed
# ---------------------------------------------------------------------------


def export_shapes(path: str, names: Iterable[str] | None = None) -> list[str]:
    """Write library shapes to *path* as JSON; return the names written.

    *names* defaults to the whole library. A name with no shape is left out
    of the file rather than raising -- compare the return value with what
    you asked for when that matters.
    """
    service = _service()
    wanted = list(names) if names is not None else shapes()
    return service.export_shapes(path, wanted)


def import_shapes(path: str) -> ImportShapesResult:
    """Add the shapes in a JSON file written by :func:`export_shapes`.

    Returns an ``ImportShapesResult``: ``imported`` (names saved),
    ``replaced`` (the ones that overwrote a shape of the same name) and
    ``skipped`` (``(name, reason)`` for each record that was rejected).
    A bad record is skipped, not raised, so check ``skipped`` in unattended
    code. A file that is not JSON or not a list of shapes raises
    ``ValueError``; a database failure raises too.
    """
    return _service().import_shapes(path)


# ---------------------------------------------------------------------------
# Whole-scene snapshots
# ---------------------------------------------------------------------------


def save_snapshot(path: str):
    """Write every NURBS-curve control in the scene to *path* as JSON.

    Records each control's curve shape and colour override. The transform's
    TRS is deliberately not included: the transform belongs to the rig --
    constraints, animation and hierarchy drive it -- so a snapshot that wrote
    positions back would fight the rig every time it loaded. CVs are stored in
    object space, so a shape returns exactly as drawn wherever the rig has
    since put the control.
    """
    from control_me.maya.scene_snapshot import save_scene_snapshot

    return save_scene_snapshot(path)


def save_selected_snapshot(path: str):
    """Write only the currently selected controls to *path* as JSON.

    Same record and restore semantics as :func:`save_snapshot` -- shape and
    colour override per curve, no TRS -- just scoped to the selection
    instead of the whole scene. A selected shape node resolves to its own
    transform, the same way every other selection-based operation here
    does; a selected node with no curve shape is silently skipped.
    """
    from control_me.maya.scene_snapshot import save_selection_snapshot

    return save_selection_snapshot(path)


def load_snapshot(path: str):
    """Restore the controls recorded in the snapshot at *path*.

    Puts each recorded shape and colour back, rebuilding the curve directly
    from the saved CVs -- no scale match, no flat-axis rotate, no re-center.
    Unlike :func:`replace`, snapshots restore literally, which is what makes
    this usable around a rig rebuild.

    Targets are resolved by UUID first, then full path, then short name: a
    name is user data that changes when somebody renames something, a UUID is
    identity. Entries with no match in the scene are reported, not created.
    """
    from control_me.maya.scene_snapshot import load_scene_snapshot

    return load_scene_snapshot(path)


def save_controls_snapshot(path: str, controls: Iterable[str]) -> SaveResult:
    """Save explicit component controls, preserving absent entries; no selection."""
    from control_me.maya.scene_snapshot import save_component_snapshot

    return save_component_snapshot(path, controls)


def load_controls_snapshot(
    path: str,
    controls: Iterable[str],
    *,
    allow_rebuild: bool = False,
) -> LoadResult:
    """Restore exact scoped names with strict errors and protected-shape preflight."""
    from control_me.maya.scene_snapshot import load_component_snapshot

    return load_component_snapshot(path, controls, allow_rebuild=allow_rebuild)
