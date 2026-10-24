"""
Database manager — SQLite persistence for the control shape library.

Stores built-in and custom user shapes. Custom shapes are saved from
the current Maya selection and can be browsed/applied like built-ins.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from control_me.model.shape_data import (
    JoinCurvesResult,
    encode_cv_data,
    multi_curve_payload,
    shape_labels,
)
from control_me.model.shape_data import join_curves as _join_curves

_CURRENT_VERSION = 7


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """One transaction on the library: commit on success, roll back on an
    exception, and always close the handle.

    Foreign keys are switched on per connection -- SQLite ignores the
    schema's ``REFERENCES`` / ``ON DELETE CASCADE`` clauses otherwise.
    """
    from control_me.paths import get_db_path
    conn = sqlite3.connect(get_db_path())
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            yield conn
    finally:
        conn.close()


def _migrate_db_if_needed() -> None:
    from control_me.paths import get_db_path
    db_path = get_db_path()
    if not os.path.exists(db_path):
        old = os.path.join(os.path.dirname(__file__), "controlme.db")
        if os.path.exists(old):
            import shutil
            shutil.copy2(old, db_path)


def initialize() -> None:
    """Create tables if they don't exist. Safe to call multiple times."""
    _migrate_db_if_needed()
    with get_connection() as conn:
        _apply_schema(conn)


def _apply_schema(conn: sqlite3.Connection) -> None:
    """Create any missing tables and run pending migrations on *conn*."""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS shapes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    NOT NULL UNIQUE,
            label       TEXT    NOT NULL,
            cv_data     TEXT,
            cv_count    INTEGER NOT NULL DEFAULT 0,
            degree      INTEGER NOT NULL DEFAULT 1,
            knots       TEXT,
            position    TEXT,
            is_builtin  INTEGER NOT NULL DEFAULT 0,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            preview_pitch REAL,
            preview_yaw   REAL,
            thumb_pitch   REAL,
            thumb_yaw     REAL
        );

        CREATE TABLE IF NOT EXISTS groups (
            id   INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT    NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS shape_groups (
            shape_id INTEGER REFERENCES shapes(id) ON DELETE CASCADE,
            group_id INTEGER REFERENCES groups(id) ON DELETE CASCADE,
            PRIMARY KEY (shape_id, group_id)
        );

        CREATE TABLE IF NOT EXISTS schema_version (
            version INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS deleted_builtins (
            name TEXT PRIMARY KEY
        );
    """)
    _migrate(conn)


def _migrate(conn: sqlite3.Connection) -> None:
    """Run pending schema migrations."""
    row = conn.execute("SELECT version FROM schema_version").fetchone()
    current = row["version"] if row else 0

    if current < 2:
        # Add columns that may be missing from v1 schemas.
        existing = {r[1] for r in conn.execute("PRAGMA table_info(shapes)").fetchall()}
        for col, definition in [
            ("cv_count",  "INTEGER NOT NULL DEFAULT 0"),
            ("degree",    "INTEGER NOT NULL DEFAULT 1"),
            ("knots",     "TEXT"),
            ("position",  "TEXT"),
        ]:
            if col not in existing:
                conn.execute(f"ALTER TABLE shapes ADD COLUMN {col} {definition}")

    if current < 3:
        existing = {r[1] for r in conn.execute("PRAGMA table_info(shapes)").fetchall()}
        if "color" not in existing:
            conn.execute("ALTER TABLE shapes ADD COLUMN color TEXT")

    if current < 4:
        existing = {r[1] for r in conn.execute("PRAGMA table_info(shapes)").fetchall()}
        if "sort_order" not in existing:
            conn.execute("ALTER TABLE shapes ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
            # Initialize sort_order from current row order
            rows = conn.execute("SELECT id FROM shapes ORDER BY is_builtin DESC, label").fetchall()
            for i, row in enumerate(rows):
                conn.execute("UPDATE shapes SET sort_order = ? WHERE id = ?", (i, row["id"]))

    if current < 5:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS deleted_builtins (
                name TEXT PRIMARY KEY
            )
        """)

    if current < 6:
        existing = {r[1] for r in conn.execute("PRAGMA table_info(shapes)").fetchall()}
        for col in ("preview_pitch", "preview_yaw"):
            if col not in existing:
                conn.execute(f"ALTER TABLE shapes ADD COLUMN {col} REAL")

    if current < 7:
        existing = {r[1] for r in conn.execute("PRAGMA table_info(shapes)").fetchall()}
        for col in ("thumb_pitch", "thumb_yaw"):
            if col not in existing:
                conn.execute(f"ALTER TABLE shapes ADD COLUMN {col} REAL")

    if current == 0:
        conn.execute("INSERT INTO schema_version (version) VALUES (?)", (_CURRENT_VERSION,))
    elif current < _CURRENT_VERSION:
        conn.execute("UPDATE schema_version SET version = ?", (_CURRENT_VERSION,))


def validate_and_migrate_file(path: str) -> None:
    """Check that *path* is an intact ControlMe library and bring its schema
    up to date, in place.

    Meant for a copy that is not live yet, so a bad file is found before it
    can replace anything. Raises ``sqlite3.DatabaseError`` for a corrupt or
    non-SQLite file and ``ValueError`` for a database with no ``shapes``
    table.
    """
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise sqlite3.DatabaseError(f"Database failed its integrity check: {result}")
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "shapes" not in tables:
            raise ValueError("The file is not a ControlMe library (no shapes table).")
        with conn:
            _apply_schema(conn)
    finally:
        conn.close()


def _next_sort_order(conn: sqlite3.Connection) -> int:
    """The ``sort_order`` that puts a new shape after every existing one."""
    return conn.execute(
        "SELECT COALESCE(MAX(sort_order), -1) FROM shapes").fetchone()[0] + 1


@contextmanager
def _staged_copy(src_path: str) -> Iterator[str]:
    """Yield a checked, migrated copy of *src_path* next to the active
    database, removed again afterwards whatever happens.

    Staged in the same folder so ``os.replace`` onto the active file is an
    atomic rename. Raises before yielding when the file is corrupt or is
    not a ControlMe library (see ``validate_and_migrate_file``).
    """
    import shutil

    from control_me.paths import get_db_path
    staged = get_db_path() + ".import"
    try:
        shutil.copy2(src_path, staged)
        validate_and_migrate_file(staged)
        yield staged
    finally:
        if os.path.exists(staged):
            os.remove(staged)


def export_library_file(dest_path: str) -> None:
    """Copy the active library file to *dest_path*."""
    import shutil

    from control_me.paths import get_db_path
    shutil.copy2(get_db_path(), dest_path)


def replace_library_file(src_path: str) -> None:
    """Swap the active library for the one at *src_path*, which is checked
    and migrated on a copy first so a bad file leaves the library untouched."""
    from control_me.paths import get_db_path
    with _staged_copy(src_path) as staged:
        os.replace(staged, get_db_path())


def merge_library_file(src_path: str) -> tuple[list[str], list[str]]:
    """Add every shape of the library at *src_path* whose name the active
    library lacks; return ``(added, skipped)`` names in *src_path*'s order.

    A shape whose name already exists is skipped and left exactly as it
    is, and so is a built-in the user deleted from this library. Added
    shapes keep all their stored data, groups included (a group missing
    here is created), and go after the existing ones, in their own order.
    The file is checked and migrated on a copy first, so a bad file raises
    with nothing changed.
    """
    with _staged_copy(src_path) as staged:
        src = sqlite3.connect(staged)
        src.row_factory = sqlite3.Row
        try:
            # A newer schema may have columns this version would drop or
            # cannot read; Replace keeps them, Merge cannot.
            version = src.execute("SELECT version FROM schema_version").fetchone()[0]
            if version > _CURRENT_VERSION:
                raise ValueError(
                    "This library was saved by a newer ControlMe. Update "
                    "ControlMe to merge it, or use Replace library.")
            rows = src.execute("SELECT * FROM shapes ORDER BY sort_order, id").fetchall()
            groups_of: dict[int, list[str]] = {}
            for r in src.execute(
                    "SELECT sg.shape_id, g.name FROM shape_groups sg "
                    "JOIN groups g ON g.id = sg.group_id"):
                groups_of.setdefault(r["shape_id"], []).append(r["name"])
        finally:
            src.close()

    added: list[str] = []
    skipped: list[str] = []
    with get_connection() as conn:
        # The staged copy was migrated to this schema, so every row carries
        # the same columns.
        columns = [r[1] for r in conn.execute("PRAGMA table_info(shapes)")
                   if r[1] not in ("id", "sort_order")]
        sql = (f"INSERT INTO shapes ({', '.join(columns)}, sort_order) "
               f"VALUES ({', '.join('?' * len(columns))}, ?)")
        excluded = {r["name"] for r in conn.execute(
            "SELECT name FROM shapes UNION SELECT name FROM deleted_builtins")}
        order = _next_sort_order(conn)
        for row in rows:
            if row["name"] in excluded:
                skipped.append(row["name"])
                continue
            shape_id = conn.execute(sql, [row[c] for c in columns] + [order]).lastrowid
            for group in groups_of.get(row["id"], []):
                conn.execute("INSERT OR IGNORE INTO groups (name) VALUES (?)", (group,))
                conn.execute(
                    "INSERT INTO shape_groups (shape_id, group_id) "
                    "SELECT ?, id FROM groups WHERE name = ?", (shape_id, group))
            order += 1
            added.append(row["name"])
    return added, skipped


# ------------------------------------------------------------------
# Whole-library snapshot (undo / redo)
# ------------------------------------------------------------------

# Every table the library's state lives in, parents before children.
LIBRARY_TABLES = ("shapes", "groups", "shape_groups", "deleted_builtins")


def snapshot_library() -> dict:
    """Capture every row of the library tables, ids included.

    Returns ``{table: (columns, rows)}``; hand it to ``restore_library`` to
    put the library back exactly as it was. The library is small (one row
    per shape), so a full copy per step is cheaper to reason about than
    per-operation inverse updates -- and covers every operation at once.
    """
    snap = {}
    with get_connection() as conn:
        for table in LIBRARY_TABLES:
            cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
            rows = [tuple(r) for r in conn.execute(
                f"SELECT {', '.join(cols)} FROM {table} ORDER BY rowid").fetchall()] if cols else []
            snap[table] = (cols, rows)
    return snap


def restore_library(snap: dict) -> None:
    """Replace the library tables' contents with a ``snapshot_library`` copy,
    in one transaction."""
    with get_connection() as conn:
        for table in reversed(LIBRARY_TABLES):
            conn.execute(f"DELETE FROM {table}")
        for table in LIBRARY_TABLES:
            cols, rows = snap[table]
            if rows:
                marks = ", ".join("?" * len(cols))
                conn.executemany(
                    f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({marks})", rows)


# ------------------------------------------------------------------
# Shapes
# ------------------------------------------------------------------

def get_all_shapes() -> list:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM shapes ORDER BY sort_order").fetchall()
    return [dict(r) for r in rows]


def reorder_shapes(ordered_names: list[str]) -> None:
    """Set sort_order to match ``ordered_names``, position by position.

    ``ordered_names`` must be the full library in its new order — a
    partial list would leave the shapes it omits with whatever sort_order
    they already had, interleaving them unpredictably with the ones that
    did get renumbered.
    """
    with get_connection() as conn:
        conn.executemany(
            "UPDATE shapes SET sort_order = ? WHERE name = ?",
            [(i, name) for i, name in enumerate(ordered_names)],
        )


def get_shape_labels() -> dict:
    """Return an ordered {name: label} dict of all shapes from the DB."""
    return shape_labels(get_all_shapes())


def get_shape(name: str) -> dict | None:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM shapes WHERE name = ?", (name,)).fetchone()
    return dict(row) if row else None


def update_preview_rotation(name: str, pitch: float, yaw: float) -> None:
    """Remember the rotatable preview's last orbit angle for shape
    ``name``, so re-selecting it later opens the preview at the same
    angle it was left at instead of resetting to the default view.
    Requested live: "cuando vuelvo a clickear el item, abre el preview
    en la misma posicion que lo deje". Persisted per-shape (not a
    single global angle) since different shapes are naturally easiest
    to read from different sides."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE shapes SET preview_pitch = ?, preview_yaw = ? WHERE name = ?",
            (pitch, yaw, name),
        )


def update_thumbnail_rotation(
    name: str, pitch: float | None, yaw: float | None
) -> None:
    """Set the angle shape ``name``'s grid thumbnail is drawn from (taken
    from the preview's current view), or clear it with ``None`` to go back
    to the default perspective."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE shapes SET thumb_pitch = ?, thumb_yaw = ? WHERE name = ?",
            (pitch, yaw, name),
        )


def save_custom_shape(
    name: str,
    label: str,
    shapes_data: list,
    position: tuple | None = None,
) -> int | None:
    """Save a user-defined shape captured from Maya.

    Args:
        name:        Unique key for the shape.
        label:       Human-readable display name.
        shapes_data: List of dicts with keys cv_positions, degree, knots,
                     and optionally color (an (r, g, b) tuple) -- set on a
                     curve that should keep its own color independent of
                     this shape's overall one (see combine_shapes in
                     shape_service.py, the one writer of per-curve color).
                     Single-shape is stored as the old flat format for
                     backward compatibility; multi-shape uses the v2 format.
        position:    World-space position of the object (x, y, z).
    """
    first = shapes_data[0]
    degree = first.get("degree", 1)
    knots  = first.get("knots")

    cv_json  = encode_cv_data(shapes_data)
    cv_count = sum(len(s["cv_positions"]) for s in shapes_data)

    knots_json = json.dumps(knots) if knots else None
    pos_json   = json.dumps(list(position)) if position else None

    with get_connection() as conn:
        cur = conn.execute(
            """INSERT OR REPLACE INTO shapes
               (name, label, cv_data, cv_count, degree, knots, position, is_builtin)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (name, label, cv_json, cv_count, degree, knots_json, pos_json),
        )
        return cur.lastrowid


def update_shape_color(name: str, rgb: tuple | None) -> None:
    """Save or clear the display color for a shape -- and, for a
    combined (v2) shape, every one of its curves too.

    Reported live: setting a new color on a combined control from the
    toolbar left each curve showing whatever color it already had (or
    none), and the only way to actually recolor every piece was one at a
    time via the Sub-shapes menu. This now always pushes ``rgb``
    (``None`` included) onto every curve's own ``"color"`` too, so the
    toolbar's Color swatch and Reset Color act on the WHOLE control, not
    just its own top-level color column -- a per-curve color set
    afterward via Sub-shapes still overrides just that one curve, same
    as always.

    Args:
        name: Shape key.
        rgb:  (r, g, b) floats in 0-1 range, or None to clear.
    """
    color_json = json.dumps(list(rgb)) if rgb else None
    with get_connection() as conn:
        row = conn.execute(
            "SELECT cv_data FROM shapes WHERE name = ?", (name,)
        ).fetchone()
        cv_data_json = _set_per_curve_colors(row["cv_data"], rgb) if row is not None else None
        if cv_data_json is not None:
            conn.execute(
                "UPDATE shapes SET color = ?, cv_data = ? WHERE name = ?",
                (color_json, cv_data_json, name),
            )
        else:
            conn.execute("UPDATE shapes SET color = ? WHERE name = ?", (color_json, name))


def _set_per_curve_colors(cv_data_json: str, rgb: tuple | None) -> str | None:
    """Return ``cv_data_json`` with every v2 curve's own ``"color"`` set
    to ``rgb`` (removed when ``rgb`` is None), or ``None`` for a v1/flat
    shape, which has no per-curve colors to touch at all."""
    data = multi_curve_payload(cv_data_json)
    if data is None:
        return None
    for s in data.get("shapes", []):
        if rgb is None:
            s.pop("color", None)
        else:
            s["color"] = list(rgb)
    return json.dumps(data)



def _update_curve_field(name: str, index: int, field: str, value) -> None:
    """Set (or, when ``value`` is None, clear) one ``field`` on curve
    ``index`` of a v2 combined shape's ``cv_data``.

    A silent no-op when the shape isn't v2 (a single curve has nothing to
    index into) or ``index`` is out of range -- there is nothing for the
    Sub-shapes menu to have targeted in either case, so failing loudly here
    would only be reachable through a stale menu, never a real user action.
    """
    with get_connection() as conn:
        row = conn.execute(
            "SELECT cv_data FROM shapes WHERE name = ?", (name,)
        ).fetchone()
        data = multi_curve_payload(row["cv_data"]) if row is not None else None
        if data is None:
            return
        shapes = data.get("shapes", [])
        if not (0 <= index < len(shapes)):
            return
        if value is None:
            shapes[index].pop(field, None)
        else:
            shapes[index][field] = value
        conn.execute(
            "UPDATE shapes SET cv_data = ? WHERE name = ?",
            (json.dumps(data), name),
        )


def update_curve_name(name: str, index: int, new_name: str) -> None:
    """Set curve ``index`` of a combined shape's own display name."""
    _update_curve_field(name, index, "name", new_name)


def update_curve_color(name: str, index: int, rgb: tuple | None) -> None:
    """Set or clear curve ``index``'s own color override.

    Pass ``rgb=None`` to clear -- same "one curve independent of the
    shape's overall color" convention ``save_custom_shape``'s per-curve
    ``"color"`` already uses.
    """
    _update_curve_field(name, index, "color", list(rgb) if rgb else None)


def remove_curve(name: str, index: int) -> None:
    """Remove curve ``index`` from a combined (v2) shape.

    A silent no-op when the shape isn't v2, ``index`` is out of range, or
    only one curve remains -- same "stale menu, nothing real to target"
    convention ``_update_curve_field`` already uses. The last curve is
    never removable this way (Remove the whole shape from the library
    instead) -- a shape with zero curves has no geometry left to show.
    """
    with get_connection() as conn:
        row = conn.execute(
            "SELECT cv_data FROM shapes WHERE name = ?", (name,)
        ).fetchone()
        data = multi_curve_payload(row["cv_data"]) if row is not None else None
        if data is None:
            return
        shapes = data.get("shapes", [])
        if not (0 <= index < len(shapes)) or len(shapes) <= 1:
            return
        del shapes[index]
        cv_count = sum(len(s["cv"]) for s in shapes)
        conn.execute(
            "UPDATE shapes SET cv_data = ?, cv_count = ? WHERE name = ?",
            (json.dumps(data), cv_count, name),
        )


def join_curves(
    name: str, indices: list[int], tolerance: float | None = None
) -> "JoinCurvesResult | None":
    """Merge 2+ of a combined (v2) shape's own curves (by index) end-to-
    end into a single curve, replacing them in place -- everything about
    "Combine" already does for whole shapes, but for curves already
    living inside one shape, and welding geometry together instead of
    just bundling curves side by side. See shape_data.join_curves for
    the actual geometry (branch/gap/degree validation) and what
    ``tolerance`` (None = its own size-relative default) and a failure's
    ``suggested_tolerance`` mean.

    Returns a ``JoinCurvesResult`` (``ok=False``) on failure -- carrying
    both the user-facing reason and, when the failure was specifically
    "too far apart", a tolerance that would fix it, for a caller to
    offer as a one-off retry -- or None on success. Every OTHER curve in
    the shape (not in ``indices``) is left completely untouched, same as
    ``remove_curve`` above -- this only ever rewrites the JSON's
    ``shapes`` list, never re-derives it from a full decode/recombine
    round trip.
    """
    if len(indices) < 2:
        return JoinCurvesResult(ok=False, error="Select at least two sub-shapes to join.")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT cv_data FROM shapes WHERE name = ?", (name,)
        ).fetchone()
        if row is None or row["cv_data"] is None:
            return JoinCurvesResult(ok=False, error="Shape not found.")
        data = multi_curve_payload(row["cv_data"])
        if data is None:
            return JoinCurvesResult(
                ok=False, error="This shape has no separate sub-shapes to join."
            )
        shapes = data.get("shapes", [])
        if not all(0 <= i < len(shapes) for i in indices):
            return JoinCurvesResult(ok=False, error="Selected sub-shapes are out of range.")

        curves = [
            {
                "cv_positions": shapes[i]["cv"],
                "degree": shapes[i].get("degree", 1),
                "form": shapes[i].get("form", 0),
                "color": tuple(shapes[i]["color"]) if shapes[i].get("color") else None,
            }
            for i in indices
        ]
        result = _join_curves(curves, tolerance=tolerance)
        if not result.ok or result.curve is None:
            return result

        new_entry = {
            "cv": [list(p) for p in result.curve["cv_positions"]],
            "degree": result.curve["degree"],
            "knots": None,
            "form": result.curve["form"],
        }
        if result.curve.get("color"):
            new_entry["color"] = list(result.curve["color"])

        joined = set(indices)
        new_shapes = []
        inserted = False
        for i, shape in enumerate(shapes):
            if i in joined:
                if not inserted:
                    new_shapes.append(new_entry)
                    inserted = True
                continue
            new_shapes.append(shape)

        data["shapes"] = new_shapes
        cv_count = sum(len(s["cv"]) for s in new_shapes)
        conn.execute(
            "UPDATE shapes SET cv_data = ?, cv_count = ? WHERE name = ?",
            (json.dumps(data), cv_count, name),
        )
    return None


def unique_shape_name(base: str) -> str:
    """Return ``base`` if free, otherwise ``base`` with a numeric suffix.

    Used for shapes whose name isn't derived from renaming or duplicating
    an existing one (e.g. combining several into a new one), where there
    is no single source name to number from the way duplicate_shape does.
    """
    existing = {s["name"] for s in get_all_shapes()}
    if base not in existing:
        return base
    counter = 1
    candidate = f"{base}_{counter}"
    while candidate in existing:
        counter += 1
        candidate = f"{base}_{counter}"
    return candidate


def duplicate_shape(name: str) -> str | None:
    """Duplicate a shape with an auto-incremented name (like Maya).

    The duplicate is inserted right after the source in sort order.
    Returns the new shape's name, or None if the source doesn't exist.
    """
    source = get_shape(name)
    if not source:
        return None

    # Find next available number suffix
    existing = {s["name"] for s in get_all_shapes()}
    base = name.rstrip("0123456789")
    counter = 1
    new_name = f"{base}{counter}"
    while new_name in existing:
        counter += 1
        new_name = f"{base}{counter}"

    new_label = source["label"].rstrip("0123456789").rstrip() + f" {counter}"
    src_order = source.get("sort_order", 0)

    with get_connection() as conn:
        # Push everything after the source down by 1
        conn.execute(
            "UPDATE shapes SET sort_order = sort_order + 1 WHERE sort_order > ?",
            (src_order,),
        )
        conn.execute(
            """INSERT INTO shapes
               (name, label, cv_data, cv_count, degree, knots, position, color,
                is_builtin, sort_order)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
            (new_name, new_label, source["cv_data"], source["cv_count"],
             source["degree"], source["knots"], source["position"],
             source["color"], src_order + 1),
        )
    return new_name


def rename_shape(name: str, new_label: str) -> str:
    """Rename a shape's display label and key."""
    # Generate a key from the label
    new_name = new_label.lower().replace(" ", "_")
    existing = {s["name"] for s in get_all_shapes()}
    # Avoid collision (but allow keeping the same name)
    if new_name != name and new_name in existing:
        counter = 1
        while f"{new_name}{counter}" in existing:
            counter += 1
        new_name = f"{new_name}{counter}"

    with get_connection() as conn:
        conn.execute(
            "UPDATE shapes SET name = ?, label = ? WHERE name = ?",
            (new_name, new_label, name),
        )
    return new_name


def delete_shape(name: str) -> None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT is_builtin FROM shapes WHERE name = ?", (name,)
        ).fetchone()
        if row and row["is_builtin"]:
            conn.execute(
                "INSERT OR IGNORE INTO deleted_builtins (name) VALUES (?)", (name,)
            )
        conn.execute("DELETE FROM shapes WHERE name = ?", (name,))


# ------------------------------------------------------------------
# Groups
# ------------------------------------------------------------------

def get_groups() -> list:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM groups ORDER BY name").fetchall()
    return [dict(r) for r in rows]


def create_group(name: str) -> int | None:
    with get_connection() as conn:
        cur = conn.execute("INSERT OR IGNORE INTO groups (name) VALUES (?)", (name,))
        return cur.lastrowid


def assign_to_group(shape_name: str, group_name: str) -> None:
    shape = get_shape(shape_name)
    if not shape:
        return
    with get_connection() as conn:
        group = conn.execute("SELECT id FROM groups WHERE name = ?", (group_name,)).fetchone()
        if group:
            conn.execute(
                "INSERT OR IGNORE INTO shape_groups (shape_id, group_id) VALUES (?, ?)",
                (shape["id"], group["id"]),
            )


# ------------------------------------------------------------------
# Seed built-in shapes on first run
# ------------------------------------------------------------------

def seed_builtins() -> None:
    """Insert built-in shape data into DB if not already present."""
    from control_me.model.shapes import SHAPE_LABELS, SHAPES

    with get_connection() as conn:
        existing = {r["name"] for r in conn.execute("SELECT name FROM shapes").fetchall()}
        deleted  = {r["name"] for r in conn.execute("SELECT name FROM deleted_builtins").fetchall()}
        next_order = _next_sort_order(conn)
        for key, label in SHAPE_LABELS.items():
            shape = SHAPES.get(key, {})

            if shape.get("type") == "circle":
                cv_data = None
                cv_count = 8  # Maya circle default
                degree = 3
                knots_json = None
            else:
                points = shape.get("points", [])
                cv_data = json.dumps(points)
                cv_count = len(points)
                degree = shape.get("degree", 1)
                knots_json = json.dumps(shape["knots"]) if "knots" in shape else None

            if key not in existing and key not in deleted:
                conn.execute(
                    """INSERT INTO shapes
                       (name, label, cv_data, cv_count, degree, knots, position,
                        is_builtin, sort_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)""",
                    (key, label, cv_data, cv_count, degree, knots_json, None, next_order),
                )
                next_order += 1
            elif key in existing:
                # Update existing built-ins with curve data if missing.
                conn.execute(
                    """UPDATE shapes
                       SET cv_data = COALESCE(cv_data, ?),
                           cv_count = CASE WHEN cv_count = 0 THEN ? ELSE cv_count END,
                           degree = CASE WHEN degree = 1 AND ? != 1 THEN ? ELSE degree END,
                           knots = COALESCE(knots, ?)
                       WHERE name = ? AND is_builtin = 1""",
                    (cv_data, cv_count, degree, degree, knots_json, key),
                )
