"""ShapeService.merge_database -- add the shapes another library has and
this one lacks, leaving every existing shape as it is."""
from __future__ import annotations

import os
import sqlite3

import pytest

from control_me.database import manager
from control_me.model.shape_service import ShapeService

_LINE = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]
_SQUARE = [{"cv_positions": [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)],
            "degree": 1, "knots": None}]


@pytest.fixture
def active_db(monkeypatch, tmp_path):
    path = tmp_path / "active" / "controlme.db"
    path.parent.mkdir()
    monkeypatch.setattr("control_me.paths.get_db_path", lambda: str(path))
    manager.initialize()
    return path


@pytest.fixture
def svc(active_db):
    service = ShapeService(history=True)
    service.save_shape("arrow", "Arrow", _LINE)
    service.update_color("arrow", (1.0, 0.0, 0.0))
    return service


@pytest.fixture
def other_library(active_db, monkeypatch, tmp_path):
    """A second library with one shape in common (``arrow``, a different
    curve and colour) and two the active one lacks (``square`` is in the
    group ``arms``)."""
    path = tmp_path / "other" / "controlme.db"
    path.parent.mkdir()
    monkeypatch.setattr("control_me.paths.get_db_path", lambda: str(path))
    manager.initialize()
    other = ShapeService()
    other.save_shape("arrow", "Their Arrow", _SQUARE)
    other.save_shape("square", "Square", _SQUARE)
    other.update_color("square", (0.0, 0.0, 1.0))
    other.save_shape("ring", "Ring", _LINE)
    manager.create_group("arms")
    manager.assign_to_group("square", "arms")
    monkeypatch.setattr("control_me.paths.get_db_path", lambda: str(active_db))
    return path


def _names(svc):
    return [s["name"] for s in svc.list_shapes()]


def test_adds_only_the_shapes_the_library_lacks(svc, other_library):
    result = svc.merge_database(str(other_library))

    assert result.added == ["square", "ring"]
    assert result.skipped == ["arrow"]
    assert set(_names(svc)) == {"arrow", "square", "ring"}


def test_an_existing_shape_is_left_exactly_as_it_was(svc, other_library):
    before = svc.get_shape("arrow")

    svc.merge_database(str(other_library))

    assert svc.get_shape("arrow") == before


def test_added_shapes_keep_their_data_and_go_after_the_existing_ones(svc, other_library):
    svc.merge_database(str(other_library))

    square = svc.get_shape("square")
    assert square["label"] == "Square"
    assert square["cv_count"] == 4
    assert square["color"] is not None
    orders = {s["name"]: s["sort_order"] for s in manager.get_all_shapes()}
    assert orders["arrow"] < orders["square"] < orders["ring"]


def test_merge_is_one_undo_step(svc, other_library):
    before = manager.snapshot_library()
    svc.merge_database(str(other_library))

    assert svc.undo() == "Merge Database"
    assert manager.snapshot_library() == before


def test_a_corrupt_file_changes_nothing(svc, active_db, tmp_path):
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database" * 100)
    before = manager.snapshot_library()

    with pytest.raises(sqlite3.DatabaseError):
        svc.merge_database(str(bad))

    assert manager.snapshot_library() == before
    assert sorted(os.listdir(active_db.parent)) == [active_db.name]


def test_merging_a_library_with_nothing_new_adds_nothing(svc, active_db, tmp_path):
    copy = tmp_path / "copy.db"
    svc.export_database(str(copy))

    result = svc.merge_database(str(copy))

    assert result.added == []
    assert result.skipped == ["arrow"]
    assert svc.undo_label() != "Merge Database"


def _groups_of(name):
    with manager.get_connection() as conn:
        return [r["name"] for r in conn.execute(
            "SELECT g.name FROM groups g "
            "JOIN shape_groups sg ON sg.group_id = g.id "
            "JOIN shapes s ON s.id = sg.shape_id WHERE s.name = ?", (name,))]


def test_added_shapes_keep_their_groups(svc, other_library):
    svc.merge_database(str(other_library))

    assert _groups_of("square") == ["arms"]
    assert _groups_of("ring") == []


def test_a_built_in_the_user_deleted_stays_deleted(svc, other_library):
    with manager.get_connection() as conn:
        conn.execute("INSERT INTO deleted_builtins (name) VALUES ('ring')")

    result = svc.merge_database(str(other_library))

    assert result.added == ["square"]
    assert "ring" in result.skipped
    assert "ring" not in _names(svc)


def test_a_library_from_a_newer_version_is_refused_with_nothing_changed(svc, other_library):
    conn = sqlite3.connect(str(other_library))
    with conn:
        conn.execute("UPDATE schema_version SET version = ?",
                     (manager._CURRENT_VERSION + 1,))
    conn.close()
    before = manager.snapshot_library()

    with pytest.raises(ValueError, match="newer ControlMe"):
        svc.merge_database(str(other_library))

    assert manager.snapshot_library() == before
