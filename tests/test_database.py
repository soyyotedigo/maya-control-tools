"""Tests for the database manager — no Maya required."""

import json

import pytest

from control_me.database import manager


@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    """Redirect the database to a temporary file for each test."""
    db_path = str(tmp_path / "test_controlme.db")
    monkeypatch.setattr("control_me.paths.get_db_path", lambda: db_path)
    manager.initialize()
    return db_path


def test_initialize_creates_tables():
    with manager.get_connection() as conn:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert "shapes" in tables
    assert "groups" in tables
    assert "shape_groups" in tables
    assert "schema_version" in tables
    assert "deleted_builtins" in tables


def test_shapes_table_has_new_columns():
    with manager.get_connection() as conn:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(shapes)").fetchall()}
    assert "cv_count" in columns
    assert "degree" in columns
    assert "knots" in columns
    assert "position" in columns
    assert "color" in columns
    assert "sort_order" in columns
    assert "preview_pitch" in columns
    assert "preview_yaw" in columns


def test_save_custom_shape_minimal():
    cv_positions = [(0, 0, 0), (1, 0, 0), (1, 1, 0)]
    shapes_data = [{"cv_positions": cv_positions, "degree": 1, "knots": None}]
    row_id = manager.save_custom_shape("test_tri", "Test Triangle", shapes_data)
    assert row_id > 0

    shape = manager.get_shape("test_tri")
    assert shape is not None
    assert shape["label"] == "Test Triangle"
    assert shape["cv_count"] == 3
    assert shape["degree"] == 1
    assert shape["knots"] is None
    assert shape["position"] is None
    assert shape["is_builtin"] == 0
    assert json.loads(shape["cv_data"]) == [list(p) for p in cv_positions]
    assert shape["preview_pitch"] is None
    assert shape["preview_yaw"] is None


def test_update_preview_rotation_persists_and_only_touches_that_shape():
    shape = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
    manager.save_custom_shape("rot_a", "RotA", shape)
    manager.save_custom_shape("rot_b", "RotB", shape)

    manager.update_preview_rotation("rot_a", 12.5, -40.0)

    a = manager.get_shape("rot_a")
    assert a["preview_pitch"] == 12.5
    assert a["preview_yaw"] == -40.0
    b = manager.get_shape("rot_b")
    assert b["preview_pitch"] is None
    assert b["preview_yaw"] is None


def test_save_custom_shape_full():
    cv_positions = [(0, 0, 0), (1, 0, 0), (2, 1, 0), (3, 0, 0)]
    knots = [0, 1, 2, 3, 4, 5]
    position = (5.0, 10.0, -3.0)
    shapes_data = [{"cv_positions": cv_positions, "degree": 3, "knots": knots}]

    row_id = manager.save_custom_shape(
        name="test_curve",
        label="Test Curve",
        shapes_data=shapes_data,
        position=position,
    )
    assert row_id > 0

    shape = manager.get_shape("test_curve")
    assert shape["cv_count"] == 4
    assert shape["degree"] == 3
    assert json.loads(shape["knots"]) == knots
    assert json.loads(shape["position"]) == [5.0, 10.0, -3.0]


def test_seed_builtins_populates_cv_data():
    manager.seed_builtins()
    shape = manager.get_shape("square")
    assert shape is not None
    assert shape["is_builtin"] == 1
    assert shape["cv_count"] == 5
    assert shape["degree"] == 1
    cv_data = json.loads(shape["cv_data"])
    assert len(cv_data) == 5


def test_seed_builtins_circle_defaults():
    manager.seed_builtins()
    shape = manager.get_shape("circle")
    assert shape is not None
    assert shape["cv_count"] == 8
    assert shape["degree"] == 3


def test_delete_shape():
    manager.save_custom_shape(
        "to_delete",
        "Delete Me",
        [{"cv_positions": [(0, 0, 0)], "degree": 1, "knots": None}],
    )
    manager.delete_shape("to_delete")
    assert manager.get_shape("to_delete") is None


def test_save_custom_shape_multishape_uses_v2_payload():
    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None, "form": 0},
        {
            "cv_positions": [(0, 0, 0), (0, 1, 0)],
            "degree": 1,
            "knots": [0, 1],
            "form": 1,
        },
    ]

    manager.save_custom_shape("combo", "Combo", shapes_data)

    shape = manager.get_shape("combo")
    payload = json.loads(shape["cv_data"])
    assert payload["v"] == 2
    assert len(payload["shapes"]) == 2
    assert shape["cv_count"] == 4


def test_update_shape_color_reset_clears_per_curve_colors_too():
    """Reset Color on a combined shape must clear every curve's own color,
    not just the shape's overall one -- a combined shape's v2 cv_data
    carries an independent "color" per curve (see save_custom_shape /
    combine_shapes), which update_shape_color(None) used to leave alone,
    so a combined shape kept showing both source colors after reset.
    """
    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None,
         "color": (1.0, 0.0, 0.0)},
        {"cv_positions": [(0, 0, 0), (0, 1, 0)], "degree": 1, "knots": None,
         "color": (1.0, 1.0, 0.0)},
    ]
    manager.save_custom_shape("combo", "Combo", shapes_data)
    manager.update_shape_color("combo", (0.5, 0.5, 0.5))

    manager.update_shape_color("combo", None)

    shape = manager.get_shape("combo")
    assert shape["color"] is None
    payload = json.loads(shape["cv_data"])
    assert all("color" not in s for s in payload["shapes"])


def test_update_shape_color_set_pushes_the_new_color_onto_every_curve_too():
    """Setting an explicit color from the toolbar must overwrite every
    curve's own color, not just the shape's overall one -- reported
    live: recoloring a combined control left each curve showing its
    old (or no) color, and the only way to actually recolor every piece
    was one at a time via the Sub-shapes menu. A per-curve color set
    afterward via Sub-shapes still overrides just that one curve."""
    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None,
         "color": (1.0, 0.0, 0.0)},
        {"cv_positions": [(0, 0, 0), (0, 1, 0)], "degree": 1, "knots": None},
    ]
    manager.save_custom_shape("combo2", "Combo2", shapes_data)

    manager.update_shape_color("combo2", (0.2, 0.2, 0.2))

    shape = manager.get_shape("combo2")
    assert shape["color"] == json.dumps([0.2, 0.2, 0.2])
    payload = json.loads(shape["cv_data"])
    assert payload["shapes"][0]["color"] == [0.2, 0.2, 0.2]
    assert payload["shapes"][1]["color"] == [0.2, 0.2, 0.2]


def test_update_curve_name_sets_only_that_curve():
    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(0, 0, 0), (0, 1, 0)], "degree": 1, "knots": None},
    ]
    manager.save_custom_shape("combo", "Combo", shapes_data)

    manager.update_curve_name("combo", 0, "Left Part")

    payload = json.loads(manager.get_shape("combo")["cv_data"])
    assert payload["shapes"][0]["name"] == "Left Part"
    assert "name" not in payload["shapes"][1]


def test_update_curve_color_sets_and_clears_only_that_curve():
    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(0, 0, 0), (0, 1, 0)], "degree": 1, "knots": None,
         "color": (1.0, 1.0, 0.0)},
    ]
    manager.save_custom_shape("combo3", "Combo3", shapes_data)

    manager.update_curve_color("combo3", 0, (0.0, 1.0, 0.0))
    payload = json.loads(manager.get_shape("combo3")["cv_data"])
    assert payload["shapes"][0]["color"] == [0.0, 1.0, 0.0]
    assert payload["shapes"][1]["color"] == [1.0, 1.0, 0.0]

    manager.update_curve_color("combo3", 1, None)
    payload = json.loads(manager.get_shape("combo3")["cv_data"])
    assert "color" not in payload["shapes"][1]
    assert payload["shapes"][0]["color"] == [0.0, 1.0, 0.0]


def test_update_curve_field_is_a_noop_on_single_curve_shape():
    """A shape with only one curve has no v2 payload to index into --
    Sub-shapes is disabled for it in the UI, and a stale/racing call must
    not raise or silently create a v2 payload out of the flat format."""
    shape = [{"cv_positions": [(0, 0, 0), (1, 1, 1)], "degree": 1, "knots": None}]
    manager.save_custom_shape("single", "Single", shape)

    manager.update_curve_name("single", 0, "Should not apply")
    manager.update_curve_color("single", 0, (1.0, 0.0, 0.0))

    shape_row = manager.get_shape("single")
    assert shape_row["color"] is None
    assert json.loads(shape_row["cv_data"]) == [[0, 0, 0], [1, 1, 1]]


def test_update_curve_field_is_a_noop_on_out_of_range_index():
    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(0, 0, 0), (0, 1, 0)], "degree": 1, "knots": None},
    ]
    manager.save_custom_shape("combo4", "Combo4", shapes_data)

    manager.update_curve_name("combo4", 99, "Out of range")

    payload = json.loads(manager.get_shape("combo4")["cv_data"])
    assert all("name" not in s for s in payload["shapes"])


def test_remove_curve_drops_only_that_curve():
    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(0, 0, 0), (0, 1, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(0, 0, 0), (0, 0, 1)], "degree": 1, "knots": None},
    ]
    manager.save_custom_shape("combo5", "Combo5", shapes_data)

    manager.remove_curve("combo5", 1)

    payload = json.loads(manager.get_shape("combo5")["cv_data"])
    assert len(payload["shapes"]) == 2
    assert payload["shapes"][0]["cv"] == [[0, 0, 0], [1, 0, 0]]
    assert payload["shapes"][1]["cv"] == [[0, 0, 0], [0, 0, 1]]
    assert manager.get_shape("combo5")["cv_count"] == 4


def test_remove_curve_is_a_noop_on_the_last_remaining_curve():
    """A shape needs at least one curve to have any geometry -- confirmed
    live that this must never be removable through Remove (the whole shape
    goes through the library's own Remove instead)."""
    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(0, 0, 0), (0, 1, 0)], "degree": 1, "knots": None},
    ]
    manager.save_custom_shape("combo6", "Combo6", shapes_data)
    manager.remove_curve("combo6", 0)

    manager.remove_curve("combo6", 0)

    payload = json.loads(manager.get_shape("combo6")["cv_data"])
    assert len(payload["shapes"]) == 1
    assert payload["shapes"][0]["cv"] == [[0, 0, 0], [0, 1, 0]]


def test_remove_curve_is_a_noop_on_single_curve_shape_and_out_of_range_index():
    shape = [{"cv_positions": [(0, 0, 0), (1, 1, 1)], "degree": 1, "knots": None}]
    manager.save_custom_shape("single2", "Single2", shape)
    manager.remove_curve("single2", 0)
    assert json.loads(manager.get_shape("single2")["cv_data"]) == [[0, 0, 0], [1, 1, 1]]

    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(0, 0, 0), (0, 1, 0)], "degree": 1, "knots": None},
    ]
    manager.save_custom_shape("combo7", "Combo7", shapes_data)
    manager.remove_curve("combo7", 99)
    payload = json.loads(manager.get_shape("combo7")["cv_data"])
    assert len(payload["shapes"]) == 2


def test_join_curves_welds_two_touching_curves_into_one():
    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(1, 0, 0), (2, 0, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(5, 5, 5), (6, 6, 6)], "degree": 1, "knots": None},
    ]
    manager.save_custom_shape("joinme", "JoinMe", shapes_data)

    result = manager.join_curves("joinme", [0, 1])

    assert result is None
    payload = json.loads(manager.get_shape("joinme")["cv_data"])
    assert len(payload["shapes"]) == 2
    assert payload["shapes"][0]["cv"] == [[0, 0, 0], [1, 0, 0], [2, 0, 0]]
    assert payload["shapes"][1]["cv"] == [[5, 5, 5], [6, 6, 6]]  # untouched
    assert manager.get_shape("joinme")["cv_count"] == 5


def test_join_curves_walks_a_linear_branch_into_one_curve():
    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(1, 0, 0), (2, 0, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(1, 0, 0), (1, 1, 0)], "degree": 1, "knots": None},
    ]
    manager.save_custom_shape("branchy", "Branchy", shapes_data)

    result = manager.join_curves("branchy", [0, 1, 2])

    assert result is None  # success
    payload = json.loads(manager.get_shape("branchy")["cv_data"])
    assert len(payload["shapes"]) == 1

def test_join_curves_requires_at_least_two_indices():
    shape = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
    manager.save_custom_shape("single3", "Single3", shape)

    assert manager.join_curves("single3", [0]) is not None


def test_join_curves_on_a_non_combined_shape_is_an_error():
    shape = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
    manager.save_custom_shape("single4", "Single4", shape)

    result = manager.join_curves("single4", [0, 1])

    assert result is not None


def test_join_curves_with_an_explicit_tolerance_bridges_a_real_gap():
    shapes_data = [
        {"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None},
        {"cv_positions": [(1.5, 0, 0), (2, 0, 0)], "degree": 1, "knots": None},
    ]
    manager.save_custom_shape("gapjoin", "GapJoin", shapes_data)

    # Default (size-relative) tolerance is too tight for this gap.
    failed = manager.join_curves("gapjoin", [0, 1])
    assert failed is not None
    assert failed.suggested_tolerance is not None

    result = manager.join_curves("gapjoin", [0, 1], tolerance=failed.suggested_tolerance)

    assert result is None
    payload = json.loads(manager.get_shape("gapjoin")["cv_data"])
    assert len(payload["shapes"]) == 1


def test_duplicate_shape_creates_numbered_copy_after_source():
    shape = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
    manager.save_custom_shape("circle", "Circle", shape)
    manager.save_custom_shape("arrow", "Arrow", shape)
    with manager.get_connection() as conn:
        conn.execute("UPDATE shapes SET sort_order = 1 WHERE name = 'circle'")
        conn.execute("UPDATE shapes SET sort_order = 2 WHERE name = 'arrow'")

    new_name = manager.duplicate_shape("circle")

    with manager.get_connection() as conn:
        rows = conn.execute(
            "SELECT name, label, sort_order FROM shapes ORDER BY sort_order"
        ).fetchall()
    assert new_name == "circle1"
    assert [(row["name"], row["sort_order"]) for row in rows] == [
        ("circle", 1),
        ("circle1", 2),
        ("arrow", 3),
    ]
    assert rows[1]["label"] == "Circle 1"


def test_rename_shape_appends_suffix_on_collision():
    shape = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
    manager.save_custom_shape("circle", "Circle", shape)
    manager.save_custom_shape("arrow", "Arrow", shape)

    new_name = manager.rename_shape("circle", "Arrow")

    assert new_name == "arrow1"
    renamed = manager.get_shape("arrow1")
    assert renamed is not None
    assert renamed["label"] == "Arrow"
    assert manager.get_shape("circle") is None


def test_delete_builtin_tracks_deleted_builtins():
    manager.seed_builtins()

    manager.delete_shape("circle")

    with manager.get_connection() as conn:
        deleted = conn.execute("SELECT name FROM deleted_builtins").fetchall()
    assert {row[0] for row in deleted} == {"circle"}
    assert manager.get_shape("circle") is None


def test_groups_can_be_created_and_assigned():
    manager.save_custom_shape(
        "shape_a",
        "Shape A",
        [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}],
    )

    manager.create_group("rig")
    manager.assign_to_group("shape_a", "rig")

    groups = manager.get_groups()
    with manager.get_connection() as conn:
        rows = conn.execute("SELECT shape_id, group_id FROM shape_groups").fetchall()
    assert [group["name"] for group in groups] == ["rig"]
    assert len(rows) == 1


def test_initialize_twice_preserves_latest_schema_version(tmp_path, monkeypatch):
    """Calling initialize() repeatedly should preserve the latest schema."""
    manager.initialize()
    manager.initialize()
    with manager.get_connection() as conn:
        version = conn.execute("SELECT version FROM schema_version").fetchone()[0]
        columns = {r[1] for r in conn.execute("PRAGMA table_info(shapes)").fetchall()}
    assert version == manager._CURRENT_VERSION
    assert {"color", "sort_order", "cv_count", "degree", "knots", "position"} <= columns


def test_reorder_shapes_sets_sort_order_by_position():
    shape = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
    for name in ("circle", "arrow", "cross"):
        manager.save_custom_shape(name, name.title(), shape)

    manager.reorder_shapes(["cross", "circle", "arrow"])

    assert [s["name"] for s in manager.get_all_shapes()] == ["cross", "circle", "arrow"]


def test_reorder_shapes_ignores_names_that_do_not_exist():
    """A stale key (e.g. one deleted between reading the order and saving
    it) must not raise -- the UPDATE simply matches no row."""
    shape = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
    manager.save_custom_shape("circle", "Circle", shape)

    manager.reorder_shapes(["missing", "circle"])

    assert [s["name"] for s in manager.get_all_shapes()] == ["circle"]


def test_thumbnail_rotation_can_be_set_and_cleared_per_shape():
    shape = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
    manager.save_custom_shape("thumb_a", "ThumbA", shape)
    manager.save_custom_shape("thumb_b", "ThumbB", shape)
    assert manager.get_shape("thumb_a")["thumb_pitch"] is None

    manager.update_thumbnail_rotation("thumb_a", 60.0, -30.0)
    assert manager.get_shape("thumb_a")["thumb_pitch"] == 60.0
    assert manager.get_shape("thumb_a")["thumb_yaw"] == -30.0
    assert manager.get_shape("thumb_b")["thumb_pitch"] is None

    manager.update_thumbnail_rotation("thumb_a", None, None)
    assert manager.get_shape("thumb_a")["thumb_pitch"] is None


# ---------------------------------------------------------------------------
# Connection lifecycle and referential integrity
# ---------------------------------------------------------------------------

def test_connection_is_closed_when_the_block_ends():
    """`with sqlite3.connect()` only commits; it never closed the handle, so
    release depended on the garbage collector."""
    import sqlite3

    with manager.get_connection() as conn:
        conn.execute("SELECT 1")

    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_connection_commits_on_success_and_rolls_back_on_error():
    with manager.get_connection() as conn:
        conn.execute("INSERT INTO groups (name) VALUES ('kept')")

    with pytest.raises(RuntimeError):
        with manager.get_connection() as conn:
            conn.execute("INSERT INTO groups (name) VALUES ('discarded')")
            raise RuntimeError("boom")

    with manager.get_connection() as conn:
        names = {r["name"] for r in conn.execute("SELECT name FROM groups")}
    assert names == {"kept"}


def test_foreign_keys_are_enforced():
    with manager.get_connection() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_deleting_a_shape_removes_its_group_memberships():
    """The schema declares ON DELETE CASCADE, but SQLite ignores it unless
    foreign keys are switched on, so memberships were left orphaned."""
    shape = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
    manager.save_custom_shape("arrow", "Arrow", shape)
    manager.create_group("rig")
    manager.assign_to_group("arrow", "rig")

    manager.delete_shape("arrow")

    with manager.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM shape_groups").fetchone()[0] == 0
