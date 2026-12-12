"""ShapeService.import_database -- the active library survives a bad import."""
from __future__ import annotations

import os
import sqlite3

import pytest

from control_me.database import manager
from control_me.model.shape_service import ShapeService

_LINE = [{"cv_positions": [(0, 0, 0), (1, 0, 0)], "degree": 1, "knots": None}]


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
    service.save_shape("keep", "Keep Me", _LINE)
    return service


def _names(svc):
    return sorted(s["name"] for s in svc.list_shapes())


def _leftovers(active_db):
    return sorted(p for p in os.listdir(active_db.parent) if p != active_db.name)


def test_a_corrupt_file_leaves_the_library_untouched(svc, active_db, tmp_path):
    """The file used to be copied over the active database first and checked
    afterwards, so a bad import had already destroyed the library."""
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"this is not an sqlite database" * 100)
    before = manager.snapshot_library()

    with pytest.raises(sqlite3.DatabaseError):
        svc.import_database(str(bad))

    assert manager.snapshot_library() == before
    assert "keep" in _names(svc)
    assert _leftovers(active_db) == []


def test_a_database_without_a_library_is_rejected(svc, active_db, tmp_path):
    other = tmp_path / "other.db"
    with sqlite3.connect(other) as conn:
        conn.execute("CREATE TABLE unrelated (x INTEGER)")
    conn.close()
    before = manager.snapshot_library()

    with pytest.raises(ValueError, match="library"):
        svc.import_database(str(other))

    assert manager.snapshot_library() == before
    assert _leftovers(active_db) == []


def test_a_valid_database_replaces_the_library_and_can_be_undone(
    svc, active_db, monkeypatch, tmp_path
):
    src = tmp_path / "src" / "controlme.db"
    src.parent.mkdir()
    monkeypatch.setattr("control_me.paths.get_db_path", lambda: str(src))
    manager.initialize()
    ShapeService().save_shape("incoming", "Incoming", _LINE)
    monkeypatch.setattr("control_me.paths.get_db_path", lambda: str(active_db))

    svc.import_database(str(src))

    assert _names(svc) == ["incoming"]
    assert _leftovers(active_db) == []

    assert svc.undo() == "Import Database"
    assert "keep" in _names(svc)


def test_an_older_schema_is_migrated_before_it_goes_live(svc, active_db, tmp_path):
    old = tmp_path / "old.db"
    with sqlite3.connect(old) as conn:
        conn.executescript("""
            CREATE TABLE shapes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                label TEXT NOT NULL,
                cv_data TEXT,
                is_builtin INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE schema_version (version INTEGER NOT NULL);
            INSERT INTO schema_version (version) VALUES (1);
            INSERT INTO shapes (name, label, cv_data) VALUES ('legacy', 'Legacy', NULL);
        """)
    conn.close()

    svc.import_database(str(old))

    cols = {r[1] for r in sqlite3.connect(active_db).execute("PRAGMA table_info(shapes)")}
    assert {"sort_order", "color", "thumb_pitch"} <= cols
    assert "legacy" in _names(svc)
